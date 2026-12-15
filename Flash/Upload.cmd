@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "TOOL=%LOCALAPPDATA%\Arduino15\packages\esp32\tools\esptool_py\5.3.1\esptool.exe"
if not exist "%TOOL%" (
  echo Install esp32 by Espressif Systems version 4.0.0 in Arduino IDE first.
  pause
  exit /b 1
)
echo This writes the bundled firmware and partition table to an ESP32-S3.
echo Existing firmware will be replaced. Close Serial Monitor before continuing.
powershell -NoProfile -Command "[System.IO.Ports.SerialPort]::GetPortNames()"
set "PORT="
set /p "PORT=Enter COM port such as COM5, or press Enter to cancel: "
if not defined PORT exit /b 0
powershell -NoProfile -Command "if ($env:PORT -notmatch '^COM[0-9]+$') { exit 1 }"
if errorlevel 1 exit /b 1
"%TOOL%" --chip esp32s3 --port "%PORT%" --baud 460800 --before default-reset --after hard-reset write-flash 0x0 "..\hardware\switchbridge\esp32\sdk\bootloader.bin" 0x8000 "..\hardware\switchbridge\esp32\sdk\partition-table.bin" 0x10000 "Switch2S3.bin"
if errorlevel 1 (echo Flash failed. Check port and BOOT instructions.) else (echo Flash complete. Tap RESET if necessary.)
pause
