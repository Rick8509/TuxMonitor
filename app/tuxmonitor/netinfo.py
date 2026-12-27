# SPDX-License-Identifier: GPL-3.0-or-later
"""What kind of connection a network interface is (Wi-Fi, Ethernet, mobile
broadband), and which Wi-Fi network it's on.

Linux names interfaces after their type and where they sit inside the
computer (wlp3s0, enp2s0), which says little to most people, so the Network
page shows these plain names instead.
"""
from __future__ import annotations

import os

from gi.repository import Gio, GLib

SYS_NET = "/sys/class/net"
LABELS = {"wifi": "Wi-Fi", "ethernet": "Ethernet", "mobile": "Mobile broadband"}
ICONS = {"wifi": "network-wireless-symbolic", "ethernet": "network-wired-symbolic",
         "mobile": "network-cellular-connected-symbolic"}

NM = "org.freedesktop.NetworkManager"
TIMEOUT_MS = 500


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def kind(name: str, root: str = SYS_NET) -> str | None:
    """"wifi", "ethernet", "mobile", or None for anything else (the loopback,
    bridges, VPNs, containers...). Goes by what the kernel says the device
    is, not by its name, so a USB Ethernet adapter (enx…) counts too."""
    base = os.path.join(root, name)
    if not os.path.isdir(base):
        return None
    devtype = ""
    for line in _read(os.path.join(base, "uevent")).splitlines():
        if line.startswith("DEVTYPE="):
            devtype = line.split("=", 1)[1]
    if devtype == "wlan" or os.path.exists(os.path.join(base, "wireless")) \
            or os.path.exists(os.path.join(base, "phy80211")):
        return "wifi"
    if devtype == "wwan":
        return "mobile"
    if devtype:
        return None  # bridge, vlan, bond, ...: made in software
    # A real network card has a device behind it; type 1 is Ethernet.
    if os.path.exists(os.path.join(base, "device")) and _read(os.path.join(base, "type")) == "1":
        return "ethernet"
    return None


def label(name: str, iface_kind: str | None) -> str:
    """The title to show: "Wi-Fi", "Ethernet"... or the system name."""
    return LABELS.get(iface_kind, name)


def ssid_text(raw) -> str | None:
    """A Wi-Fi network's name as NetworkManager gives it (a list of bytes)."""
    text = bytes(raw or b"").decode("utf-8", "replace").strip("\0").strip()
    return text or None


def _prop(bus: Gio.DBusConnection, path: str, interface: str, prop: str):
    reply = bus.call_sync(NM, path, "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", (interface, prop)), GLib.VariantType("(v)"),
                          Gio.DBusCallFlags.NONE, TIMEOUT_MS, None)
    return reply.unpack()[0]


def wifi_name(iface: str) -> str | None:
    """The name of the Wi-Fi network ``iface`` is connected to, asked from
    NetworkManager on this computer. None when it isn't connected or there's
    no NetworkManager. Blocks for at most a second: call it off the main
    thread."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        device = bus.call_sync(NM, "/org/freedesktop/NetworkManager", NM, "GetDeviceByIpIface",
                               GLib.Variant("(s)", (iface,)), GLib.VariantType("(o)"),
                               Gio.DBusCallFlags.NONE, TIMEOUT_MS, None).unpack()[0]
        ap = _prop(bus, device, NM + ".Device.Wireless", "ActiveAccessPoint")
        if not ap or ap == "/":
            return None
        return ssid_text(_prop(bus, ap, NM + ".AccessPoint", "Ssid"))
    except GLib.Error:
        return None
