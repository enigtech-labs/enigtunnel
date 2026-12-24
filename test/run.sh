#!/bin/sh
# Run the tests: run.sh [unit|integration|all]   (default: all)
#
# Needs no root and no network, and installs nothing. A missing tool is a
# failure, unless ENIGTUNNEL_SKIP_MISSING=1 is set.
set -u

root=$(cd "$(dirname "$0")/.." && pwd) || exit 1
layer=${1:-all}
if [ $# -gt 1 ]; then layer=usage; fi
case "$layer" in
    unit|integration) layers=$layer ;;
    all) layers="unit integration" ;;
    *) echo "usage: run.sh [unit|integration|all]" >&2; exit 2 ;;
esac

logs=$(mktemp -d) || exit 1
trap 'rm -rf "$logs"' EXIT
export PYTHONDONTWRITEBYTECODE=1

run_layer() {
    /usr/bin/python3 -m unittest discover -s "$root/test/$1" -t "$root/test" >"$logs/$1" 2>&1
}

# The layers are independent, so they run at the same time.
for name in $layers; do
    run_layer "$name" &
    eval "pid_$name=\$!"
done

failed=
for name in $layers; do
    eval "pid=\$pid_$name"
    wait "$pid" || failed="$failed $name"
    echo "=== $name tests ==="
    cat "$logs/$name"
done

if [ -n "$failed" ]; then
    echo "FAILED:$failed" >&2
    exit 1
fi
echo "Passed: $layers"
