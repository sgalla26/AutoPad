#!/usr/bin/env bash
# Start the relay. It finds the board by itself if only one is plugged in.
# Extra options go straight to relay.py, e.g.:
#   bash start.sh /dev/ttyACM1 --device /dev/input/event12
cd "$(dirname "$(readlink -f "$0")")"
exec python3 relay.py "$@"
