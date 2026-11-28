#!/usr/bin/env python3
"""
Step 2 of TB350XU Custom ROM build:
1. Trim extracted super slices (vendor_dlkm_a, vendor_a, system_a) to exact ext4 sizes
2. Extract stock files via on-device read-only loop mounts (preserving LF endings)
3. Patch Himax ZF firmware Part[2] edges (30px -> 8px + CRC-32C), vendor_dlkm modules.load,
   powerscntbl.xml, vendor/build.prop, system/build.prop, surfaceflinger.rc, and IDCs
4. Apply patches inside read-write loop mounts on device, verify with e2fsck -fn
5. Repack LP v10.2 super_custom.img via lp_repacker.py
"""

import argparse
import pathlib
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

import lp_repacker
from _common import DEFAULT_IDC_DIR, DEFAULT_OUT_DIR, DEFAULT_WORK_DIR, find_sdk_tool, hx_crc32c

EXT4_SIZES = {
    "vendor_dlkm_a": 33640448,
    "vendor_a": 927379456,
    "system_a": 3636109312,
}


def adb_run(adb_exe: str, serial: str | None, args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    cmd = [adb_exe] + (["-s", serial] if serial else []) + args
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"adb {args} failed rc={r.returncode}:\nSTDOUT:{r.stdout}\nSTDERR:{r.stderr}")
    return r


def adb_su_sh(adb_exe: str, serial: str | None, script: str, check: bool = True) -> str:
    cmd = [adb_exe] + (["-s", serial] if serial else []) + ["shell", "su -c sh"]
    r = subprocess.run(cmd, input=(script + "\nexit\n").encode(), capture_output=True)
    out = r.stdout.decode(errors="replace")
    err = r.stderr.decode(errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"su sh failed rc={r.returncode}:\nSTDOUT:\n{out}\nSTDERR:\n{err}")
    return out + (("\n[stderr]\n" + err) if err.strip() else "")


def prepare_ext4_copies(slice_dir: pathlib.Path, ext4_dir: pathlib.Path) -> None:
    ext4_dir.mkdir(parents=True, exist_ok=True)
    for part, sz in EXT4_SIZES.items():
        src = slice_dir / f"{part}.img"
        dst = ext4_dir / f"{part}_ext4.img"
        assert src.exists(), f"Missing {src}"
        if dst.exists() and dst.stat().st_size == sz:
            continue
        print(f"[*] Writing {dst.name} ({sz:,} B pure ext4)...")
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            rem = sz
            while rem > 0:
                buf = fin.read(min(rem, 8 * 1024 * 1024))
                assert buf
                fout.write(buf)
                rem -= len(buf)


def extract_stock_inner_files(adb_exe: str, serial: str | None, ext4_dir: pathlib.Path, stock_inner: pathlib.Path) -> None:
    stock_inner.mkdir(parents=True, exist_ok=True)
    print("[*] Pushing ext4 slices to /data/local/tmp/rom_edit/ and extracting stock files...")
    adb_su_sh(adb_exe, serial, "mkdir -p /data/local/tmp/rom_edit/mnt /data/local/tmp/rom_edit/stock /data/local/tmp/rom_edit/in && chmod -R 0777 /data/local/tmp/rom_edit && chown -R shell:shell /data/local/tmp/rom_edit")
    for part in EXT4_SIZES:
        adb_run(adb_exe, serial, ["push", str(ext4_dir / f"{part}_ext4.img"), f"/data/local/tmp/rom_edit/{part}.img"])

    pull_script = r"""
set -e
MNT=/data/local/tmp/rom_edit/mnt
OUT=/data/local/tmp/rom_edit/stock
rm -rf "$OUT"/*
mkdir -p "$MNT" "$OUT"

umount "$MNT" 2>/dev/null || true
mount -o ro,loop /data/local/tmp/rom_edit/vendor_dlkm_a.img "$MNT"
cp -a "$MNT/lib/modules/modules.load" "$OUT/vendor_dlkm_modules.load"
umount "$MNT"

mount -o ro,loop /data/local/tmp/rom_edit/vendor_a.img "$MNT"
cp -a "$MNT/firmware/Himax_firmware_boe.bin" "$OUT/"
cp -a "$MNT/firmware/Himax_firmware_self_boe.bin" "$OUT/"
cp -a "$MNT/firmware/Himax_firmware_boe_2.bin" "$OUT/"
cp -a "$MNT/etc/powerscntbl.xml" "$OUT/powerscntbl.xml"
cp -a "$MNT/build.prop" "$OUT/vendor_build.prop"
umount "$MNT"

mount -o ro,loop /data/local/tmp/rom_edit/system_a.img "$MNT"
if [ -f "$MNT/system/build.prop" ]; then SYS="$MNT/system"; else SYS="$MNT"; fi
cp -a "$SYS/build.prop" "$OUT/system_build.prop"
cp -a "$SYS/etc/init/surfaceflinger.rc" "$OUT/surfaceflinger.rc"
umount "$MNT"
chmod -R 0644 "$OUT"/*
"""
    print(adb_su_sh(adb_exe, serial, pull_script))
    adb_su_sh(adb_exe, serial, "chown -R shell:shell /data/local/tmp/rom_edit/stock && chmod -R 0644 /data/local/tmp/rom_edit/stock/*")
    for fn in (
        "vendor_dlkm_modules.load",
        "Himax_firmware_boe.bin",
        "Himax_firmware_self_boe.bin",
        "Himax_firmware_boe_2.bin",
        "powerscntbl.xml",
        "vendor_build.prop",
        "system_build.prop",
        "surfaceflinger.rc",
    ):
        adb_run(adb_exe, serial, ["pull", f"/data/local/tmp/rom_edit/stock/{fn}", str(stock_inner / fn)])
    print("[+] Pulled clean stock inner files into", stock_inner)


def patch_himax_firmware(src: pathlib.Path, dst: pathlib.Path) -> None:
    raw = bytearray(src.read_bytes())
    assert len(raw) == 261120
    parts = []
    for i in range(11):
        sram, sz, fw = struct.unpack_from("<III", raw, 0x28400 + i * 16)
        assert hx_crc32c(raw[fw : fw + sz]) == 0, f"Stock CRC fail on {src.name} Part[{i}]"
        parts.append((i, sram, sz, fw))
    _idx, sram, sz, fw = parts[2]
    assert sram == 0x10007084 and sz == 0x210
    p2 = bytearray(raw[fw : fw + sz])
    for eo in (0x1E6, 0x1EB, 0x1F0, 0x1F5):
        assert p2[eo] == 0x1E, f"Unexpected byte 0x{p2[eo]:02x} at Part[2]+0x{eo:x}"
        p2[eo] = 0x08
    new_crc = hx_crc32c(bytes(p2[:-4]))
    struct.pack_into("<I", p2, len(p2) - 4, new_crc)
    assert hx_crc32c(bytes(p2)) == 0
    raw[fw : fw + sz] = p2
    for i, _, s, foff in parts:
        assert hx_crc32c(raw[foff : foff + s]) == 0, f"Post-patch CRC fail on {src.name} Part[{i}]"
    dst.write_bytes(bytes(raw))
    print(f"[+] Patched {dst.name}: Part[2] 4x 30px->8px edges, new Part[2] CRC=0x{new_crc:08x}, all 11 parts CRC==0 verified")


def patch_inner_payloads(stock_inner: pathlib.Path, patched_inner: pathlib.Path, idc_dir: pathlib.Path) -> None:
    patched_inner.mkdir(parents=True, exist_ok=True)
    for fn in ("Himax_firmware_boe.bin", "Himax_firmware_self_boe.bin", "Himax_firmware_boe_2.bin"):
        patch_himax_firmware(stock_inner / fn, patched_inner / fn)

    mload = (stock_inner / "vendor_dlkm_modules.load").read_text(encoding="utf-8", errors="strict")
    assert "\r\n" not in mload
    lines = mload.splitlines(keepends=True)
    kept = [l for l in lines if l.strip() not in ("gt9886.ko", "gt9896s.ko")]
    assert len(lines) - len(kept) == 2
    (patched_inner / "vendor_dlkm_modules.load").write_bytes("".join(kept).encode("utf-8"))
    print(f"[+] Patched vendor_dlkm modules.load ({len(lines)} -> {len(kept)} entries)")

    pxml = (stock_inner / "powerscntbl.xml").read_text(encoding="utf-8", errors="strict")
    assert "\r\n" not in pxml
    old_touch_block = (
        '    <scenario powerhint="MTKPOWER_HINT_APP_TOUCH">\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_0" param1="3000000"></data>\n'
        '        <data cmd="PERF_RES_CPUFREQ_CCI_FREQ" param1="1"></data>\n'
        '        <data cmd="PERF_RES_DRAM_OPP_MIN" param1="0"></data>\n'
        '        <data cmd="PERF_RES_SCHED_UCLAMP_MIN_TA" param1="120"></data>\n'
        '        <data cmd="PERF_RES_NET_MD_WEAK_SIG_OPT" param1="1"></data>\n'
        '        <data cmd="PERF_RES_POWERHAL_TOUCH_BOOST_NOTIFY_TOUCH_EVENT" param1="1"></data>\n'
        '    </scenario>'
    )
    new_touch_block = (
        '    <scenario powerhint="MTKPOWER_HINT_APP_TOUCH">\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_0" param1="4000000"></data>\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_1" param1="2000000"></data>\n'
        '        <data cmd="PERF_RES_CPUFREQ_CCI_FREQ" param1="1"></data>\n'
        '        <data cmd="PERF_RES_DRAM_OPP_MIN" param1="0"></data>\n'
        '        <data cmd="PERF_RES_GPU_FREQ_MIN" param1="2"></data>\n'
        '        <data cmd="PERF_RES_SCHED_UCLAMP_MIN_TA" param1="100"></data>\n'
        '        <data cmd="PERF_RES_SCHED_PREFER_IDLE_TA" param1="1"></data>\n'
        '        <data cmd="PERF_RES_NET_MD_WEAK_SIG_OPT" param1="1"></data>\n'
        '        <data cmd="PERF_RES_POWERHAL_TOUCH_BOOST_NOTIFY_TOUCH_EVENT" param1="1"></data>\n'
        '    </scenario>'
    )
    assert old_touch_block in pxml
    pxml = pxml.replace(old_touch_block, new_touch_block, 1)

    old_inter_block = (
        '    <scenario powerhint="INTERACTION">\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_0" param1="3000000"></data>\n'
        '        <data cmd="PERF_RES_DRAM_OPP_MIN" param1="0"></data>\n'
        '    </scenario>'
    )
    new_inter_block = (
        '    <scenario powerhint="INTERACTION">\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_0" param1="3600000"></data>\n'
        '        <data cmd="PERF_RES_CPUFREQ_MIN_CLUSTER_1" param1="1800000"></data>\n'
        '        <data cmd="PERF_RES_DRAM_OPP_MIN" param1="0"></data>\n'
        '        <data cmd="PERF_RES_SCHED_UCLAMP_MIN_TA" param1="80"></data>\n'
        '    </scenario>'
    )
    assert old_inter_block in pxml
    pxml = pxml.replace(old_inter_block, new_inter_block, 1)
    ET.fromstring(pxml)
    (patched_inner / "powerscntbl.xml").write_bytes(pxml.encode("utf-8"))
    print("[+] Patched powerscntbl.xml")

    vp = (stock_inner / "vendor_build.prop").read_text(encoding="utf-8", errors="strict")
    assert "\r\n" not in vp
    for old_s, new_s in [
        ("vendor.debug.sf.cpupolicy.hw_hfr_suspend=1\n", "vendor.debug.sf.cpupolicy.hw_hfr_suspend=0\n"),
        ("ro.surface_flinger.set_idle_timer_ms=1000\n", "ro.surface_flinger.set_idle_timer_ms=0\n"),
        ("ro.surface_flinger.set_touch_timer_ms=2000\n", "ro.surface_flinger.set_touch_timer_ms=4000\n"),
    ]:
        assert vp.count(old_s) == 1
        vp = vp.replace(old_s, new_s, 1)
    (patched_inner / "vendor_build.prop").write_bytes(vp.encode("utf-8"))

    sp = (stock_inner / "system_build.prop").read_text(encoding="utf-8", errors="strict")
    assert "\r\n" not in sp
    for old_s, new_s in [
        ("ro.surface_flinger.set_idle_timer_ms=2000\n", "ro.surface_flinger.set_idle_timer_ms=0\n"),
        ("ro.surface_flinger.set_touch_timer_ms=2000\n", "ro.surface_flinger.set_touch_timer_ms=4000\n"),
        ("ro.config.lgsi.input_fling.boost_velocity=100\n", "ro.config.lgsi.input_fling.boost_velocity=30\n"),
        ("ro.config.lgsi.input_scroll.boost_distance=100\n", "ro.config.lgsi.input_scroll.boost_distance=20\n"),
    ]:
        assert sp.count(old_s) == 1
        sp = sp.replace(old_s, new_s, 1)
    (patched_inner / "system_build.prop").write_bytes(sp.encode("utf-8"))

    sfrc = (stock_inner / "surfaceflinger.rc").read_text(encoding="utf-8", errors="strict")
    assert "\r\n" not in sfrc
    old_sf = "    capabilities SYS_NICE\n"
    new_sf = "    capabilities SYS_NICE\n    priority -20\n"
    assert sfrc.count(old_sf) == 1
    (patched_inner / "surfaceflinger.rc").write_bytes(sfrc.replace(old_sf, new_sf, 1).encode("utf-8"))

    for fn in ("himax-touchscreen.idc", "himax-stylus.idc"):
        txt = (idc_dir / fn).read_text(encoding="utf-8").replace("\r\n", "\n")
        (patched_inner / fn).write_bytes(txt.encode("utf-8"))
    print("[+] All patched inner payloads staged in", patched_inner)


def apply_patches_on_device_and_pull(
    adb_exe: str,
    serial: str | None,
    ext4_dir: pathlib.Path,
    patched_inner: pathlib.Path,
    edited_dir: pathlib.Path,
    parts_to_edit: tuple[str, ...] = ("vendor_dlkm_a", "vendor_a", "system_a"),
) -> None:
    edited_dir.mkdir(parents=True, exist_ok=True)
    headroom = {"vendor_dlkm_a": 8 * 1024 * 1024, "vendor_a": 32 * 1024 * 1024, "system_a": 64 * 1024 * 1024}
    targets = {p: (((sz + headroom[p] + 1048575) // 1048576) * 1048576, ((sz + headroom[p] + 1048575) // 1048576) * 1048576 // 4096) for p, sz in EXT4_SIZES.items()}

    adb_su_sh(adb_exe, serial, "umount /data/local/tmp/rom_edit/mnt 2>/dev/null || true")
    for part in parts_to_edit:
        adb_run(adb_exe, serial, ["push", str(ext4_dir / f"{part}_ext4.img"), f"/data/local/tmp/rom_edit/{part}.img"])
    for p in patched_inner.iterdir():
        adb_run(adb_exe, serial, ["push", str(p), f"/data/local/tmp/rom_edit/in/{p.name}"])

    vdl_sz, vdl_blks = targets["vendor_dlkm_a"]
    ven_sz, ven_blks = targets["vendor_a"]
    sys_sz, sys_blks = targets["system_a"]

    header_script = r"""
set -e
MNT=/data/local/tmp/rom_edit/mnt
IN=/data/local/tmp/rom_edit/in
run_fsck() {
  local flags="$1" img="$2" max_rc="$3" rc=0
  /system/bin/e2fsck "$flags" "$img" || rc=$?
  [ "$rc" -le "$max_rc" ] || return "$rc"
}
prepare_rw() {
  local img="$1" new_sz="$2" blks="$3"
  run_fsck -fn "$img" 0
  truncate -s "$new_sz" "$img"
  /system/bin/resize2fs "$img" "$blks"
  truncate -s "$new_sz" "$img"
  run_fsck -fy "$img" 1
}
finalize_img() {
  local img="$1"
  sync
  umount "$MNT"
  run_fsck -fy "$img" 1
  run_fsck -fn "$img" 0
}
umount "$MNT" 2>/dev/null || true
"""
    blocks = []
    if "vendor_dlkm_a" in parts_to_edit:
        blocks.append(f"""
prepare_rw /data/local/tmp/rom_edit/vendor_dlkm_a.img {vdl_sz} {vdl_blks}
mount -o rw,loop /data/local/tmp/rom_edit/vendor_dlkm_a.img "$MNT"
cat "$IN/vendor_dlkm_modules.load" > "$MNT/lib/modules/modules.load"
chmod 0644 "$MNT/lib/modules/modules.load"
finalize_img /data/local/tmp/rom_edit/vendor_dlkm_a.img
""")
    if "vendor_a" in parts_to_edit:
        blocks.append(f"""
prepare_rw /data/local/tmp/rom_edit/vendor_a.img {ven_sz} {ven_blks}
mount -o rw,loop /data/local/tmp/rom_edit/vendor_a.img "$MNT"
for fw in Himax_firmware_boe.bin Himax_firmware_self_boe.bin Himax_firmware_boe_2.bin; do
  cat "$IN/$fw" > "$MNT/firmware/$fw"
  chmod 0644 "$MNT/firmware/$fw"
done
cat "$IN/powerscntbl.xml" > "$MNT/etc/powerscntbl.xml"
chmod 0644 "$MNT/etc/powerscntbl.xml"
cat "$IN/vendor_build.prop" > "$MNT/build.prop"
chmod 0600 "$MNT/build.prop"
finalize_img /data/local/tmp/rom_edit/vendor_a.img
""")
    if "system_a" in parts_to_edit:
        blocks.append(f"""
prepare_rw /data/local/tmp/rom_edit/system_a.img {sys_sz} {sys_blks}
mount -o rw,loop /data/local/tmp/rom_edit/system_a.img "$MNT"
if [ -f "$MNT/system/build.prop" ]; then SYS="$MNT/system"; else SYS="$MNT"; fi
cat "$IN/system_build.prop" > "$SYS/build.prop"
chmod 0600 "$SYS/build.prop"
cat "$IN/surfaceflinger.rc" > "$SYS/etc/init/surfaceflinger.rc"
chmod 0644 "$SYS/etc/init/surfaceflinger.rc"
for idc in himax-touchscreen.idc himax-stylus.idc; do
  cp "$IN/$idc" "$SYS/usr/idc/$idc"
  chown root:root "$SYS/usr/idc/$idc"
  chmod 0644 "$SYS/usr/idc/$idc"
  chcon u:object_r:system_file:s0 "$SYS/usr/idc/$idc"
done
finalize_img /data/local/tmp/rom_edit/system_a.img
""")
    print(adb_su_sh(adb_exe, serial, header_script + "\n".join(blocks)))
    adb_su_sh(adb_exe, serial, "chown shell:shell /data/local/tmp/rom_edit/*.img && chmod 0644 /data/local/tmp/rom_edit/*.img")
    for part in EXT4_SIZES:
        adb_run(adb_exe, serial, ["pull", f"/data/local/tmp/rom_edit/{part}.img", str(edited_dir / f"{part}.img")])
    adb_su_sh(adb_exe, serial, "rm -rf /data/local/tmp/rom_edit")
    print("[+] Pulled all 3 e2fsck-verified edited ext4 images!")


def main() -> None:
    ap = argparse.ArgumentParser(description="Patch ext4 slices on rooted ADB device and repack super_custom.img")
    ap.add_argument("mode", nargs="?", default="all", choices=("all", "prep", "apply", "pack", "apply_sys", "apply_sys_pack"))
    ap.add_argument("--work-dir", type=pathlib.Path, default=DEFAULT_WORK_DIR)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--idc-dir", type=pathlib.Path, default=DEFAULT_IDC_DIR)
    ap.add_argument("--serial", default=None)
    ap.add_argument("--adb", default=None)
    args = ap.parse_args()

    slice_dir = args.work_dir / "slices"
    ext4_dir = args.work_dir / "ext4_stock"
    stock_inner = args.work_dir / "stock_inner"
    patched_inner = args.work_dir / "patched_inner"
    edited_dir = args.work_dir / "edited"

    adb_exe = args.adb or find_sdk_tool("adb")
    if args.mode in ("all", "prep"):
        prepare_ext4_copies(slice_dir, ext4_dir)
        extract_stock_inner_files(adb_exe, args.serial, ext4_dir, stock_inner)
        patch_inner_payloads(stock_inner, patched_inner, args.idc_dir)
    if args.mode in ("all", "apply"):
        apply_patches_on_device_and_pull(adb_exe, args.serial, ext4_dir, patched_inner, edited_dir)
    elif args.mode in ("apply_sys", "apply_sys_pack"):
        apply_patches_on_device_and_pull(adb_exe, args.serial, ext4_dir, patched_inner, edited_dir, ("system_a",))
    if args.mode in ("all", "pack", "apply_sys_pack"):
        lp_repacker.build_super(
            {
                "vendor_dlkm_a": edited_dir / "vendor_dlkm_a.img",
                "vendor_a": edited_dir / "vendor_a.img",
                "system_a": edited_dir / "system_a.img",
            },
            work_dir=args.work_dir,
            out_dir=args.out_dir,
            make_sparse=True,
        )


if __name__ == "__main__":
    main()
