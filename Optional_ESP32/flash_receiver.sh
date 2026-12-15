#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
port="${1:-/dev/ttyUSB0}"
tool="$HOME/.arduino15/packages/esp32/tools/esptool_py/5.3.1/esptool"
if [[ ! -x "$tool" ]]; then tool="$(command -v esptool || true)"; fi
if [[ -z "$tool" ]]; then echo "Install esp32 4.0.0 through Arduino Boards Manager."; exit 1; fi
if [[ ! -c "$port" || ! -w "$port" ]]; then echo "Check port and write permission for $port"; exit 1; fi
sdk=.
echo "Original ESP32 only. This replaces firmware and the partition table on $port. No full erase."
read -r -p "Type yes to flash: " answer
[[ "$answer" == yes ]] || exit 1
exec "$tool" --chip esp32 --port "$port" --baud 460800 write-flash 0x1000 "$sdk/bootloader.bin" 0x8000 "$sdk/partition-table.bin" 0x10000 ClassicReceiver.bin
