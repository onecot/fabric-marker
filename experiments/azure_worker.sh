#!/usr/bin/env bash
# Installed by Azure Run Command. Executed as the unprivileged VM user.
set -euo pipefail
cd "$HOME"
blob=$1
archive_hash=$2
batch=$3
index=$4
total=$5
suite=${6:-classic}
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
    local token_timeout=5 retries=0
    if [[ -f project/runs/live.json ]]; then
        # Best effort only. The authoritative status and result use separate blobs.
        transfer --retry 0 --max-time 5 -H 'x-ms-blob-type: BlockBlob' \
            --upload-file project/runs/live.json "$blob/live.json" || echo 'Could not send live snapshot'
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

# The two native workers of a job share their own CPU pair. Avoid hidden BLAS pools.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
(
    cd project
    command -v taskset >/dev/null
    exec .venv/bin/python -u -m experiments.azure_runner "$batch" "$index" "$suite"
) &
pid=$!
while kill -0 "$pid" 2>/dev/null; do
    done_count=$(find project/runs -type f -path '*/cases/*.json' 2>/dev/null | wc -l) || done_count=0
    echo "running $((done_count))/$total" > state.txt
    transfer --retry 0 --max-time 10 -H 'x-ms-blob-type: BlockBlob' \
        --upload-file state.txt "$blob/status.txt" || echo 'Could not send progress'
    publish_live
    sleep 30
done
wait "$pid"
publish_live
upload project/result.tgz result.tgz
sha256sum project/result.tgz | cut -d' ' -f1 > state.txt
upload state.txt status.txt
