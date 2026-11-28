#!/usr/bin/env python3
"""
Controlled bootloader safety check & fastboot flasher for TB350XU Custom ROM:
vbmeta_a (--disable-verity --disable-verification), vbmeta_vendor_a, vbmeta_system_a,
dtbo_a, vendor_boot_a, and super_custom.img (optional --skip-super).
Never locks bootloader or wipes userdata.
"""

import argparse
import gzip
import lzma
import pathlib
import subprocess
import time

from _common import DEFAULT_OUT_DIR, find_sdk_tool


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(cmd)}", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout:
        print(r.stdout, end="", flush=True)
    if r.stderr:
        print(r.stderr, end="", flush=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"Command failed rc={r.returncode}: {cmd}")
    return r


def maybe_reassemble_super(out_dir: pathlib.Path) -> pathlib.Path:
    sp = out_dir / "super_custom.img"
    if sp.exists():
        return sp
    xz_parts = sorted(out_dir.glob("super_custom.img.xz.part*"))
    gz_parts = sorted(out_dir.glob("super_custom.img.gz.part*"))
    raw_parts = sorted(out_dir.glob("super_custom.img.part*"))
    if xz_parts:
        print(f"[*] Decompressing & joining {len(xz_parts)} .xz parts -> {sp.name} ...")
        combined = out_dir / "super_custom.img.xz"
        with open(combined, "wb") as fout:
            for p in xz_parts:
                fout.write(p.read_bytes())
        with lzma.open(combined, "rb") as fin, open(sp, "wb") as fout:
            while buf := fin.read(8 * 1024 * 1024):
                fout.write(buf)
        combined.unlink(missing_ok=True)
    elif gz_parts:
        print(f"[*] Decompressing & joining {len(gz_parts)} .gz parts -> {sp.name} ...")
        combined = out_dir / "super_custom.img.gz"
        with open(combined, "wb") as fout:
            for p in gz_parts:
                fout.write(p.read_bytes())
        with gzip.open(combined, "rb") as fin, open(sp, "wb") as fout:
            while buf := fin.read(8 * 1024 * 1024):
                fout.write(buf)
        combined.unlink(missing_ok=True)
    elif raw_parts:
        print(f"[*] Joining {len(raw_parts)} parts -> {sp.name} ...")
        with open(sp, "wb") as fout:
            for p in raw_parts:
                with open(p, "rb") as fin:
                    while buf := fin.read(8 * 1024 * 1024):
                        fout.write(buf)
    return sp


def main() -> None:
    ap = argparse.ArgumentParser(description="Flash TB350XU Custom ROM images safely via fastboot")
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--serial", default=None)
    ap.add_argument("--adb", default=None)
    ap.add_argument("--fastboot", default=None)
    ap.add_argument("--skip-super", action="store_true", help="Flash only vbmeta*, dtbo_a, and vendor_boot_a")
    ap.add_argument("--already-fastboot", action="store_true", help="Skip ADB reboot bootloader step")
    ap.add_argument("--disable-legacy-module", action="store_true", help="Disable /data/adb/modules/tb350xu_master_touch_fix before reboot")
    args = ap.parse_args()

    fb_exe = args.fastboot or find_sdk_tool("fastboot")
    adb_exe = None if args.already_fastboot else (args.adb or find_sdk_tool("adb"))
    sel = ["-s", args.serial] if args.serial else []

    if not args.already_fastboot:
        if args.disable_legacy_module:
            subprocess.run([adb_exe] + sel + ["shell", "su -c 'touch /data/adb/modules/tb350xu_master_touch_fix/disable 2>/dev/null || true'"])
        run([adb_exe] + sel + ["reboot", "bootloader"])

    print("[*] Waiting for fastboot device...", flush=True)
    for _ in range(45):
        d = subprocess.run([fb_exe, "devices"], capture_output=True, text=True)
        if (args.serial and args.serial in d.stdout) or (not args.serial and "fastboot" in d.stdout):
            break
        time.sleep(1)
    else:
        raise RuntimeError("Device did not appear in fastboot mode within 45s")

    gv = lambda var: run([fb_exe] + sel + ["getvar", var]).stderr
    prod = gv("product")
    unl = gv("unlocked")
    slot = gv("current-slot")
    assert "unlocked: yes" in unl.lower(), f"Bootloader not unlocked! {unl}"
    sfx = "_b" if "current-slot: b" in slot.lower() else "_a"
    print(f"[+] Fastboot safety checks OK ({prod.strip()}, unlocked=yes, slot={sfx})", flush=True)

    run([fb_exe] + sel + ["--disable-verity", "--disable-verification", "flash", f"vbmeta{sfx}", str(args.out_dir / "vbmeta_custom.img")])
    run([fb_exe] + sel + ["flash", f"vbmeta_vendor{sfx}", str(args.out_dir / "vbmeta_vendor_custom.img")])
    run([fb_exe] + sel + ["flash", f"vbmeta_system{sfx}", str(args.out_dir / "vbmeta_system_custom.img")])
    run([fb_exe] + sel + ["flash", f"dtbo{sfx}", str(args.out_dir / "dtbo_custom.img")])
    run([fb_exe] + sel + ["flash", f"vendor_boot{sfx}", str(args.out_dir / "vendor_boot_custom.img")])
    if not args.skip_super:
        sp = maybe_reassemble_super(args.out_dir)
        assert sp.exists(), f"Missing {sp}"
        run([fb_exe] + sel + ["flash", "super", str(sp)])

    run([fb_exe] + sel + ["reboot"])
    print("[+] Flash complete; rebooting!")


if __name__ == "__main__":
    main()
