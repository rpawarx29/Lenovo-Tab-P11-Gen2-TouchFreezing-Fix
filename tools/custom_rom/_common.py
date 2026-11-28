#!/usr/bin/env python3
"""Shared path, checksum, SDK tool lookup, and Himax CRC-32C helpers."""

import hashlib
import os
import pathlib
import shutil
import struct

CUSTOM_ROM_DIR = pathlib.Path(__file__).resolve().parent
TOOLS_DIR = CUSTOM_ROM_DIR.parent
REPO_ROOT = TOOLS_DIR.parent
WS_ROOT = REPO_ROOT.parent

AVBTOOL = CUSTOM_ROM_DIR / "avbtool.py"
DEFAULT_STOCK_IMG_DIR = WS_ROOT / "TB350XU_USER_S231018_2601050930_MP_ROW" / "image"
DEFAULT_OUT_DIR = WS_ROOT / "custom_rom_build" / "out"
DEFAULT_WORK_DIR = WS_ROOT / "custom_rom_build" / "work"
DEFAULT_IDC_DIR = REPO_ROOT / "magisk_module" / "system" / "usr" / "idc"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def find_sdk_tool(name: str) -> str:
    """Locate adb / fastboot from PATH or standard Windows Android SDK / workspace locations."""
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    candidates = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(pathlib.Path(local_app) / "Android" / "Sdk" / "platform-tools" / exe)
    android_home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if android_home:
        candidates.append(pathlib.Path(android_home) / "platform-tools" / exe)
    candidates.append(WS_ROOT / "platform-tools-latest-windows" / "platform-tools" / exe)
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Could not locate {name!r} on PATH or standard Android SDK platform-tools locations.")


def hx_crc32c(data: bytes) -> int:
    """Compute Himax Zero-Flash CRC-32C (polynomial 0x82F63B78) over 32-bit LE words."""
    crc = 0xFFFFFFFF
    for off in range(0, (len(data) // 4) * 4, 4):
        crc ^= struct.unpack_from("<I", data, off)[0]
        for _ in range(32):
            crc = ((crc >> 1) ^ 0x82F63B78) if (crc & 1) else (crc >> 1)
    return crc
