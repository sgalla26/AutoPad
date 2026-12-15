# AutoPad

Use a Bluetooth controller paired to your PC on a Nintendo Switch 2, with an ESP32-S3 board as the bridge.

The controller connects to your PC, a small relay program forwards its input over USB to the ESP32-S3, and the ESP32-S3 connects to the Switch 2 wirelessly as a **Switch 2 Pro Controller**.

```
Controller ──Bluetooth──▶ Fedora PC ──USB──▶ ESP32-S3 ──Bluetooth──▶ Switch 2
```

> [!IMPORTANT]
> **This project is currently set up to run on Fedora Linux** (Workstation, or Atomic desktops such as Silverblue). The scripts and instructions assume Fedora and GNOME. Other Linux distributions will probably work but haven't been tested. Windows and macOS aren't supported.

> [!NOTE]
> **Status: working.** Tested on a real Switch 2. Pairing and gameplay work as expected.

> [!NOTE]
> I have plans to update the firmware in the future and rebuild it to fix or remove features that are no longer indended. There are currently no plans to add Windows or macOS support.

## Features

- Works with any controller Linux sees as a standard gamepad: PlayStation 4/5, Xbox, Switch Pro, 8BitDo and others.
- A **control panel** in your browser shows whether the controller, PC, board and Switch 2 are connected, explains how to fix anything that isn't, and shows the buttons and stick movements being sent, live.
- A one-command **flash script** for Fedora. It installs its own copy of `esptool` if needed, with no `sudo` or `rpm-ostree` layering.
- Only uses the Python standard library on the PC. Nothing to `pip install`.

**Not supported:** rumble, motion controls, controller battery level, multiple players.

## Requirements

| What | Details |
| --- | --- |
| PC | Fedora Linux with Python 3 and Bluetooth |
| Board | ESP32-S3 with **4 MB or more** of flash (e.g. an N16R8 dev board) |
| Cable | USB **data** cable for the board's native USB port (not a charge-only cable) |
| Controller | Any Bluetooth controller that pairs with Fedora |
| Console | Nintendo Switch 2 |

The PC has to stay on and connected to the board while you play.

## Quick start

```bash
git clone https://github.com/sgalla26/AutoPad.git
cd AutoPad
bash flash.sh        # 1. write the firmware to the ESP32-S3 (first time only)
python3 gui.py       # 2. open the control panel and start the relay
```

Then pair the board with the Switch 2 (first time only, see [step 2](#2-pair-the-board-with-the-switch-2)).

## Setup

### 1. Flash the firmware

Plug the ESP32-S3's **native USB** port (often labelled `USB`, not `UART` or `COM`) into your PC, then run:

```bash
bash flash.sh
```

Type `yes` when asked, and tap **RESET** on the board afterwards if it doesn't restart on its own.

- The script finds the board automatically. To choose the port yourself: `bash flash.sh /dev/ttyACM0`
- It checks the firmware files against `SHA256SUMS` before writing them.
- This replaces the bootloader, partition table and app. A saved Switch 2 pairing is kept (no full erase).
- Don't use it on boards with secure boot or flash encryption enabled.

<details>
<summary><b>Flashing problems</b></summary>

- **Board not found or flashing fails:** hold **BOOT**, tap **RESET**, release **BOOT**, then run the script again.
- **Still failing:** try a slower speed with `bash flash.sh --baud 115200`, a different cable, or a different USB port.
- **Permission denied:** the script offers a temporary fix. See [Serial port permissions](#serial-port-permissions) for a permanent one.

</details>

### 2. Pair the board with the Switch 2

1. Keep the board plugged into your PC.
2. On the Switch 2, open **Controllers → Change Grip/Order**.
3. Tap **RESET** on the board and wait for it to appear. The board presses L + R by itself to register, so you don't need to press anything.

After that, if the console is asleep, tap **BOOT** on the board to wake it.

### 3. Pair your controller with Fedora

Open **GNOME Settings → Bluetooth** and pair your controller (first time only).

| Controller | Pairing mode |
| --- | --- |
| PlayStation 4 | Hold **SHARE + PS** until the light flashes |
| PlayStation 5 | Hold **Create + PS** until the light flashes |
| Xbox | Hold the **pair** button until the logo flashes quickly |

### 4. Play

```bash
python3 gui.py
```

The control panel opens in your browser and starts the relay. When all four boxes are green, your controller is reaching the Switch 2.

> [!TIP]
> To launch AutoPad from the GNOME app grid instead of a terminal, run this once:
> ```bash
> python3 gui.py --install-launcher
> ```

> [!NOTE]
> **The board must be plugged into your PC when it powers on or resets.** About a second after startup it checks for a computer on its USB port. If there isn't one, it switches to a different mode and the relay won't work. Tap **RESET** with the PC connected to fix it.

## The control panel

| Area | What it shows |
| --- | --- |
| **Status boxes** | Controller → This PC → Board → Switch 2, each green, yellow or red |
| **What to do next** | How to fix anything that isn't green |
| **What the Switch 2 receives** | Live buttons and sticks, with your controller's button names under the Switch ones |
| **Setup** | Pick a specific controller or board, or leave both on *Automatic* |
| **Activity** | A log of connections and disconnections |

- **Stop** pauses the relay. **Quit** closes AutoPad.
- Closing the browser tab doesn't stop the relay, so a game won't cut out if the tab gets closed. Reopening the page or the app reconnects to it.
- The panel only listens on your own computer (`127.0.0.1:8765`), and other websites can't send it commands.

### Using a terminal instead

```bash
bash start.sh                    # finds the board automatically
bash start.sh /dev/ttyACM0       # or choose the port
bash start.sh /dev/ttyACM0 --device /dev/input/event12   # choose the controller too
```

Don't run `start.sh` and the control panel at the same time, because they'd both try to use the board.

## Button mapping

Buttons are matched by **position**, the way Switch games expect:

| Switch 2 | PlayStation | Xbox |
| --- | --- | --- |
| A | Circle | B |
| B | Cross | A |
| X | Triangle | Y |
| Y | Square | X |
| L / R | L1 / R1 | LB / RB |
| ZL / ZR | L2 / R2 | LT / RT |
| − / + | Share (Create) / Options | View / Menu |
| Home | PS | Guide |
| Capture | Touchpad click | Share |

Sticks, stick clicks and the D-pad map directly. To match Xbox **letters** instead of positions, invert the Y axis or change the stick deadzone, edit the settings at the top of `Source/Switch2S3.ino` and [rebuild the firmware](#rebuilding-the-firmware).

## Troubleshooting

| Problem | Fix |
| --- | --- |
| No board detected | Use a data cable and the board's native USB port. |
| Board is connected but not replying | Tap **RESET** with the PC connected. If that doesn't help, reflash with `bash flash.sh`. |
| Switch 2 says "waiting" | Open **Change Grip/Order** on the console, then tap **RESET** on the board. |
| No controller found | Turn the controller on or pair it in GNOME Settings → Bluetooth. |
| Port is in use | Close `start.sh`, `relay.py`, `flash.sh` or any serial monitor. |
| A game on the PC also reacts to the controller | Close it, or Steam. The relay doesn't take exclusive control of the controller. |

### Serial port permissions

If your user can't open `/dev/ttyACM0`, give yourself temporary access (it resets when you unplug the board):

```bash
sudo setfacl -m "u:$USER:rw" /dev/ttyACM0
```

For a permanent fix, add yourself to the `dialout` group and then log out and back in. On Fedora Atomic desktops (Silverblue, Kinoite and so on), the group has to be copied into `/etc/group` first:

```bash
grep -E '^dialout:' /usr/lib/group | sudo tee -a /etc/group   # Atomic desktops only
sudo usermod -aG dialout "$USER"
```

## Project structure

```
.
├── gui.py            Control panel: runs the relay and shows its status
├── relay.py          Reads the controller on the PC and sends it to the board
├── start.sh          Starts the relay in a terminal, without the panel
├── flash.sh          Writes the firmware in Flash/ to the ESP32-S3
├── SHA256SUMS        Checksums of the files in Flash/, checked by flash.sh
├── Flash/            Prebuilt firmware: app, bootloader and partition table
├── Source/           Firmware source code (ESP-IDF project)
├── Tests/            Tests that run on the PC, no board needed
└── Licenses/         Licenses of the included libraries
```

## Rebuilding the firmware

You only need this to change the firmware; `flash.sh` always writes the prebuilt image in `Flash/`.

`Source/` is an [ESP-IDF 6.1.1](https://github.com/espressif/esp-idf/releases/tag/v6.1.1) project for the ESP32-S3. In an activated ESP-IDF 6.1.1 environment:

```bash
cd Source
idf.py build
cp build/Switch2S3.bin build/bootloader/bootloader.bin build/partition_table/partition-table.bin ../Flash/
cd ..
sha256sum Flash/*.bin > SHA256SUMS
bash flash.sh
```

| File | Purpose |
| --- | --- |
| `Source/Switch2S3.ino` | Main loop and settings (included by `main/main.cpp`) |
| `Source/main/Controller.cpp` | Sets up the Switch 2 Pro Controller connection |
| `Source/main/Inputs.cpp` | Picks the input source and receives data from the PC |
| `Source/components/` | Libraries: Arduino-ESP32 core 4.0.0, esp-nimble-cpp 2.6.0, Espressif USB host 1.6.1, espp `switch2_pro` 1.5.1 |

The prebuilt firmware also contains input modes this setup doesn't use: a controller plugged directly into the board, an Xbox controller over Bluetooth LE, and a second ESP32 receiver on GPIO18. They stay idle while the relay is sending data. Holding **BOOT** for 2 seconds opens an Xbox pairing window, which you can ignore.

Debug messages come out of the board's UART port at 115200 baud.

### Running the tests

The tests need `g++` (`sudo dnf install gcc-c++`, or run them in a toolbox on Atomic desktops):

```bash
python3 -B Tests/test.py
```

## Credits and licenses

Built on:

- [espp](https://github.com/esp-cpp/espp/tree/57d2e5a5b629486285785d77635abe5101f6b4f8), including the `switch2_pro` component that emulates the Switch 2 Pro Controller
- [ESP-IDF](https://github.com/espressif/esp-idf/releases/tag/v6.1.1) and [esp-usb](https://github.com/espressif/esp-usb/tree/master/host/usb) by Espressif
- [Arduino-ESP32](https://github.com/espressif/arduino-esp32/releases/tag/4.0.0)
- [esp-nimble-cpp](https://github.com/h2zero/esp-nimble-cpp)

The licenses for the included libraries are in [`Licenses/`](Licenses/).

This project isn't affiliated with or endorsed by Nintendo. Nintendo Switch is a trademark of Nintendo.
