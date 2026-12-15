AutoPad V3  |  Bluetooth controller on Fedora -> ESP32-S3 -> Switch 2
=====================================================================

How it works
------------
Your controller connects to your Fedora PC over Bluetooth. relay.py reads
it and sends the buttons and sticks to the ESP32-S3 over a USB cable. The
S3 connects to the Switch 2 wirelessly and appears as a Switch 2 Pro
Controller. One player. The PC must stay on while you play.

    controller --Bluetooth--> Fedora PC --USB--> ESP32-S3 --Bluetooth--> Switch 2

Files
-----
  flash.sh      Writes the firmware in Flash/ to the ESP32-S3.
  start.sh      Starts the relay (same as python3 relay.py).
  relay.py      Reads your controller on Fedora and feeds the S3.
  Flash/        The prebuilt firmware: app, bootloader and partition table.
  SHA256SUMS    Fingerprints of the files in Flash/, checked by flash.sh.
  Source/       Firmware source code (only needed to change and rebuild it).
  Tests/        Checks you can run on the PC without a board.
  Licenses/     Licenses of the included libraries.


1. FLASH THE FIRMWARE (once)
----------------------------
Use an ESP32-S3 board with 4 MB or more of flash, such as an N16R8. This
replaces the bootloader, partition table and app. A saved Switch pairing is
kept (no full erase). Do not use with secure boot or flash encryption on.

Connect the S3's native USB port (often labelled USB, not UART/COM) to the
PC with a data cable. In a terminal in this folder run:
    bash flash.sh
Type yes when asked. Tap RESET afterwards if the board does not restart.

  * esptool missing: the script offers to install it for your user only,
    under ~/.local/share/autopad. No sudo or rpm-ostree layering.
  * Permission denied on the port: the script offers a temporary fix
    (sudo setfacl). For a permanent fix on Silverblue, run once, then log
    out and back in:
        grep -E '^dialout:' /usr/lib/group | sudo tee -a /etc/group
        sudo usermod -aG dialout "$USER"
  * Board not found or flashing fails: hold BOOT, tap RESET, release BOOT,
    run it again. If it still fails: bash flash.sh --baud 115200


2. PAIR THE S3 WITH THE SWITCH 2 (once)
---------------------------------------
Keep the S3 plugged into the PC. On the Switch 2 open Controllers > Change
Grip/Order, then tap RESET on the S3 and wait for it to appear. The S3
presses L+R for about a second to register itself; you don't press anything.
Afterwards, if the console is asleep, tap BOOT on the S3 to wake it.


3. PLAY
-------
a. The S3 must be plugged into the PC when it starts. About a second after
   power-up or RESET it checks for a computer on its USB port. If none is
   found it switches to a mode for plugging a controller into the board
   (not used here) and the relay will not work. Fix: tap RESET with the PC
   connected.
b. Pair your controller in GNOME Settings > Bluetooth (first time only).
   PS4: hold SHARE + PS until the light flashes. PS5: hold Create + PS.
c. Run:
       bash start.sh
   It finds the S3 if only one is plugged in; otherwise pass the port:
       bash start.sh /dev/ttyACM0
d. Wait for "Using <controller name>". Press a button; the terminal prints
   it, e.g. "Buttons: A". Ctrl+C stops the relay.

Status lines from the S3:
  "Switch: streaming | S3 input: Fedora"  everything is working.
  "Switch: waiting"     the S3 is not connected to the console (see step 2).
  "S3 input: idle"      the S3 is not receiving controller data.

Which controller is used: the first one Linux shows as a standard gamepad,
preferring PlayStation controllers. To pick one yourself, find its event
node (for example with: ls -l /dev/input/by-id/) and run:
    bash start.sh /dev/ttyACM0 --device /dev/input/event12
Run as your normal user, not root. The relay doesn't take exclusive control
of the controller, so close games or Steam if they react to it too.


4. BUTTONS
----------
Buttons match by position, like on a Switch:
  PS Circle / Xbox B -> A        PS Cross    / Xbox A -> B
  PS Triangle / Xbox Y -> X      PS Square   / Xbox X -> Y
Sticks, D-pad, stick clicks, bumpers, triggers, Start/Options -> +,
Select/Share -> -, PS/Guide -> Home, touchpad click -> Capture.
Not supported: rumble, motion controls, controller battery level.

To change the mapping (Xbox letters instead of positions, inverted Y,
deadzone), edit the settings at the top of Source/Switch2S3.ino and rebuild
(section 5). flash.sh always writes the prebuilt image in Flash/.


5. REBUILDING THE FIRMWARE (optional)
-------------------------------------
Source/ is an ESP-IDF 6.1.1 project for the ESP32-S3. In an activated
ESP-IDF 6.1.1 environment run, inside Source/:
    idf.py build
Then copy build/Switch2S3.bin, build/bootloader/bootloader.bin and
build/partition_table/partition-table.bin into Flash/, regenerate the
checksums and flash:
    sha256sum Flash/*.bin > SHA256SUMS
    bash flash.sh

Layout: Source/Switch2S3.ino is the main loop and settings (included by
Source/main/main.cpp). Controller.cpp sets up the Switch 2 connection,
Inputs.cpp picks the input source and receives relay data, and the libraries
are in Source/components (Arduino-ESP32 core 4.0.0, esp-nimble-cpp 2.6.0,
Espressif USB host 1.6.1, espp switch2_pro 1.5.1).

The prebuilt firmware also contains input modes this setup doesn't use:
a controller plugged into the board, an Xbox controller over Bluetooth LE,
and a second-ESP32 receiver on GPIO18. While the relay is sending data they
stay idle. Holding BOOT for 2 seconds opens an Xbox pairing window; you can
ignore it.

Debug messages: the board's UART port at 115200 baud.
Tests (needs g++):  python3 -B Tests/test.py

Status: built and checked in software. Pairing with a real Switch 2 and
gameplay have not been tested.

References
  https://github.com/esp-cpp/espp/tree/57d2e5a5b629486285785d77635abe5101f6b4f8
  https://github.com/espressif/esp-usb/tree/master/host/usb
  https://github.com/espressif/esp-idf/releases/tag/v6.1.1
  https://github.com/espressif/arduino-esp32/releases/tag/4.0.0
