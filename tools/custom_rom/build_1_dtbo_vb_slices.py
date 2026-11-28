#!/usr/bin/env python3
"""
Step 1 of TB350XU Custom ROM build:
1. Build dtbo_custom.img (12 MHz SPI + updated AVB hash footer)
2. Build himax_mmi_custom.ko & vendor_boot_custom.img (delegating to tools/patch_vendor_boot.py)
3. Build vbmeta_custom.img, vbmeta_vendor_custom.img, vbmeta_system_custom.img (--flags 3)
4. Stream-extract stock super.img -> work/slices/*.img (exact LP extents)
"""

import argparse
import hashlib
import pathlib
import struct
import subprocess
import sys

from _common import AVBTOOL, DEFAULT_OUT_DIR, DEFAULT_STOCK_IMG_DIR, DEFAULT_WORK_DIR, TOOLS_DIR, sha256_bytes

sys.path.insert(0, str(TOOLS_DIR))
import patch_vendor_boot as pvb  # noqa: E402


def update_unsigned_avb_footer_partition(part_data: bytes, part_name: str, vbmeta_off: int, orig_sz: int, vbmeta_sz: int) -> bytes:
    out = bytearray(part_data)
    payload = bytes(out[:orig_sz])
    v = bytearray(out[vbmeta_off : vbmeta_off + vbmeta_sz])
    assert v[:4] == b"AVB0"
    auth, aux = struct.unpack_from(">QQ", v, 12)
    algo = struct.unpack_from(">I", v, 28)[0]
    assert auth == 0 and algo == 0 and len(v) == 256 + aux
    off, size = struct.unpack_from(">QQ", v, 96)
    o = 256 + off
    end = o + size
    found = 0
    while o < end:
        tag, n = struct.unpack_from(">QQ", v, o)
        body = o + 16
        if tag == 2:
            pn, sl, dl, _flags = struct.unpack_from(">IIII", v, body + 40)
            assert v[body + 8 : body + 40].split(b"\0")[0] == b"sha256" and dl == 32
            assert bytes(v[body + 116 : body + 116 + pn]) == part_name.encode()
            salt = bytes(v[body + 116 + pn : body + 116 + pn + sl])
            struct.pack_into(">Q", v, body, orig_sz)
            v[body + 116 + pn + sl : body + 116 + pn + sl + dl] = hashlib.sha256(salt + payload).digest()
            found += 1
        o += 16 + n
    assert found == 1
    out[vbmeta_off : vbmeta_off + vbmeta_sz] = v
    return bytes(out)


def build_dtbo(stock_img_dir: pathlib.Path, out_dir: pathlib.Path) -> pathlib.Path:
    stock_dtbo = (stock_img_dir / "dtbo.img").read_bytes()
    assert len(stock_dtbo) == 8388608
    old_freq = struct.pack(">I", 9000000)   # 0x00895440
    new_freq = struct.pack(">I", 12000000)  # 0x00b71b00
    assert stock_dtbo.count(old_freq) == 1, f"Expected 1 occurrence of 9MHz in dtbo, found {stock_dtbo.count(old_freq)}"
    pos = stock_dtbo.find(old_freq)
    assert pos == 0x1F24, f"Unexpected dtbo freq pos 0x{pos:x}"
    patched = bytearray(stock_dtbo)
    patched[pos : pos + 4] = new_freq
    final_dtbo = update_unsigned_avb_footer_partition(bytes(patched), "dtbo", 40960, 38928, 576)
    out_path = out_dir / "dtbo_custom.img"
    out_path.write_bytes(final_dtbo)
    r = subprocess.run([sys.executable, str(AVBTOOL), "info_image", "--image", str(out_path)], capture_output=True, text=True, check=True)
    assert "Image Size:            38928 bytes" in r.stdout
    print(f"[+] Built {out_path.name}: {len(final_dtbo)} B, freq 9MHz -> 12MHz @ 0x{pos:x}, SHA256={sha256_bytes(final_dtbo)}")
    return out_path


def build_vbmetas(stock_img_dir: pathlib.Path, out_dir: pathlib.Path) -> None:
    specs = [
        ("vbmeta.img", "vbmeta_custom.img", 8192),
        ("vbmeta_vendor.img", "vbmeta_vendor_custom.img", 4096),
        ("vbmeta_system.img", "vbmeta_system_custom.img", 4096),
    ]
    for src_nm, dst_nm, pad in specs:
        src = stock_img_dir / src_nm
        dst = out_dir / dst_nm
        subprocess.run([
            sys.executable, str(AVBTOOL), "make_vbmeta_image",
            "--flags", "3",
            "--padding_size", str(pad),
            "--include_descriptors_from_image", str(src),
            "--output", str(dst),
        ], check=True)
        info = subprocess.run([sys.executable, str(AVBTOOL), "info_image", "--image", str(dst)], capture_output=True, text=True, check=True)
        assert "Flags:                    3" in info.stdout
        print(f"[+] Built {dst.name}: {dst.stat().st_size} B, Flags=3 verified (SHA256={sha256_bytes(dst.read_bytes())})")


def extract_super_slices(stock_img_dir: pathlib.Path, work_dir: pathlib.Path) -> None:
    slice_dir = work_dir / "slices"
    slice_dir.mkdir(parents=True, exist_ok=True)
    sup_sparse = stock_img_dir / "super.img"
    sup_raw = work_dir / "super_stock_raw.img"
    if not sup_raw.exists():
        print("[*] Converting sparse super.img -> super_stock_raw.img ...")
        with open(sup_sparse, "rb") as fin, open(sup_raw, "wb") as fout:
            magic, maj, _min, fh_sz, ch_sz, blk_sz, tot_blks, tot_chunks, _ = struct.unpack("<IHHHHIIII", fin.read(28))
            assert magic == 0xED26FF3A and maj == 1
            if fh_sz > 28:
                fin.read(fh_sz - 28)
            for _ in range(tot_chunks):
                ctype, _res, cblks, _csz = struct.unpack("<HHII", fin.read(12))
                if ch_sz > 12:
                    fin.read(ch_sz - 12)
                out_len = cblks * blk_sz
                if ctype == 0xCAC1:
                    rem = out_len
                    while rem > 0:
                        buf = fin.read(min(rem, 4 * 1024 * 1024))
                        assert buf
                        fout.write(buf)
                        rem -= len(buf)
                elif ctype == 0xCAC2:
                    fill = fin.read(4)
                    chunk = fill * 1024
                    rem = out_len
                    while rem >= len(chunk):
                        fout.write(chunk)
                        rem -= len(chunk)
                    if rem:
                        fout.write(fill * (rem // 4))
                elif ctype == 0xCAC3:
                    fout.seek(out_len, 1)
                elif ctype == 0xCAC4:
                    fin.read(4)
                else:
                    raise ValueError(f"Unknown sparse chunk {hex(ctype)}")
            fout.truncate(tot_blks * blk_sz)
        print(f"[+] Wrote {sup_raw.name}: {sup_raw.stat().st_size} B")

    with open(sup_raw, "rb") as f:
        f.seek(0x3000)
        head = f.read(4096)
    m_magic, _maj, _min, hdr_sz, _, _tsz, _ = struct.unpack_from("<IHHI32sI32s", head, 0)
    assert m_magic == 0x414C5030
    descs = [struct.unpack_from("<III", head, 80 + i * 12) for i in range(4)]
    po, pn, pe = descs[0]
    eo, _en, ee = descs[1]
    tbase = hdr_sz
    parts = {}
    for i in range(pn):
        nm, _attr, fe, ne, _gi = struct.unpack_from("<36sIIII", head, tbase + po + i * pe)
        nm = nm.split(b"\x00")[0].decode()
        if ne == 1:
            nsec, _tt, td, _ts = struct.unpack_from("<QIQI", head, tbase + eo + fe * ee)
            parts[nm] = (td * 512, nsec * 512)
    with open(sup_raw, "rb") as fin:
        for nm, (off, sz) in parts.items():
            dst = slice_dir / f"{nm}.img"
            if dst.exists() and dst.stat().st_size == sz:
                continue
            print(f"[*] Extracting {nm}.img ({sz} B @ 0x{off:x})...")
            fin.seek(off)
            with open(dst, "wb") as fout:
                rem = sz
                while rem > 0:
                    buf = fin.read(min(rem, 8 * 1024 * 1024))
                    assert buf
                    fout.write(buf)
                    rem -= len(buf)
    print("[+] Extracted slices:", [p.name for p in sorted(slice_dir.iterdir())])


def main() -> None:
    ap = argparse.ArgumentParser(description="Build DTBO, vendor_boot, vbmeta*, and extract super slices")
    ap.add_argument("--stock-dir", type=pathlib.Path, default=DEFAULT_STOCK_IMG_DIR)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--work-dir", type=pathlib.Path, default=DEFAULT_WORK_DIR)
    ap.add_argument("--vendor-boot-only", action="store_true", help="Only rebuild himax_mmi_custom.ko and vendor_boot_custom.img")
    ap.add_argument("--skip-super-extract", action="store_true", help="Skip extracting super.img slices")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.work_dir.mkdir(parents=True, exist_ok=True)

    pvb.build_image(
        args.stock_dir / "vendor_boot.img",
        args.out_dir / "vendor_boot_custom.img",
        args.out_dir / "himax_mmi_custom.ko",
    )
    if args.vendor_boot_only:
        return

    build_dtbo(args.stock_dir, args.out_dir)
    build_vbmetas(args.stock_dir, args.out_dir)
    if not args.skip_super_extract:
        extract_super_slices(args.stock_dir, args.work_dir)


if __name__ == "__main__":
    main()
