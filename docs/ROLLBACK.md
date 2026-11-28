# Rollback & Safe Flashing Guide (`TB350XU` / `TB350FU` S231018)

- **Partitions Modified (Standalone `vendor_boot` mode):** `vendor_boot` (`vendor_boot_a` / `vendor_boot_b`)
- **Partitions Modified (Full Custom ROM `v7.0.0` mode):** `vbmeta`, `vbmeta_vendor`, `vbmeta_system`, `dtbo`, `vendor_boot`, and `super` (`userdata` and `boot` are never wiped)
- **Stock S231018 `vendor_boot.img` SHA-256:** `0c06ebe186f39b1ec64398fc8e3bad74b0c2a7c4fae8134822f7adcc12c0a7c4`

---

## 1. Safety Rules Before Flashing
1. **Unlocked Bootloader Required:** Verify `fastboot getvar unlocked` prints `yes`. Do not flash modified images on a locked device.
2. **Never Relock Bootloader:** Relocking with any modified `vendor_boot`, `dtbo`, `vbmeta`, `super`, or rooted `boot` partition causes a Red State hard-brick (see [`BOOTLOADER_AND_AVB_FEASIBILITY.md`](BOOTLOADER_AND_AVB_FEASIBILITY.md)).
3. **Preserve `userdata`:** Do **not** run `fastboot -w` or `fastboot erase userdata`.
4. **Flash Active Slot First:** Keep the inactive `_b` slot untouched during initial verification so you retain an immediate slot-switch fallback for slot-specific partitions (`vendor_boot`, `dtbo`, `vbmeta*`).

---

## 2. Flashing Only `vendor_boot_custom.img` (Minimal Mode)

1. Reboot to fastboot and inspect active slot (`a` or `b`):
   ```cmd
   adb reboot bootloader
   fastboot devices
   fastboot getvar current-slot
   fastboot getvar unlocked
   ```
2. Flash active slot only first (`_a` shown; use `_b` if `current-slot: b`) and boot to test while leaving the other slot untouched:
   ```cmd
   fastboot flash vendor_boot_a vendor_boot_custom.img
   fastboot reboot
   ```
   *(Or run `tools\flash_vendor_boot.cmd` interactively.)*

---

## 3. Flashing Full Custom ROM Images (`v7.0.0`)

Use [`tools/custom_rom/flash_custom_rom.py`](../tools/custom_rom/flash_custom_rom.py) (or `tools\custom_rom\flash_custom_rom.cmd`) or run manually against stock slot `_a`:
```cmd
fastboot --disable-verity --disable-verification flash vbmeta_a vbmeta_custom.img
fastboot flash vbmeta_vendor_a vbmeta_vendor_custom.img
fastboot flash vbmeta_system_a vbmeta_system_custom.img
fastboot flash dtbo_a dtbo_custom.img
fastboot flash vendor_boot_a vendor_boot_custom.img
fastboot flash super super_custom.img
fastboot reboot
```

---

## 4. Immediate Rollback to Stock

### Option A: Switch Slot via Fastboot (Only if `super` was NOT flashed)
```cmd
fastboot set_active other
fastboot reboot
```

### Option B: Reflash Stock S231018 Partitions via Fastboot
From fastboot mode (hold **Power + Volume Down** while powering on):
```cmd
fastboot flash vbmeta_a "TB350XU_USER_S231018_2601050930_MP_ROW\image\vbmeta.img"
fastboot flash vbmeta_vendor_a "TB350XU_USER_S231018_2601050930_MP_ROW\image\vbmeta_vendor.img"
fastboot flash vbmeta_system_a "TB350XU_USER_S231018_2601050930_MP_ROW\image\vbmeta_system.img"
fastboot flash dtbo_a "TB350XU_USER_S231018_2601050930_MP_ROW\image\dtbo.img"
fastboot flash vendor_boot_a "TB350XU_USER_S231018_2601050930_MP_ROW\image\vendor_boot.img"
fastboot flash super "TB350XU_USER_S231018_2601050930_MP_ROW\image\super.img"
fastboot reboot
```
*(If you only flashed `vendor_boot_a`, you only need to reflash stock `vendor_boot.img`.)*

### Option C: Disable or Remove Userspace Module Only
- Disable or remove **Lenovo Tab P11 Gen 2 Touch & Performance Fix (S231018)** in APatch / Magisk / KernelSU Manager and reboot, or over ADB:
  ```bash
  adb shell su -c "touch /data/adb/modules/tb350xu_touch_fix/remove"
  adb reboot
  ```

---

## 5. Full Firmware Rescue (Lenovo RSA / LMSA)
If fastboot itself is unavailable, use **Lenovo Rescue and Smart Assistant (RSA)** on Windows (hold **Volume Up** while connecting USB) to restore the complete official `TB350XU` / `TB350FU` factory image.
