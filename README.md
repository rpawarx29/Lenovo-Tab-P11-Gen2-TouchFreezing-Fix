# Lenovo Tab P11 Gen 2 (`TB350XU` / `TB350FU`) — Touch, Game Mode & Custom ROM Fix (`Android 14 S231018` `v7.0.0`)

[![ROM](https://img.shields.io/badge/ROM-Android%2014%20(S231018)-blue.svg)](docs/S231018_VERIFICATION_REPORT.md)
[![Hardware](https://img.shields.io/badge/SoC-MediaTek%20Helio%20G99%20%7C%20HX83102J-orange.svg)](docs/ALL_VERIFIED_BUGS.md)
[![Version](https://img.shields.io/badge/Release-v7.0.0--S231018-green.svg)](docs/CHANGELOG.md)
[![License](https://img.shields.io/badge/License-GPL%202.0-lightgrey.svg)](docs/ROLLBACK.md)

Complete firmware, Device Tree (`dtbo`), kernel driver (`vendor_boot` -> `himax_mmi.ko`), `super` partition (`vendor_dlkm` / `vendor` / `system`), and companion root module fix for touchscreen freezes, dropped typing keystrokes, `BigPalmInputPolicy` Game Mode `0` resets, `30 px` dead bezel edges, `9 MHz` SPI throttling, and Precision Pen 2 stroke wobble on the **Lenovo Tab P11 Gen 2** (`Android 14 S231018`).

**Core Behavior Preserved:**
- **`com.lenovo.penservice` stays ON** (`1.0.8.019320240908`, `enabled=0`).
- Native Settings refresh rate selector (`60Hz / Auto / 120Hz`) stays unlocked.
- Stock hardware vibration (`soc:regulator_vibrator`) remains enabled and untouched.
- Native `EDGE` interrupt trigger (`0x2002`) matching S231018 firmware is preserved.
- SELinux remains `Enforcing`; `userdata` is never wiped.

---

## 1. Two Supported Install Paths

| Path | Partitions Flashed | Root Touch Module Needed? | What You Get |
| :--- | :--- | :--- | :--- |
| **Track A: Full Custom ROM Build (`v7.0.0`)** *(Recommended — verified standalone on `HVA5R4L6`)* | `vbmeta_a`, `vbmeta_vendor_a`, `vbmeta_system_a`, `dtbo_a`, `vendor_boot_a`, `super` (`super_custom.img`) | **No** *(touch module disabled)* | Everything baked natively: `12 MHz` DTBO SPI, rebuilt `himax_mmi.ko` (`H1..H7` + `H_boot` + `H_gm_floor` + `H_gmshow`), `8 px` Himax FW bezel edges + CRC-32C, `vendor_dlkm` Goodix cleanup, `powerscntbl.xml` CPU/GPU touch boost, `surfaceflinger.rc priority -20`, `build.prop` timers, and `/system/usr/idc/himax-*.idc`. |
| **Track B: Minimal `vendor_boot` + Root Module** | `vendor_boot_a` (`vendor_boot_custom.img`) | **Yes** (`releases/tb350xu-s231018-touch-fix.zip`) | Patched `himax_mmi.ko` (`HSEN=1`, `Game Mode=2`, `Idle=0`, `BigPalmInputPolicy` `0->2` lock, Type-B slot ordering, SPI error checks) + Magisk/APatch/KSU userspace IDC, `system.prop`, and `service.sh` PowerHAL floor guard. Keeps `veritymode = enforcing`. |

---

## 2. Supported Hardware & Software

| Item | Verified Specification |
| :--- | :--- |
| **Models** | Lenovo Tab P11 (2nd Gen) — `TB350XU` (LTE) & `TB350FU` (Wi-Fi) |
| **SoC / Clusters / GPU** | MediaTek Helio G99 (`MT6789`) — `policy0` (6x A55, 500–2000 MHz), `policy6` (2x A76, 725–2200 MHz), Mali-G57 MC2 (`13000000.mali`, 390–1100 MHz) |
| **Target Stock ROM** | `TB350XU_USER_S231018_2601050930_MP_ROW` (`TB350XU_S231018_260105_ROW`, Android 14) |
| **Kernel Vermagic** | `5.10.233-android12-9-g9568a331d924 SMP preempt mod_unload modversions aarch64` |
| **Touch Controller & Panel** | Himax `HX83102J`, `Huaqin_BOE`, Project `Tulip_AX6298`, `FW_VER = 0xC402`, Driver `2.1.0.2_Tulip_01` |
| **SPI & Interrupt Lines** | **`12 MHz` (`0x00b71b00`)** `1100a000.spi0`, `IRQ 206` (`mtk-eint 54 Edge himax_tp`), `himax-touchscreen` (`event6`) & `himax-stylus` (`event7`) |

---

## 3. Architecture of Fixes (`BUG-01..BUG-29`)

```text
Layer 0 — Device Tree Overlay (dtbo_custom.img)
  0x1F24            : himax_touch@0 spi-max-frequency 9 MHz (0x00895440) -> 12 MHz (0x00b71b00) + AVB footer

Layer 1 — Kernel Driver (vendor_boot_custom.img -> lib/modules/himax_mmi.ko, +260B .text, 11539 RELAs)
  [P1+P2 / H1]       0x11938, 0x119C8 : Propagate real SPI read status in hx83102j_read_event_stack
  [P3 / H2]          0x23650          : Reject short SPI reads (actual_length != len + 3 -> -EIO + unlock)
  [P4+P5 / H3+H4]    0x0484C, 0x04AEC : Call himax_report_all_leave_event before SPI/exception resets
  [P6]               0x04BC0          : Fix prevent_notch recovery struct offset (#0x3C -> #0x4C)
  [P7+ / H5+]        0x1A514          : Force HSEN=1 (0x10007F14), GameMode=2 (0x10007FE0), Idle=0 when active
  [P9 / H7]          0x037B8          : Check both p_point_num and pre_finger_mask ([x20, #0x90]) on lift
  [P10 / H6]         0x03610, 0x036AC : Emit input_mt_report_slot_state (RELA sym 1496) before coordinates
  [H_gmshow]         0x0BBCC          : Recognize mode == 2 cleanly as "palm mode is on\n" in /proc/game_mode
  [H_gm_floor]       0x14EB4          : Promote mode 0 -> 2 in himax_mcu_set_game_mode (defeats BigPalmInputPolicy resets)
  [H_boot]           0x1BB28          : Relocated private_ts (RELA 275/286) latch HSEN=1/GameMode=2/Idle=0 after ZF FW load

Layer 2 — Super Partition (super_custom.img LP v10.2) OR Root Module (tb350xu-s231018-touch-fix.zip)
  vendor_dlkm_a      : Removed unused gt9886.ko & gt9896s.ko from modules.load (171 -> 169)
  vendor_a           : Himax_firmware_{boe,self_boe,boe_2}.bin Part[2] edge margins 30px (0x1e) -> 8px (0x08) + CRC-32C;
                       powerscntbl.xml MTKPOWER_HINT_APP_TOUCH (Cluster0 4.0G / Cluster1 2.0G / GPU 2 / UCLAMP_MIN_TA=100);
                       vendor/build.prop (hw_hfr_suspend=0, set_idle_timer_ms=0, set_touch_timer_ms=4000)
  system_a           : Baked /system/usr/idc/himax-touchscreen.idc (pressure.calibration=none, size=diameter)
                       and himax-stylus.idc (Precision Pen 2 4096-level physical pressure, filter.level=2);
                       surfaceflinger.rc priority -20; system/build.prop (set_idle_timer_ms=0, touch_timer_ms=4000, fling=30, scroll=20)
```

---

## 4. Reproducible Build & Flash Instructions (`S231018`)

### Prerequisites
- Stock Android 14 ROM **`TB350XU_USER_S231018_2601050930_MP_ROW`** placed next to this repository.
- Unlocked bootloader (`fastboot getvar unlocked` = `yes`). **Never relock the bootloader with patched images.**
- Python 3.10+ with `capstone` and `lz4` (`pip install capstone lz4`) plus Android `adb` and `fastboot`.

### Track A: Build & Flash Full Custom ROM (`dtbo`, `vendor_boot`, `vbmeta*`, `super`)
1. Build `dtbo_custom.img`, `vendor_boot_custom.img`, `himax_mmi_custom.ko`, `vbmeta*.img`, and extract stock `super` slices:
   ```bash
   python tools/custom_rom/build_1_dtbo_vb_slices.py
   ```
   *(Pass `--vendor-boot-only` to rebuild only `vendor_boot_custom.img` and `himax_mmi_custom.ko`.)*
2. Patch ext4 slices via rooted ADB loop mounts (`e2fsck -fn` verified) and repack `super_custom.img` (LP v10.2 sparse):
   ```bash
   python tools/custom_rom/build_2_edit_super.py all
   ```
3. Run static AVB/sparse preflight check:
   ```bash
   python tools/custom_rom/preflight_verify.py
   ```
4. Flash all images safely without touching `userdata`:
   ```bash
   python tools/custom_rom/flash_custom_rom.py --disable-legacy-module
   ```
   *(Or run `tools\custom_rom\flash_custom_rom.cmd` against downloaded GitHub Release assets.)*
5. Verify hardware SRAM, DTBO SPI frequency, IDCs, PenService, and suspend/resume persistence live:
   ```bash
   python tools/custom_rom/live_verify_rom.py
   ```

### Track B: Build & Flash Minimal `vendor_boot` + Root Module Only
1. Build `vendor_boot_custom.img`:
   ```bash
   python tools/patch_vendor_boot.py
   ```
2. Verify SHA-256 matches [`SHA256SUMS.txt`](SHA256SUMS.txt), then flash active slot first:
   ```cmd
   adb reboot bootloader
   fastboot getvar current-slot
   fastboot flash vendor_boot_a vendor_boot_custom.img
   fastboot reboot
   ```
   *(Or run `tools\flash_vendor_boot.cmd`.)*
3. Install [`releases/tb350xu-s231018-touch-fix.zip`](releases/tb350xu-s231018-touch-fix.zip) in **APatch / Magisk / KernelSU Manager** and reboot once.

---

## 5. Quick Live Verification Commands
Via `adb shell su`:
```sh
# 1. Confirm HSEN (0x10007F14) and Game Mode 2 (0x10007FE0)
echo "register,r:x10007F14" > /proc/android_touch/debug && cat /proc/android_touch/debug | head -n 3
echo "register,r:x10007FE0" > /proc/android_touch/debug && cat /proc/android_touch/debug | head -n 3
cat /proc/game_mode

# 2. Confirm 12 MHz SPI clock (Full Custom ROM Track A)
od -An -tx1 -v /sys/firmware/devicetree/base/soc/spi0@1100a000/himax_touch@0/spi-max-frequency

# 3. Confirm baked IDC files & PenService ON
dumpsys input | grep -E "himax|ConfigurationFile" | head -n 10
dumpsys package com.lenovo.penservice | grep enabled=

# 4. Confirm clean kernel log
dmesg | grep -iE "HXTP|himax" | tail -n 15
```

---

## 6. Documentation & Tools Index
- Bug inventory (`BUG-01..BUG-29`): [`docs/ALL_VERIFIED_BUGS.md`](docs/ALL_VERIFIED_BUGS.md)
- Live hardware verification report: [`docs/S231018_VERIFICATION_REPORT.md`](docs/S231018_VERIFICATION_REPORT.md)
- Rollback & recovery guide: [`docs/ROLLBACK.md`](docs/ROLLBACK.md)
- Bootloader & AVB analysis: [`docs/BOOTLOADER_AND_AVB_FEASIBILITY.md`](docs/BOOTLOADER_AND_AVB_FEASIBILITY.md)
- Sensitivity / `HSEN` analysis: [`docs/SENSITIVITY_RESEARCH_AND_TUNING.md`](docs/SENSITIVITY_RESEARCH_AND_TUNING.md)
- USB power & resume flow: [`docs/USB_POWER_AND_RESUME_ANALYSIS.md`](docs/USB_POWER_AND_RESUME_ANALYSIS.md)
- Changelog: [`docs/CHANGELOG.md`](docs/CHANGELOG.md)
- Custom ROM builder suite: [`tools/custom_rom/`](tools/custom_rom/)
- Live touch monitor: [`tools/monitor_touch.py`](tools/monitor_touch.py) / [`tools/monitor_touch.cmd`](tools/monitor_touch.cmd)
