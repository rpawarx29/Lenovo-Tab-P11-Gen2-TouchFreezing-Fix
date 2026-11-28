#!/usr/bin/env python3
"""Verify sparse super_custom.img integrity, AVB metadata of all non-super images, and optional device status."""

import argparse
import pathlib
import struct
import subprocess
import sys

from _common import AVBTOOL, DEFAULT_OUT_DIR, find_sdk_tool, sha256_file


def verify_sparse(sp: pathlib.Path) -> None:
    fsize = sp.stat().st_size
    with open(sp, "rb") as f:
        hdr = f.read(28)
        magic, maj, min_, fhs, chs, blk_sz, tot_blks, tot_chunks, _ = struct.unpack("<IHHHHIIII", hdr)
        assert magic == 0xED26FF3A and maj == 1 and min_ == 0 and fhs == 28 and chs == 12
        acc_blks = 0
        for i in range(tot_chunks):
            ctype, _res, cblks, csz = struct.unpack("<HHII", f.read(12))
            assert ctype in (0xCAC1, 0xCAC2, 0xCAC3), f"Bad chunk {i}: {hex(ctype)}"
            payload = csz - 12
            if ctype == 0xCAC1:
                assert payload == cblks * blk_sz
                f.seek(payload, 1)
            elif ctype == 0xCAC2:
                assert payload == 4
                f.seek(4, 1)
            acc_blks += cblks
        end_pos = f.tell()
        assert acc_blks == tot_blks, f"blk mismatch {acc_blks} != {tot_blks}"
        assert end_pos == fsize, f"EOF mismatch {end_pos} != {fsize}"
    print(f"[+] Sparse {sp.name} verified: {tot_chunks} chunks, {tot_blks} x {blk_sz}B = {tot_blks * blk_sz:,} B, EOF exact ({fsize:,} B)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Preflight static & device check before flashing TB350XU Custom ROM")
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--serial", default=None)
    ap.add_argument("--adb", default=None)
    ap.add_argument("--skip-device", action="store_true")
    args = ap.parse_args()

    sp = args.out_dir / "super_custom.img"
    if sp.exists():
        verify_sparse(sp)
    else:
        print(f"[!] Note: {sp} not present; skipping sparse super check.")

    for fn in ("dtbo_custom.img", "vendor_boot_custom.img", "vbmeta_custom.img", "vbmeta_vendor_custom.img", "vbmeta_system_custom.img"):
        p = args.out_dir / fn
        subprocess.run([sys.executable, str(AVBTOOL), "info_image", "--image", str(p)], capture_output=True, text=True, check=True)
        print(f"[+] AVB OK: {fn:26s} size={p.stat().st_size:10,d} B sha256={sha256_file(p)}")

    if args.skip_device:
        return
    try:
        adb_exe = args.adb or find_sdk_tool("adb")
    except FileNotFoundError:
        print("[!] adb not found; skipping live device preflight check.")
        return

    cmd = [adb_exe] + (["-s", args.serial] if args.serial else []) + ["shell", "su -c sh"]
    r = subprocess.run(cmd, input=b"dumpsys battery | grep -E 'level:|status:|powered'; getprop ro.boot.slot_suffix; getprop ro.boot.verifiedbootstate; dumpsys package com.lenovo.penservice | grep -E 'enabled=' | head -n 3\nexit\n", capture_output=True)
    print(r.stdout.decode(errors="replace"))


if __name__ == "__main__":
    main()
