#!/usr/bin/env bash
# Start the Fedora relay. Pass a different port or options if needed, e.g.
#   bash start.sh /dev/ttyACM1 --device /dev/input/event12
cd "$(dirname "$(readlink -f "$0")")"
[[ $# -gt 0 ]] || set -- /dev/ttyACM0
exec python3 relay.py "$@"
