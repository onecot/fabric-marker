#!/bin/bash
# Azure custom data, installed by cloud-init on the VM's first boot.
set -euo pipefail

cat > /usr/local/sbin/nest-deallocate <<'PY'
#!/usr/bin/python3
"""Request deallocation of this VM only. No project environment or Azure CLI required."""
import json
import sys
from urllib.request import build_opener, ProxyHandler, Request


def main(action):
    if action not in ("--check", "--deallocate"):
        raise SystemExit("Expected --check or --deallocate")
    http = build_opener(ProxyHandler({}))

    def metadata(path):
        req = Request("http://169.254.169.254/metadata/" + path, headers={"Metadata": "true"})
        with http.open(req, timeout=10) as response:
            return json.load(response)

    vm = metadata("instance/compute?api-version=2021-02-01")["resourceId"]
    token = metadata("identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fmanagement.azure.com%2F")
    check = action == "--check"
    path = vm if check else vm + "/deallocate"
    request = Request("https://management.azure.com" + path + "?api-version=2024-11-01",
                      data=None if check else b"", headers={"Authorization": "Bearer " + token["access_token"]})
    with http.open(request, timeout=30) as response:
        if check:
            if json.load(response)["id"].lower() != vm.lower():
                raise RuntimeError("Unexpected Azure VM identity")
        else:
            print("Deallocation requested", response.status)


if __name__ == "__main__":
    main(sys.argv[1])
PY
chmod 755 /usr/local/sbin/nest-deallocate

cat > /etc/systemd/system/nest-deallocate.service <<'UNIT'
[Unit]
Description=Release this Azure VM after the nesting job or its deadline

[Service]
Type=oneshot
User=nestbench
NoNewPrivileges=true
ExecStart=/usr/local/sbin/nest-deallocate --deallocate
TimeoutStartSec=75s
Restart=on-failure
RestartSec=60s
UNIT

# The timer is independent of the worker. Repeat if ARM accepted the request
# but the machine is still running. A deallocated machine never wakes itself.
cat > /etc/systemd/system/nest-deallocate.timer <<'UNIT'
[Unit]
Description=Fallback time limit for this nesting VM

[Timer]
OnActiveSec=10h
OnUnitActiveSec=2min
AccuracySec=1s

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now nest-deallocate.timer
