#!/usr/bin/env python3
"""
Independent hardware, kernel driver, SRAM, DTBO, super-partition, display,
input IDC, SELinux, and PenService live verification on TB350XU.
Ends with explicit VERDICT: PASS or VERDICT: FAIL.
"""

import argparse
import subprocess
import sys

from _common import find_sdk_tool


def adb_su(adb_exe: str, serial: str | None, script: str) -> str:
    cmd = [adb_exe] + (["-s", serial] if serial else []) + ["shell", "su -c sh"]
    r = subprocess.run(cmd, input=(script + "\nexit\n").encode(), capture_output=True)
    out = r.stdout.decode(errors="replace")
    err = r.stderr.decode(errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"su sh failed rc={r.returncode}:\n{out}\n{err}")
    return out


def read_sram(adb_exe: str, serial: str | None, addrs: list[str]) -> dict[str, str]:
    cmds = []
    for a in addrs:
        cmds.append(f'echo "register,r:x{a}" > /proc/android_touch/debug')
        cmds.append(f'echo "ADDR={a}:"')
        cmds.append("cat /proc/android_touch/debug")
    raw = adb_su(adb_exe, serial, "\n".join(cmds))
    res = {}
    cur = None
    lines_buf = []
    for line in raw.splitlines():
        if line.startswith("ADDR="):
            if cur is not None:
                res[cur] = " ".join(lines_buf).strip()
            cur = line[5:].rstrip(":")
            lines_buf = []
        elif cur is not None:
            lines_buf.append(line.strip())
    if cur is not None:
        res[cur] = " ".join(lines_buf).strip()
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify flashed TB350XU Custom ROM live on device")
    ap.add_argument("--serial", default=None)
    ap.add_argument("--adb", default=None)
    ap.add_argument("--require-module-disabled", action="store_true")
    args = ap.parse_args()

    adb_exe = args.adb or find_sdk_tool("adb")
    failures = []

    def chk(cond: bool, msg: str):
        print(f"[{'PASS' if cond else 'FAIL'}] {msg}")
        if not cond:
            failures.append(msg)

    info = adb_su(adb_exe, args.serial, r"""
echo "SELINUX=$(getenforce)"
echo "SLOT=$(getprop ro.boot.slot_suffix)"
echo "SF_IDLE=$(getprop ro.surface_flinger.set_idle_timer_ms)"
echo "SF_TOUCH=$(getprop ro.surface_flinger.set_touch_timer_ms)"
echo "SF_HFR=$(getprop vendor.debug.sf.cpupolicy.hw_hfr_suspend)"
echo "LGSI_FLING=$(getprop ro.config.lgsi.input_fling.boost_velocity)"
echo "LGSI_SCROLL=$(getprop ro.config.lgsi.input_scroll.boost_distance)"
echo "PEN_PKG=$(dumpsys package com.lenovo.penservice | grep -m1 'enabled=')"
echo "MODULE_DISABLED=$([ -e /data/adb/modules/tb350xu_master_touch_fix/disable ] && echo 1 || echo 0)"
echo "LSMOD_HX=$(lsmod | grep -c '^himax_mmi ')"
echo "LSMOD_GT=$(lsmod | grep -cE '^gt9886 |^gt9896s ')"
echo "MODLOAD_GT=$(grep -cE '^gt9886\.ko$|^gt9896s\.ko$' /vendor_dlkm/lib/modules/modules.load)"
echo "SPI_HZ_HEX=$(od -An -tx1 -v /sys/firmware/devicetree/base/soc/spi0@1100a000/himax_touch@0/spi-max-frequency | tr -d ' \n')"
echo "IDC_FILES=$(ls -1 /system/usr/idc/himax-*.idc 2>/dev/null | tr '\n' ' ')"
echo "IDC_MOUNT=$(grep -c '/system/usr/idc' /proc/mounts || true)"
echo "POWERSCN_CHK=$(grep -c 'PERF_RES_CPUFREQ_MIN_CLUSTER_1.*2000000' /vendor/etc/powerscntbl.xml)"
echo "SF_RC_PRIO=$(grep -c 'priority -20' /system/etc/init/surfaceflinger.rc)"
echo "SF_NI=$(ps -p $(pidof surfaceflinger) -o NI | tail -n 1 | tr -d ' ')"
""")
    kv = dict(l.split("=", 1) for l in info.splitlines() if "=" in l)
    kv = {k.strip(): v.strip() for k, v in kv.items()}
    print("=== SYSTEM / KERNEL / SUPER SNAPSHOT ===")
    for k, v in kv.items():
        print(f"  {k}: {v}")

    chk(kv.get("SELINUX") == "Enforcing", f"SELinux Enforcing ({kv.get('SELINUX')})")
    chk(kv.get("SLOT") in ("_a", "_b"), f"Active slot ({kv.get('SLOT')})")
    if args.require_module_disabled:
        chk(kv.get("MODULE_DISABLED") == "1", "Legacy runtime Magisk touch module disabled (pure ROM test)")
    chk("enabled=0" in kv.get("PEN_PKG", ""), f"com.lenovo.penservice ON ({kv.get('PEN_PKG')})")
    chk(int(kv.get("LSMOD_HX", "0")) == 1, "himax_mmi.ko loaded in kernel")
    chk(int(kv.get("LSMOD_GT", "99")) == 0, f"Unused Goodix modules removed from lsmod (count={kv.get('LSMOD_GT')})")
    chk(int(kv.get("MODLOAD_GT", "99")) == 0, "gt9886.ko & gt9896s.ko absent from /vendor_dlkm/lib/modules/modules.load")
    chk(kv.get("SPI_HZ_HEX") == "00b71b00", f"DTBO SPI max frequency == 12 MHz (got 0x{kv.get('SPI_HZ_HEX')})")
    chk("himax-stylus.idc" in kv.get("IDC_FILES", "") and "himax-touchscreen.idc" in kv.get("IDC_FILES", ""), f"Baked IDCs ({kv.get('IDC_FILES')})")
    chk(int(kv.get("IDC_MOUNT", "99")) == 0, "Zero bind-mount overlay on /system/usr/idc")
    chk(kv.get("SF_IDLE") == "0", f"ro.surface_flinger.set_idle_timer_ms == 0 ({kv.get('SF_IDLE')})")
    chk(kv.get("SF_TOUCH") == "4000", f"ro.surface_flinger.set_touch_timer_ms == 4000 ({kv.get('SF_TOUCH')})")
    chk(kv.get("SF_HFR") == "0", f"vendor.debug.sf.cpupolicy.hw_hfr_suspend == 0 ({kv.get('SF_HFR')})")
    chk(kv.get("LGSI_FLING") == "30" and kv.get("LGSI_SCROLL") == "20", f"LGSI thresholds tuned (fling={kv.get('LGSI_FLING')}, scroll={kv.get('LGSI_SCROLL')})")
    chk(int(kv.get("POWERSCN_CHK", "0")) >= 1, "powerscntbl.xml APP_TOUCH Cluster1 2.0 GHz active")
    chk(int(kv.get("SF_RC_PRIO", "0")) >= 1, f"surfaceflinger.rc baked priority -20 (SF_NI={kv.get('SF_NI')})")

    adb_su(adb_exe, args.serial, "input keyevent KEYCODE_WAKEUP; sleep 2")
    gm1 = adb_su(adb_exe, args.serial, "cat /proc/game_mode").strip()
    print("\n=== LIVE SRAM (INITIAL WAKE) ===\n  /proc/game_mode:", repr(gm1))
    chk(gm1.startswith("2"), f"/proc/game_mode reports mode 2 ({gm1!r})")
    sram1 = read_sram(adb_exe, args.serial, ["10007F14", "10007FE0", "10007088", "10007268", "1000726C", "10007270", "10007274", "10007278"])
    chk("0x5A 0xA5 0x5A 0xA5" in sram1["10007F14"], f"HSEN 0x10007F14 active ({sram1['10007F14']})")
    chk("0x00 0x00 0x5A 0xA5" in sram1["10007FE0"], f"Game Mode 2 0x10007FE0 active ({sram1['10007FE0']})")
    chk("0x08" in sram1["10007268"] and "0x08" in sram1["10007274"], "Firmware Part[2] 8px edges loaded in SRAM")

    print("\n=== SUSPEND -> RESUME REGRESSION CHECK ===")
    adb_su(adb_exe, args.serial, "input keyevent KEYCODE_SLEEP; sleep 3; input keyevent KEYCODE_WAKEUP; sleep 2")
    gm2 = adb_su(adb_exe, args.serial, "cat /proc/game_mode").strip()
    chk(gm2.startswith("2"), f"post-resume /proc/game_mode reports mode 2 ({gm2!r})")
    sram2 = read_sram(adb_exe, args.serial, ["10007F14", "10007FE0", "10007088"])
    chk("0x5A 0xA5 0x5A 0xA5" in sram2["10007F14"], "HSEN latched cleanly across suspend->resume")
    chk("0x00 0x00 0x5A 0xA5" in sram2["10007FE0"], "Game Mode 2 latched cleanly across suspend->resume")

    diag = adb_su(adb_exe, args.serial, r"""
echo "=== INPUT IDCs ==="
dumpsys input | grep -E "himax|ConfigurationFile" | head -n 20
echo "=== DMESG HXTP ==="
dmesg | grep -E "\[HXTP\].*ERROR|Config info CRC|game_mode_show|Unable to handle kernel|Kernel panic" | tail -n 30
input keyevent KEYCODE_SLEEP
""")
    hxtp_errs = [l for l in diag.split("=== DMESG HXTP ===")[1].splitlines() if l.strip()]
    chk(len(hxtp_errs) == 0, f"Zero [HXTP] / kernel crash errors in dmesg (found {len(hxtp_errs)})")
    chk("himax-touchscreen.idc" in diag and "himax-stylus.idc" in diag, "dumpsys input bound baked himax-*.idc files")

    if failures:
        print(f"\nVERDICT: FAIL ({len(failures)} check(s) failed)")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print("\nVERDICT: PASS")


if __name__ == "__main__":
    main()
