# Changelog — Lenovo Tab P11 Gen 2 (`S231018` Android 14)

- **Device:** Lenovo Tab P11 Gen 2 (`TB350XU` / `TB350FU`)
- **Stock ROM Baseline:** `TB350XU_USER_S231018_2601050930_MP_ROW` (`TB350XU_S231018_260105_ROW`)

---

## `v7.0.0-S231018` (2026-11-29) — Full Custom ROM Build, DTBO 12 MHz SPI & Persistent Game Mode 2 Lock
### Kernel & Hardware Bus (`dtbo` + `vendor_boot` -> `lib/modules/himax_mmi.ko`)
- **DTBO SPI Bus Overclock ([`tools/custom_rom/build_1_dtbo_vb_slices.py`](../tools/custom_rom/build_1_dtbo_vb_slices.py)):** Raised `himax_touch@0` `spi-max-frequency` at `dtbo.img + 0x1F24` from `9 MHz` (`0x00895440`) to **`12 MHz` (`0x00b71b00`)** with updated unsigned AVB hash footer (`dtbo_custom.img`).
- **`H5+` + `H_boot` Hardware Latches ([`tools/patch_vendor_boot.py`](../tools/patch_vendor_boot.py)):** Expanded `.text` to `+260 B` (`0x249C8..0x24ACC`, `11,539` `.rela.text` entries) to latch **`HSEN = 1` (`0x10007F14`)**, **`Game Mode = 2` (`0x10007FE0 = 0xA55A0000`)**, and **`Idle = 0`** both on cold Zero-Flash upload (`H_boot @ 0x1BB28` -> `0x24A94` using relocated `adrp/ldr` on `private_ts` via `R_AARCH64_ADR_PREL_PG_HI21` + `R_AARCH64_LDST64_ABS_LO12_NC`) and on resend (`H5+ @ 0x1A514`).
- **`H_gm_floor` (`0x14EB4` -> `0x24A84`):** Intercepts `mode == 0` writes inside `himax_mcu_set_game_mode` (triggered by Android `TouchscreenServiceManager` / `BigPalmInputPolicy: setBigPalm by hidl v1_0 mode = 0` on foreground app switches) and promotes `w19 = 2` (`Game Mode 2`) while allowing `mode == 1` to pass unchanged.
- **`H_gmshow` (`0x0BBCC` -> `0x24A74`):** Recognizes `mode == 2` cleanly as `"palm mode is on\n"` in `/proc/game_mode`.

### Full `super` Partition Rebuild (`vendor_dlkm_a`, `vendor_a`, `system_a`)
- **`tools/custom_rom/lp_repacker.py` & `build_2_edit_super.py`:** Rebuilds LP v10.2 `super_custom.img` across all 6 metadata slots (`0x3000..0x53000`) + `e2fsck -fn` verified ext4 images so no Magisk runtime module is required (and `com.lenovo.penservice` stays **ON**):
  - **`vendor_dlkm_a`:** Removed unused `gt9886.ko` and `gt9896s.ko` from `/vendor_dlkm/lib/modules/modules.load` (`171 -> 169` entries).
  - **`vendor_a`:** Patched `Himax_firmware_boe.bin`, `Himax_firmware_self_boe.bin`, and `Himax_firmware_boe_2.bin` (`Part[2] @ 0x294FE`, 4 edge suppression borders `+0x1E6, +0x1EB, +0x1F0, +0x1F5` reduced from **`0x1e` (`30 px`) -> `0x08` (`8 px`)** with full 11-part Himax CRC-32C `0x82F63B78` validation); updated `/vendor/etc/powerscntbl.xml` (`MTKPOWER_HINT_APP_TOUCH` Cluster 1 `2.0 GHz`, Cluster 0 `4.0 GHz` request, GPU `2`, `UCLAMP_MIN_TA=100`); updated `/vendor/build.prop` (`hw_hfr_suspend=0`, `set_idle_timer_ms=0`, `set_touch_timer_ms=4000`).
  - **`system_a`:** Baked `/system/usr/idc/himax-touchscreen.idc` and `/system/usr/idc/himax-stylus.idc`, set `/system/etc/init/surfaceflinger.rc` `priority -20`, and tuned `/system/build.prop` (`set_idle_timer_ms=0`, `set_touch_timer_ms=4000`, `input_fling.boost_velocity=30`, `input_scroll.boost_distance=20`).
- **Companion Root Module (`magisk_module/`):** Aligned `service.sh` (`echo 2 > /proc/game_mode`), `system.prop`, and `module.prop` (`v7.0.0-S231018`) for users flashing only `vendor_boot_custom.img` + root module.

---

## `v2.0-S231018` (2026-11-25) — Verified Complete Kernel + Userspace Suite
### Kernel (`vendor_boot` -> `lib/modules/himax_mmi.ko`)
- Replaced legacy patch scripts with unified reproducible builder [`tools/patch_vendor_boot.py`](../tools/patch_vendor_boot.py) backed by clean library [`tools/vendor_boot_image.py`](../tools/vendor_boot_image.py).
- Implemented S231018 hooks `H1..H7` (`[P1..P7, P9, P10]`) on stock `himax_mmi.ko` (`5.10.233-android12-9-g9568a331d924`, driver `2.1.0.2_Tulip_01`):
  - **Type-B ordering (`H6`):** Appends `R_AARCH64_CALL26` relocation for `input_mt_report_slot_state` (`sym 1496`) in `.rela.text.himax_report_data_init`, eliminating `InputReader` `0x35/0x36` typing drops while preserving PAC/SCS/CFI and keeping `WIDTH_MAJOR`/`PRESSURE`/`X/Y` intact.
  - **Dual finger mask (`H7`):** Checks both `p_point_num` and `pre_finger_mask` (`[x20, #0x90]`) on release (`0x037B8`).
  - **SPI reliability (`H1`, `H2`, `H3`, `H4`, `P6`):** Propagates read errors via unused `[sp+0]`, checks `spi_message.actual_length` (`-EIO` + mutex unlock), calls `himax_report_all_leave_event` prior to resets, and fixes `prevent_notch` struct offset `#0x3C -> #0x4C`.
  - **High-Sensitivity mode (`H5`):** Activates `HSEN` (`0x10007F14 = 0xA55AA55A`) whenever awake (`!ts->suspended`), verified live on boot & resume.
  - **Native `EDGE` IRQ preserved (`0x2002`):** Dropped the older Level-Low (`0x2008`) override that caused delayed key releases on S231018.

### APatch / Magisk / KernelSU Module (`magisk_module/` -> `releases/tb350xu-s231018-touch-fix.zip`)
- Restored `ro.surface_flinger.set_touch_timer_ms=2000` in `system.prop` (fixes mid-typing 200ms refresh drops while keeping native Settings `60Hz / Auto / 120Hz` unlocked).
- Rewrote `service.sh` with a zero-fork `/sys/class/leds/lcd-backlight/brightness` loop (`2s` awake / `5s` asleep) using `raise_if_lt` to prevent `mtkpower@1.0-service` PowerHAL resets of GPU/CPU/`thrm_enable`/`sugov_ext`/`uclamp.latency_sensitive` without fighting active launch bursts.
- Moved `echo 0 > /proc/game_mode` to one-shot boot/wake initialization, removing periodic SPI reads and `[HXTP][ERROR]` kernel log spam.
- Removed unused `himax_tp.idc`, removed vibrator unbinding (stock haptics intact), and added deterministic packager [`tools/pack_module.py`](../tools/pack_module.py) + safe A/B flasher [`tools/flash_vendor_boot.cmd`](../tools/flash_vendor_boot.cmd).
- Added `.gitattributes` (LF enforcement on shell/prop/idc/py/md) and pruned legacy & experimental docs/scripts.

---

## Earlier S231018 Milestones
- Initial S231018 `vendor_boot` Type-B reordering prototype, `himax-stylus.idc` (`Precision Pen 2`), and early `.idc` calibration research.
