@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "OUT_DIR=%SCRIPT_DIR%."
if exist "%SCRIPT_DIR%..\..\vendor_boot_custom.img" set "OUT_DIR=%SCRIPT_DIR%..\.."
if exist "%SCRIPT_DIR%..\..\..\custom_rom_build\out\vendor_boot_custom.img" set "OUT_DIR=%SCRIPT_DIR%..\..\..\custom_rom_build\out"
echo Launching TB350XU Custom ROM flasher (OUT_DIR=%OUT_DIR%)...
python "%SCRIPT_DIR%flash_custom_rom.py" --out-dir "%OUT_DIR%" %*
endlocal
