# SPDX-License-Identifier: GPL-3.0-or-later
"""A physical disk's name, as its maker reports it, and its size.

Linux calls disks after how they're connected (nvme0n1, sda), which says
little to most people, so the Storage page shows the drive's own name
first. Everything here is readable without administrator rights.
"""
from __future__ import annotations

import os

SYS_BLOCK = "/sys/block"
# Vendors that only name the connection, not the maker.
NOT_A_MAKER = {"ATA", "SCSI"}


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return " ".join(f.read().split())
    except OSError:
        return ""


def model(name: str, root: str = SYS_BLOCK) -> str | None:
    """The drive's name, like "Samsung SSD 870 EVO 500GB", "SanDisk Ultra"
    or "KBG5AZNT512G LA KIOXIA", or None when the drive doesn't give one."""
    device = os.path.join(root, name, "device")
    text = _read(os.path.join(device, "model")) or _read(os.path.join(device, "name"))  # name: SD cards
    if not text:
        return None
    vendor = _read(os.path.join(device, "vendor"))
    if vendor and vendor.upper() not in NOT_A_MAKER and vendor.casefold() not in text.casefold():
        text = f"{vendor} {text}"
    return text


def size(name: str, root: str = SYS_BLOCK) -> int:
    """The disk's size in bytes (0 if unknown). Linux counts it in 512-byte
    units whatever the disk's own block size."""
    try:
        return int(_read(os.path.join(root, name, "size")) or 0) * 512
    except ValueError:
        return 0
