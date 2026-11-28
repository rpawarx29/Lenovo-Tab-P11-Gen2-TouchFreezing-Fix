#!/usr/bin/env python3
"""
Rebuild Android LP v10.2 super.img cleanly from modified partition slice files,
updating extents, group boundaries, and all 6 SHA-256 verified metadata slots
(3 primary + 3 backup), plus Android sparse v1.0 output for fastboot flashing.
"""

import argparse
import hashlib
import pathlib
import struct

from _common import DEFAULT_OUT_DIR, DEFAULT_WORK_DIR


def align_up(v: int, a: int) -> int:
    return (v + a - 1) // a * a


def parse_lp_header(buf: bytes) -> dict:
    m_magic, maj, min_, hdr_sz, _hcsum, tsz, _tcsum = struct.unpack_from("<IHHI32sI32s", buf, 0)
    assert m_magic == 0x414C5030 and maj == 10 and min_ == 2
    descs = [struct.unpack_from("<III", buf, 80 + i * 12) for i in range(6)]
    tables = bytearray(buf[hdr_sz : hdr_sz + tsz])
    return dict(hdr=bytearray(buf[:hdr_sz]), tables=tables, descs=descs, maj=maj, min=min_, hdr_sz=hdr_sz, tsz=tsz)


def build_sparse_file(raw_path: pathlib.Path, sparse_path: pathlib.Path, blk_sz: int = 4096) -> None:
    """Convert raw super image into Android sparse v1.0 using FILL(0) for zeroed blocks."""
    total_size = raw_path.stat().st_size
    assert total_size % blk_sz == 0
    tot_blks = total_size // blk_sz
    chunk_raw = 0xCAC1
    chunk_fill = 0xCAC2
    zero_blk = b"\x00" * blk_sz
    read_blks = 2048
    max_raw_blks = 8192

    chunks = 0
    with open(raw_path, "rb") as fin, open(sparse_path, "wb") as fout:
        fout.write(struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, blk_sz, tot_blks, 0, 0))
        cur_type = None
        cur_blks = 0
        raw_buf = bytearray()

        def flush_chunk():
            nonlocal chunks, cur_type, cur_blks, raw_buf
            if cur_blks == 0:
                return
            if cur_type == chunk_fill:
                fout.write(struct.pack("<HHII", chunk_fill, 0, cur_blks, 16))
                fout.write(b"\x00\x00\x00\x00")
            else:
                fout.write(struct.pack("<HHII", chunk_raw, 0, cur_blks, 12 + len(raw_buf)))
                fout.write(raw_buf)
            chunks += 1
            cur_type = None
            cur_blks = 0
            raw_buf.clear()

        while True:
            buf = fin.read(read_blks * blk_sz)
            if not buf:
                break
            mv = memoryview(buf)
            for i in range(len(buf) // blk_sz):
                blk = mv[i * blk_sz : (i + 1) * blk_sz]
                if blk == zero_blk:
                    if cur_type == chunk_raw:
                        flush_chunk()
                    if cur_type is None:
                        cur_type = chunk_fill
                    cur_blks += 1
                else:
                    if cur_type == chunk_fill:
                        flush_chunk()
                    if cur_type == chunk_raw and cur_blks >= max_raw_blks:
                        flush_chunk()
                    if cur_type is None:
                        cur_type = chunk_raw
                    raw_buf.extend(blk)
                    cur_blks += 1
        flush_chunk()
        fout.seek(20)
        fout.write(struct.pack("<I", chunks))
    print(f"[+] Built sparse {sparse_path.name}: {sparse_path.stat().st_size:,} B ({chunks} chunks)")


def build_super(
    part_overrides: dict[str, pathlib.Path],
    work_dir: pathlib.Path = DEFAULT_WORK_DIR,
    out_dir: pathlib.Path = DEFAULT_OUT_DIR,
    make_sparse: bool = True,
) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    slice_dir = work_dir / "slices"
    stock_raw = work_dir / "super_stock_raw.img"

    with open(stock_raw, "rb") as f:
        stock_prefix = f.read(0x100000)

    g_magic, _gsz, _gcsum, max_msz, _slots, lbsz = struct.unpack_from("<II32sIII", stock_prefix, 0x1000)
    assert g_magic == 0x616C4467 and lbsz == 4096

    meta = parse_lp_header(stock_prefix[0x3000 : 0x3000 + 65536])
    hdr = meta["hdr"]
    tbl = meta["tables"]
    po, pn, pe = meta["descs"][0]
    eo, _en, ee = meta["descs"][1]
    go, gn, ge = meta["descs"][2]
    bo, _bn, _be = meta["descs"][3]

    first_sector, align, _align_off, super_size, _, _ = struct.unpack_from("<QIIQ36sI", tbl, bo)
    assert first_sector == 2048 and align == 1048576
    align_secs = align // 512

    grp_max = {}
    grp_used = {}
    for gi in range(gn):
        _nm, _flags, msz = struct.unpack_from("<36sIQ", tbl, go + gi * ge)
        grp_max[gi] = msz
        grp_used[gi] = 0

    order = []
    for pi in range(pn):
        nm, _attr, fe, ne, gi = struct.unpack_from("<36sIIII", tbl, po + pi * pe)
        pnm = nm.split(b"\x00")[0].decode()
        if ne == 1:
            order.append((fe, pi, pnm, gi))
        else:
            assert ne == 0
    order.sort()

    cur_sec = first_sector
    layout = []
    for ext_idx, _pi, pnm, gi in order:
        src_path = part_overrides.get(pnm, slice_dir / f"{pnm}.img")
        sz = src_path.stat().st_size
        assert sz % 4096 == 0, f"{pnm} size {sz} not 4K aligned!"
        n_sec = sz // 512
        cur_sec = align_up(cur_sec, align_secs)
        struct.pack_into("<QIQI", tbl, eo + ext_idx * ee, n_sec, 0, cur_sec, 0)
        grp_used[gi] += sz
        if grp_max[gi] > 0:
            assert grp_used[gi] <= grp_max[gi], f"Group {gi} overflow: {grp_used[gi]} > {grp_max[gi]}"
        layout.append((ext_idx, pnm, src_path, cur_sec * 512, sz))
        cur_sec += n_sec

    assert cur_sec * 512 <= super_size, f"Super overflow: {cur_sec * 512} > {super_size}"
    print(f"[+] New super layout uses {cur_sec * 512:,} / {super_size:,} B ({100.0 * (cur_sec * 512) / super_size:.2f}%):")
    for _, pnm, src_path, off, sz in layout:
        print(f"    {pnm:15s}: off=0x{off:09x} ({off // 512:9d}s) size={sz:11,d} B <- {src_path.name}")

    struct.pack_into("<32s", hdr, 48, hashlib.sha256(tbl).digest())
    hdr[12:44] = b"\x00" * 32
    hdr[12:44] = hashlib.sha256(hdr).digest()
    new_meta_blob = bytes(hdr) + bytes(tbl)
    assert len(new_meta_blob) <= max_msz

    prefix = bytearray(stock_prefix)
    meta_offsets = (0x3000, 0x13000, 0x23000, 0x33000, 0x43000, 0x53000)
    for moff in meta_offsets:
        assert struct.unpack_from("<I", stock_prefix, moff)[0] == 0x414C5030, f"Expected LP slot @{hex(moff)}"
        prefix[moff : moff + len(new_meta_blob)] = new_meta_blob

    out_raw = out_dir / "super_custom_raw.img"
    print(f"[*] Writing {out_raw.name} ({super_size:,} B)...")
    with open(out_raw, "wb") as fout:
        fout.write(prefix)
        for _, _pnm, src_path, off, _sz in layout:
            fout.seek(off)
            with open(src_path, "rb") as fin:
                while buf := fin.read(8 * 1024 * 1024):
                    fout.write(buf)
        fout.truncate(super_size)

    with open(out_raw, "rb") as f:
        for moff in meta_offsets:
            f.seek(moff)
            chk = f.read(len(new_meta_blob))
            m_hdr = bytearray(chk[: meta["hdr_sz"]])
            stored_hc = bytes(m_hdr[12:44])
            stored_tc = bytes(m_hdr[48:80])
            m_hdr[12:44] = b"\x00" * 32
            assert hashlib.sha256(m_hdr).digest() == stored_hc, f"Header SHA fail @{hex(moff)}"
            assert hashlib.sha256(chk[meta["hdr_sz"] :]).digest() == stored_tc, f"Table SHA fail @{hex(moff)}"
    print("[+] LP v10.2 metadata SHA-256 verified across all 6 primary+backup slots!")

    if make_sparse:
        out_sparse = out_dir / "super_custom.img"
        build_sparse_file(out_raw, out_sparse)
        return out_sparse
    return out_raw


def main() -> None:
    ap = argparse.ArgumentParser(description="Repack LP v10.2 super_custom.img from edited slices")
    ap.add_argument("--work-dir", type=pathlib.Path, default=DEFAULT_WORK_DIR)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--raw-only", action="store_true")
    args = ap.parse_args()
    edited_dir = args.work_dir / "edited"
    build_super(
        {
            "vendor_dlkm_a": edited_dir / "vendor_dlkm_a.img",
            "vendor_a": edited_dir / "vendor_a.img",
            "system_a": edited_dir / "system_a.img",
        },
        work_dir=args.work_dir,
        out_dir=args.out_dir,
        make_sparse=not args.raw_only,
    )


if __name__ == "__main__":
    main()
