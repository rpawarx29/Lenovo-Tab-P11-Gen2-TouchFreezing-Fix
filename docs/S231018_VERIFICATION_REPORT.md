# S231018 Verification Report

- **Device Under Test:** Lenovo Tab P11 Gen 2 (`TB350XU`, Serial `HVA5R4L6`)
- **ROM Build:** `TB350XU_USER_S231018_2601050930_MP_ROW` (`ro.build.display.id = TB350XU_S231018_260105_ROW`)
- **Kernel Vermagic:** `5.10.233-android12-9-g9568a331d924 SMP preempt mod_unload modversions aarch64`
- **Touch Hardware:** Himax `HX83102J` | Panel `Huaqin_BOE` | Project `Tulip_AX6298` | `FW_VER = 0xC402` | Driver `2.1.0.2_Tulip_01`
- **Verified Configurations:** Both `v7.0.0` Full Custom ROM (`dtbo_custom` + `vendor_boot_custom` + `vbmeta*` + `super_custom`, legacy touch Magisk module disabled, `com.lenovo.penservice` `1.0.8.019320240908` ON) and minimal `vendor_boot` + root module

---

## 1. Hardware & Boot Environment Telemetry (`v7.0.0` Live)

| Telemetry Item | Observed Live Value (`HVA5R4L6`) |
| :--- | :--- |
| Active Slot / Bootloader / SELinux | `_a` / `unlocked` (`orange`) / **`Enforcing`** |
| SPI & IRQ Allocation | **`12 MHz` (`0x00b71b00`)** live DTBO, `IRQ 206` (`mtk-eint 54 Edge himax_tp`) |
| Interrupt Trigger (`/proc/android_touch/debug`) | Native `EDGE` trigger (`0x2002`) preserved |
| Loaded Touch Module | `himax_mmi` (`294,912` B in RAM); `gt9886` / `gt9896s` absent (`0` in `lsmod` & `modules.load`, `169` entries) |
| Live SRAM `0x10007F14` (`HSEN`) | `0x5A 0xA5 0x5A 0xA5` (`HSEN = 1`, persists across sleep -> wake) |
| Live SRAM `0x10007FE0` (`Game Mode 2`) | `0x00 0x00 0x5A 0xA5` (`Game Mode = 2`, persists across sleep -> wake & `setBigPalm(0)` app switches) |
| Live SRAM `0x10007268` (`Part[2]` Edges) | `0x07 0xD0 0x08 ...`, CRC `0x4A 0x72 0x6D 0xFA`, `himax_sram_write_crc_check, HW CRC OK in 1 time` |
| `/proc/game_mode` | `2\npalm mode is on` |
| Input Bindings (`dumpsys input`) | `/system/usr/idc/himax-touchscreen.idc` (`pressure.calibration=none`, `size=diameter`) & `/system/usr/idc/himax-stylus.idc` (`pressure.scale=0.000244140625`, `4096` levels, `filter.level=2`) baked cleanly (`0` bind-mounts) |
| Display / Scheduler / PowerHAL | `set_idle_timer_ms=0`, `set_touch_timer_ms=4000`, `hw_hfr_suspend=0`, `LGSI` fling `30` / scroll `20`, `surfaceflinger.rc` `priority -20` (`NI=-8` live), `powerscntbl.xml` Cluster 1 `2.0 GHz` |
| MT6789 Verified OPP Ranges | `policy0`: `500000..2000000` (24 steps) \| `policy6`: `725000..2200000` (16 steps) \| `13000000.mali`: `390000000..1100000000` (45 steps) |

---

## 2. `v7.0.0` Built Artifact Integrity (`SHA256SUMS.txt`)

| File | Bytes | Verified SHA-256 |
| :--- | ---: | :--- |
| Stock `TB350XU_USER_S231018.../vendor_boot.img` | `67,108,864` | `0c06ebe186f39b1ec64398fc8e3bad74b0c2a7c4fae8134822f7adcc12c0a7c4` |
| Stock `lib/modules/himax_mmi.ko` | `591,808` | `1085f0a9b0b12dabb6a1c658982798b1bc152dddc44abae055378a7ff6ed8b29` |
| Custom `vendor_boot_custom.img` | `67,108,864` | `92b27ef82b8143ad22ef53b08edf5d4bc72bb2be360865b9c6f6d004cde3970d` |
| Custom `himax_mmi_custom.ko` | `592,136` | `025f6a2c74b666f03d613a87864045c3d61a9b42836874a7b0c15b6abe0a5e8c` |
| Custom `dtbo_custom.img` (`12 MHz` SPI) | `8,388,608` | `4047febdb47a5204b1f345613d6f998af6e611637a5422a74a53bb907a0c73b5` |
| Custom `vbmeta_custom.img` (`Flags: 3`) | `8,192` | `6e3bd0f74679e81b17d097f4c687b4d987b07ed8bf5041d269c37b286954a79` |
| Custom `vbmeta_system_custom.img` (`Flags: 3`) | `4,096` | `57becc17a2c6d1484b0fbc608d379a7de48273a8d2e49a76639a9a04139a6d2a` |
| Custom `vbmeta_vendor_custom.img` (`Flags: 3`) | `4,096` | `8c1f044294368bcd6f9bbcdf513f1184c7cd445fd7c32248a73f7fdd322ee2b5` |
| Custom `super_custom.img` (LP v10.2 sparse, 339 chunks) | `8,402,985,160` | `a7f9164ca98497799032f9c833b48d9877000fde769299ca7421b17839ad523e` |

### `.text` & `.rela.text` Hook Summary (`himax_mmi_custom.ko`, `+260` Bytes)
- `.text` expanded from `0x249C8` to `0x24ACC` (`11,539` `.rela.text` entries: `11,536` stock + `sym 1496` `R_AARCH64_CALL26` at `0x24A54`, plus `sym 1518 private_ts` `R_AARCH64_ADR_PREL_PG_HI21` at `0x24A98` and `R_AARCH64_LDST64_ABS_LO12_NC` at `0x24A9C`).

| Hook | Callsite(s) | Original Code | Hook Logic | Offset Range |
| :---: | :--- | :--- | :--- | :--- |
| **H1 `[P1+P2]`** | `0x11938`, `0x119C8` | `ldrb w8, [x8, #0x9c]`, `mov w0, #1` | Captures `(w0 == 0)` to `[sp]`; returns `[sp]` via `ldr w0, [sp]` | `0x249C8..0x249DC` |
| **H2 `[P3]`** | `0x23650` | `mov w2, w19` | Verifies `[x29, #-0x44] == w23`, else jumps to `-EIO` (`0x23744`) + mutex unlock | `0x249DC..0x249F0` |
| **H3 `[P4]`** | `0x0484C` | `mov w1, #1` | Calls `himax_report_all_leave_event(x19)` (`0x054E8`) before read-fail reset | `0x249F0..0x24A00` |
| **H4 `[P5]`** | `0x04AEC` | `blr x21` | Calls `himax_report_all_leave_event(x19)` (`0x054E8`) before excp reset | `0x24A00..0x24A10` |
| **`[P6]`** | `0x04BC0` | `add x0, x8, #0x3c` | Direct instruction update to `add x0, x8, #0x4c` (`00310191`) | Inline |
| **H5+ `[P7+]`** | `0x1A514` | `ldr x9, [x19, #0x4c0]` | Saves `x8/x30`; if active (`[x19,#1]==0`), sets `HSEN=1`, `GameMode=2`, `Idle=0` | `0x24A10..0x24A44` |
| **H6 `[P10]`** | `0x03610`, `0x036AC` | `ldr x0, [x20, #0x170]`, `b #0x3584` | Emits `input_mt_report_slot_state(dev,0,w24)` early; loop tail -> `0x03594` | `0x24A44..0x24A64` |
| **H7 `[P9]`** | `0x037B8` | `cbz w8, #0x3960` | Checks `w8 \| [x20, #0x90]` (`pre_finger_mask`) before skipping release | `0x24A64..0x24A74` |
| **H_gmshow** | `0x0BBCC` | `b.ne #0xbc04` | Routes `w20 == 2` cleanly to `"palm mode is on\n"` (`0x0BBD0`) | `0x24A74..0x24A84` |
| **H_gm_floor** | `0x14EB4` | `cmp w19, #2` | Promotes `w19 == 0 -> w19 = 2` so `setBigPalm(0)` cannot disable Game Mode 2 | `0x24A84..0x24A94` |
| **H_boot** | `0x1BB28` | `ldp x29, x30, [sp, #0x30]` | Uses relocated `private_ts`; latches `HSEN=1`, `GameMode=2`, `Idle=0` after ZF load | `0x24A94..0x24ACC` |

---

## 3. Live `v7.0.0` Verification Results (`live_verify_rom.py`)
1. `VERDICT: PASS` across all checks before and after a full `KEYCODE_SLEEP -> KEYCODE_WAKEUP` suspend/resume cycle with legacy Magisk touch module disabled (`MODULE_DISABLED=1`) and `com.lenovo.penservice` enabled (`enabled=0`).
2. `dmesg` showed `0` `[HXTP]` errors, `0` kernel oops/panics, and `0` SELinux `avc: denied` denials on any modified file; `himax_sram_write_crc_check, HW CRC OK in 1 time` succeeded cleanly on wake.
3. Launching `com.android.settings` triggered `TouchscreenServiceManager: setBigPalm by hidl v1_0 mode = 0` in `logcat`; `H_gm_floor` intercepted `cmd is 0 -> mode is 2`, keeping `/proc/game_mode` at `2 palm mode is on` and `0x10007FE0` at `0x00 0x00 0x5A 0xA5`.
