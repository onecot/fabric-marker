#!/usr/bin/env bash
# Installed by Azure Run Command. Executed as the unprivileged VM user.
set -euo pipefail
cd "$HOME"
blob=$1
archive_hash=$2
batch=$3
shard=$4
total=$5
exec >> worker.log 2>&1

token() {
    curl -fsS --noproxy '*' --max-time "${token_timeout:-20}" --retry "${retries:-3}" -G \
        -H 'Metadata: true' --data-urlencode "resource=$1" \
        'http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01' |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])'
}

transfer() {
    local auth
    auth=$(token https://storage.azure.com/) || return 1
    curl -fsS --retry 3 --max-time 600 -H "Authorization: Bearer $auth" \
        -H 'x-ms-version: 2023-11-03' -H "x-ms-date: $(LC_ALL=C date -u '+%a, %d %b %Y %H:%M:%S GMT')" "$@"
}

upload() {
    transfer -H 'x-ms-blob-type: BlockBlob' --upload-file "$1" "$blob/$2"
}

publish_live() {
    local snapshots=(project/runs/*/.live.json) token_timeout=5 retries=0
    if (( ${#snapshots[@]} == 1 )); then
        # Best effort only. The authoritative status and result use separate blobs.
        transfer --retry 0 --max-time 5 -H 'x-ms-blob-type: BlockBlob' \
            --upload-file "${snapshots[0]}" "$blob/live.json" || echo 'Could not send live snapshot'
    fi
}

finish() {
    local rc=$?
    trap - EXIT
    set +e
    tail -n 100 worker.log > last.log
    upload last.log worker.log
    if ((rc != 0)); then
        echo "failed ($rc), see worker.log" > state.txt
        upload state.txt status.txt
    fi
    # systemd triggers nest-deallocate.service on success and failure, after the uploads.
    exit "$rc"
}
trap finish EXIT

# Role assignments can take several minutes to propagate.
for attempt in {1..60}; do
    if transfer "$blob/source.tgz" -o source.tmp; then
        mv source.tmp source.tgz
        break
    fi
    sleep 10
done
if [[ "$(sha256sum source.tgz | cut -d' ' -f1)" != "$archive_hash" ]]; then
    echo 'Invalid source archive checksum'
    exit 2
fi
echo "installing" > state.txt
upload state.txt status.txt
mkdir -p project
tar -xzf source.tgz -C project
if [[ ! -x "$HOME/bin/uv" ]]; then
    curl -fsSL --retry 4 --max-time 120 https://astral.sh/uv/0.13.14/install.sh -o install-uv.sh
    UV_UNMANAGED_INSTALL="$HOME/bin" sh install-uv.sh
fi
(
    cd project
    "$HOME/bin/uv" sync --locked --extra sparrow --python 3.14.6
    .venv/bin/python -c 'import spyrrow, numpy, shapely'
)

shopt -s nullglob
runs=(project/runs/*/run.json)
args=(--split train --solver sparrow-hybrid --seed 0 --timeout 120 --jobs 2 --num-workers 2
      --shard "$shard" --batch-id "$batch")
if (( ${#runs[@]} == 1 )); then
    args=(--resume "$(dirname "${runs[0]#project/}")")
elif (( ${#runs[@]} > 1 )); then
    exit 2
fi
(
    cd project
    exec .venv/bin/python -u main.py bench "${args[@]}"
) &
pid=$!
while kill -0 "$pid" 2>/dev/null; do
    markers=(project/runs/*/cases/*.json)
    echo "running ${#markers[@]}/$total" > state.txt
    upload state.txt status.txt || echo 'Could not send progress'
    publish_live
    sleep 30
done
rc=0
wait "$pid" || rc=$?
publish_live
# bench returns 1 for a fully recorded run with penalized cases.
((rc == 0 || rc == 1)) || exit "$rc"
runs=(project/runs/*/summary.json)
(( ${#runs[@]} == 1 ))
tar -czf result.tgz -C "$(dirname "${runs[0]}")" run.json results.csv summary.json cases placements attempts
upload result.tgz result.tgz
sha256sum result.tgz | cut -d' ' -f1 > state.txt
upload state.txt status.txt
