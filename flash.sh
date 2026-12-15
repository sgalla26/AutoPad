#!/usr/bin/env bash
# Flash the prebuilt AutoPad V3 firmware from Fedora (Workstation or Silverblue).
#
#   bash flash.sh                  # ESP32-S3 adapter, auto-detects the port
#   bash flash.sh /dev/ttyACM0     # ESP32-S3 adapter on a specific port
#   bash flash.sh --receiver /dev/ttyUSB0   # optional original-ESP32 receiver
#
# Options:
#   --receiver   flash Optional_ESP32/ClassicReceiver.bin to an ORIGINAL ESP32
#   --yes        skip the confirmation prompt
#   --baud N     serial speed (default 460800; try 115200 if flashing fails)
#
# Needs only python3. If esptool is not installed, the script offers to put it
# in a private virtual environment under ~/.local/share (no sudo, no layering).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

target=s3 port="" assume_yes=0 baud=460800
while (($#)); do
  case "$1" in
    --receiver) target=receiver ;;
    --yes|-y)   assume_yes=1 ;;
    --baud)     baud="${2:?--baud needs a value}"; shift ;;
    -h|--help)  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*)         echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
    *)          port="$1" ;;
  esac
  shift
done

die() { echo "Error: $*" >&2; exit 1; }

# ---- what to write ---------------------------------------------------------
if [[ $target == s3 ]]; then
  chip=esp32s3
  images=(0x0 Flash/bootloader.bin 0x8000 Flash/partition-table.bin 0x10000 Flash/Switch2S3.bin)
  label="ESP32-S3 adapter (AutoPad V3)"
else
  chip=esp32
  images=(0x1000 Optional_ESP32/bootloader.bin 0x8000 Optional_ESP32/partition-table.bin 0x10000 Optional_ESP32/ClassicReceiver.bin)
  label="ORIGINAL ESP32 Classic receiver (never an S3)"
fi

for ((i = 1; i < ${#images[@]}; i += 2)); do
  [[ -f ${images[i]} ]] || die "missing ${images[i]} - unzip the whole project first."
done
if [[ -f SHA256SUMS ]] && command -v sha256sum >/dev/null; then
  sha256sum --quiet -c SHA256SUMS || die "firmware files are damaged or were changed (SHA256SUMS mismatch). Re-download the project."
fi

# ---- find esptool ----------------------------------------------------------
venv="${XDG_DATA_HOME:-$HOME/.local/share}/autopad/esptool-venv"
esptool=()
if [[ -x $venv/bin/esptool ]]; then esptool=("$venv/bin/esptool")
elif command -v esptool >/dev/null;    then esptool=(esptool)
elif command -v esptool.py >/dev/null; then esptool=(esptool.py)
elif python3 -c 'import esptool' 2>/dev/null; then esptool=(python3 -m esptool)
fi
if ((${#esptool[@]} == 0)); then
  echo "esptool is not installed."
  echo "It can be installed for your user only, in: $venv"
  read -r -p "Install it now? [Y/n] " a
  [[ ${a:-y} =~ ^[Yy] ]] || die "esptool is required (or: pip install --user esptool)."
  python3 -m venv "$venv" || die "python3 venv failed. On Fedora Workstation: sudo dnf install python3."
  "$venv/bin/pip" install --quiet --upgrade pip esptool || die "pip could not install esptool (check your internet connection)."
  esptool=("$venv/bin/esptool")
fi

ver=$("${esptool[@]}" version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' | tail -1 || true)
major=${ver%%.*}
[[ $major =~ ^[0-9]+$ ]] || major=4
((major >= 4)) || die "esptool $ver is too old; version 4 or newer is needed (pip install --user -U esptool)."
# esptool 5 renamed commands/options to use hyphens; 4.x only knows underscores.
if ((major >= 5)); then write=write-flash before=default-reset after=hard-reset
else                    write=write_flash before=default_reset after=hard_reset; fi

# ---- pick the serial port --------------------------------------------------
if [[ -z $port ]]; then
  mapfile -t ports < <(ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null || true)
  case ${#ports[@]} in
    0) die "no board found. Use a data cable (not charge-only). If it still does not appear,
       hold BOOT, tap RESET, release BOOT, then run this again." ;;
    1) port=${ports[0]} ;;
    *) echo "Several serial ports found:"
       for p in "${ports[@]}"; do
         id=$(ls -l /dev/serial/by-id/ 2>/dev/null | awk -v n="$(basename "$p")" '$NF ~ "/"n"$" {print $9}')
         echo "  $p  ${id:-}"
       done
       read -r -p "Which port? " port ;;
  esac
fi
[[ -c $port ]] || die "$port is not a serial device. Check with: ls /dev/ttyACM* /dev/ttyUSB*"

if [[ ! -w $port ]]; then
  echo "You don't have write access to $port."
  echo "Grant it for this session only (resets when the board is unplugged):"
  echo "    sudo setfacl -m u:$USER:rw $port"
  read -r -p "Run that now? [Y/n] " a
  [[ ${a:-y} =~ ^[Yy] ]] || die "no permission for $port."
  sudo setfacl -m "u:$USER:rw" "$port"
fi

if command -v fuser >/dev/null && fuser -s "$port" 2>/dev/null; then
  die "$port is in use by another program (a serial monitor, relay.py or Steam?). Close it and retry."
fi

# ---- confirm and flash -----------------------------------------------------
echo
echo "Target : $label"
echo "Port   : $port"
echo "esptool: ${ver:-unknown} (${esptool[*]})"
echo "This replaces the bootloader, partition table and app. Saved pairing data is kept (no full erase)."
if ((!assume_yes)); then
  read -r -p "Type yes to flash: " a
  [[ $a == yes ]] || { echo "Cancelled."; exit 1; }
fi

if ! "${esptool[@]}" --chip "$chip" --port "$port" --baud "$baud" \
      --before "$before" --after "$after" "$write" "${images[@]}"; then
  cat >&2 <<EOF

Flashing failed. Things to try:
  * Put the board in download mode: hold BOOT, tap RESET, release BOOT, rerun.
    (The port name can change after this; the script will look again.)
  * Retry slower:  bash flash.sh --baud 115200 ${port}
  * Use a different USB cable/port, and close anything else using the port.
EOF
  exit 1
fi
echo
echo "Done. If the board does not restart by itself, tap RESET (without BOOT)."
