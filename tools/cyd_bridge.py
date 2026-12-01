#!/usr/bin/env python3
"""
USB-Serial MIDI Host Bridge for classic ESP32 CYD (fm1buddy cyd-esp32).

Bridges local Linux ALSA rawmidi USB MIDI devices (M-VAVE FM-1, ota-FM-1,
SMK-37, USB MIDI keyboards) over the CYD's CH340 serial port so fm1buddy can
install .fwsc firmwares, edit SLOOP/samples, and route MIDI without native USB
host hardware on the ESP32.

Usage:
  python3 tools/cyd_bridge.py [--port /dev/ttyUSB0] [--baud 460800]
  python3 tools/cyd_bridge.py --port /dev/ttyUSB0 --demo-fm1 --quit-after 5
"""
import argparse
import glob
import os
import re
import select
import signal
import struct
import sys
import time
import serial

BR_SYNC0 = 0xF1
BR_SYNC1 = 0x4D

CMD_HELLO = 0x01
CMD_BYE = 0x02
CMD_PING = 0x03
CMD_MOUNT = 0x10
CMD_UMOUNT = 0x11
CMD_MIDI_IN = 0x20
CMD_HELLO_ACK = 0x81
CMD_PONG = 0x83
CMD_MIDI_OUT = 0xA0

HS_QUERY = bytes([0xF0, 0x00, 0x32, 0x45, 0x00, 0x00, 0x00, 0x40, 0x7F, 0xF7])


def pack7(raw: bytes) -> bytes:
    acc = 0
    nb = 0
    out = bytearray()
    for b in raw:
        acc |= b << nb
        nb += 8
        while nb >= 7:
            out.append(acc & 0x7F)
            acc >>= 7
            nb -= 7
    if nb:
        out.append(acc & 0x7F)
    return bytes(out)


def make_identity_sysex(ident: str = "FM-1_015") -> bytes:
    # Matches parseIdentity() in lib/fm1core/src/fm1.cpp (34 unpacked bytes)
    body = bytearray(34)
    body[0] = 0x00
    body[1] = 0x59
    body[2] = 0x11
    body[3] = 27
    raw_id = ident.encode("ascii")[:26]
    body[6 : 6 + len(raw_id)] = raw_id
    body[33] = (~sum(body[6:33])) & 0xFF
    return b"\xF0" + pack7(bytes(body)) + b"\xF7"


def encode_frame(cmd: int, payload: bytes = b"") -> bytes:
    ln = len(payload)
    hdr = bytes([BR_SYNC0, BR_SYNC1, cmd, ln & 0xFF, (ln >> 8) & 0xFF])
    crc = cmd ^ hdr[3] ^ hdr[4]
    for b in payload:
        crc ^= b
    return hdr + payload + bytes([crc])


class MidiByteEncoder:
    """Convert a raw MIDI byte stream into 4-byte USB-MIDI Event Packets."""

    def __init__(self):
        self.syx = bytearray()
        self.in_syx = False
        self.st = 0
        self.need = 0
        self.msg = bytearray()

    @staticmethod
    def _data_len(status: int) -> int:
        hi = status & 0xF0
        if hi in (0xC0, 0xD0):
            return 1
        if hi in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
            return 2
        if status in (0xF1, 0xF3):
            return 1
        if status == 0xF2:
            return 2
        return 0

    def feed(self, data: bytes) -> bytes:
        pkts = bytearray()
        for b in data:
            if b >= 0xF8:
                pkts.extend((0x0F, b, 0, 0))
                continue
            if b == 0xF0:
                self.in_syx = True
                self.syx = bytearray([0xF0])
                continue
            if self.in_syx:
                if b == 0xF7:
                    self.syx.append(0xF7)
                    self.in_syx = False
                    i = 0
                    n = len(self.syx)
                    while i + 3 < n:
                        pkts.extend((0x04, self.syx[i], self.syx[i + 1], self.syx[i + 2]))
                        i += 3
                    rem = n - i
                    if rem == 1:
                        pkts.extend((0x05, self.syx[i], 0, 0))
                    elif rem == 2:
                        pkts.extend((0x06, self.syx[i], self.syx[i + 1], 0))
                    elif rem == 3:
                        pkts.extend((0x07, self.syx[i], self.syx[i + 1], self.syx[i + 2]))
                    self.syx.clear()
                elif b & 0x80:
                    self.in_syx = False
                    self.syx.clear()
                    # Fall through to handle new status byte
                else:
                    self.syx.append(b)
                    continue
            if b & 0x80:
                if b in (0xF6,):
                    pkts.extend((0x05, b, 0, 0))
                    self.st = 0
                    self.need = 0
                elif b < 0xF0:
                    self.st = b
                    self.need = self._data_len(b)
                    self.msg = bytearray([b])
                else:
                    d = self._data_len(b)
                    self.st = 0
                    self.need = d
                    self.msg = bytearray([b])
                    if d == 0:
                        pkts.extend((0x05, b, 0, 0))
            else:
                if not self.msg and self.st:
                    self.msg = bytearray([self.st])
                if self.need > 0:
                    self.msg.append(b)
                    if len(self.msg) == 1 + self.need:
                        s0 = self.msg[0]
                        cin = (s0 >> 4) & 0x0F if s0 < 0xF0 else (0x02 if self.need == 1 else 0x03)
                        b1 = self.msg[1] if len(self.msg) > 1 else 0
                        b2 = self.msg[2] if len(self.msg) > 2 else 0
                        pkts.extend((cin, s0, b1, b2))
                        self.msg.clear()
        return bytes(pkts)


def usb_packets_to_midi_bytes(pkts: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(pkts) - 3, 4):
        cin = pkts[i] & 0x0F
        b1, b2, b3 = pkts[i + 1], pkts[i + 2], pkts[i + 3]
        if cin in (0x05, 0x0F):
            out.append(b1)
        elif cin in (0x02, 0x06, 0x0C, 0x0D):
            out.extend((b1, b2))
        elif cin in (0x03, 0x04, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0E):
            out.extend((b1, b2, b3))
    return bytes(out)


def scan_alsa_usb_midi():
    """Return dict of key -> (dev_path, vid, pid, name, port) for Linux ALSA rawmidi devices."""
    devices = {}
    if not os.path.exists("/proc/asound/cards"):
        return devices
    cards_txt = open("/proc/asound/cards", "r", errors="replace").read()
    card_names = {}
    for line in cards_txt.splitlines():
        m = re.match(r"^\s*(\d+)\s+\[[^\]]+\]:\s*[^-]+-\s*(.+)$", line)
        if m:
            card_names[int(m.group(1))] = m.group(2).strip()
    for path in sorted(glob.glob("/dev/snd/midiC*D*")):
        m = re.match(r"/dev/snd/midiC(\d+)D(\d+)$", path)
        if not m:
            continue
        card = int(m.group(1))
        dev_idx = int(m.group(2))
        vid, pid = 0x1209, 0x0001
        uevent = f"/sys/class/sound/card{card}/device/uevent"
        if os.path.exists(uevent):
            txt = open(uevent, "r", errors="replace").read()
            pm = re.search(r"PRODUCT=([0-9a-fA-F]+)/([0-9a-fA-F]+)/", txt)
            if pm:
                vid = int(pm.group(1), 16)
                pid = int(pm.group(2), 16)
        name = card_names.get(card, f"MIDI {card}")
        if dev_idx > 0:
            name = f"{name} #{dev_idx + 1}"
        devices[path] = (path, vid, pid, name[:31], "")
    return devices


def open_serial_no_reset(port_path: str, baud: int = 115200) -> serial.Serial:
    s = serial.Serial()
    s.port = port_path
    s.baudrate = baud
    s.timeout = 0.05
    s.dtr = False
    s.rts = False
    s.open()
    return s


def mount_payload(slot: int, vid: int, pid: int, name: str, port_str: str = "") -> bytes:
    p_bytes = port_str.encode("ascii", "replace")[:8].ljust(8, b"\x00")
    n_bytes = name.encode("ascii", "replace")[:32]
    return struct.pack("<BHH", slot, vid, pid) + p_bytes + n_bytes


def main():
    ap = argparse.ArgumentParser(description="fm1buddy classic CYD USB-Serial MIDI Host Bridge")
    ap.add_argument("--port", default=None, help="Serial port (default: auto-detect /dev/ttyUSB*)")
    ap.add_argument("--baud", type=int, default=460800, help="Bridge baud rate after HELLO (default: 460800)")
    ap.add_argument("--demo-fm1", action="store_true", help="Mount a virtual FM-1_015 in slot 0 for testing")
    ap.add_argument("--quit-after", type=float, default=0.0, help="Exit cleanly after N seconds")
    args = ap.parse_args()

    port_path = args.port or (glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*") + [None])[0]
    if not port_path:
        sys.exit("No serial port found (/dev/ttyUSB* or /dev/ttyACM*). Pass --port.")

    ser = open_serial_no_reset(port_path, 115200)
    time.sleep(0.05)
    ser.reset_input_buffer()

    # Negotiate HELLO at 115200 (retry briefly in case CH340 pulsed reset on open), then switch to args.baud
    hello_pkt = encode_frame(CMD_HELLO, struct.pack("<I", args.baud))
    rx_buf = bytearray()
    got_ack = False
    t_end = time.time() + 5.0
    next_hello = 0.0
    while time.time() < t_end and not got_ack:
        now = time.time()
        if now >= next_hello:
            ser.write(hello_pkt)
            ser.flush()
            next_hello = now + 0.25
        chunk = ser.read(256)
        if chunk:
            rx_buf.extend(chunk)
            idx = rx_buf.find(bytes([BR_SYNC0, BR_SYNC1, CMD_HELLO_ACK]))
            if idx >= 0 and len(rx_buf) >= idx + 10:
                got_ack = True
                del rx_buf[: idx + 10]
    if not got_ack:
        ser.close()
        sys.exit(f"CYD on {port_path} did not respond to HELLO")

    if args.baud != 115200:
        ser.baudrate = args.baud
    print(f"Bridge connected to {port_path} at {args.baud} baud", flush=True)

    running = True

    def stop_handler(_sig, _frm):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop_handler)
    signal.signal(signal.SIGTERM, stop_handler)

    # Slot tracking: slot 0..3 -> dict(key, fd, enc, vid, pid, name)
    slots = [None, None, None, None]
    demo_syx_buf = bytearray()

    def mount_slot(slot: int, key: str, fd, vid: int, pid: int, name: str):
        slots[slot] = {"key": key, "fd": fd, "enc": MidiByteEncoder(), "vid": vid, "pid": pid, "name": name}
        ser.write(encode_frame(CMD_MOUNT, mount_payload(slot, vid, pid, name)))
        print(f"Mounted slot {slot}: {name} ({vid:04X}:{pid:04X})", flush=True)

    def umount_slot(slot: int):
        info = slots[slot]
        if info:
            if info["fd"] is not None:
                try:
                    os.close(info["fd"])
                except OSError:
                    pass
            ser.write(encode_frame(CMD_UMOUNT, bytes([slot])))
            print(f"Unmounted slot {slot}: {info['name']}", flush=True)
            slots[slot] = None

    if args.demo_fm1:
        mount_slot(0, "__demo__", None, 0x1209, 0x7090, "FM-1")

    start_time = time.time()
    last_ping = 0.0
    last_scan = 0.0
    rx_state = 0
    rx_cmd = 0
    rx_len = 0
    rx_crc = 0
    rx_payload = bytearray()

    def handle_cyd_frame(cmd: int, payload: bytes):
        nonlocal demo_syx_buf
        if cmd == CMD_MIDI_OUT and len(payload) >= 5:
            slot = payload[0]
            if slot < 4 and slots[slot]:
                raw = usb_packets_to_midi_bytes(payload[1:])
                if not raw:
                    return
                if slots[slot]["key"] == "__demo__":
                    demo_syx_buf.extend(raw)
                    if HS_QUERY in demo_syx_buf:
                        demo_syx_buf.clear()
                        reply = make_identity_sysex("FM-1_015")
                        pkts = slots[slot]["enc"].feed(reply)
                        for off in range(0, len(pkts), 64):
                            ser.write(encode_frame(CMD_MIDI_IN, bytes([slot]) + pkts[off : off + 64]))
                        print("Demo FM-1 answered HS_QUERY -> FM-1_015", flush=True)
                elif slots[slot]["fd"] is not None:
                    try:
                        os.write(slots[slot]["fd"], raw)
                    except OSError:
                        umount_slot(slot)

    try:
        while running:
            now = time.time()
            if args.quit_after > 0 and now - start_time >= args.quit_after:
                break

            if now - last_ping >= 1.5:
                ser.write(encode_frame(CMD_PING))
                last_ping = now

            if not args.demo_fm1 and now - last_scan >= 0.25:
                last_scan = now
                found = scan_alsa_usb_midi()
                for slot in range(4):
                    if slots[slot] and slots[slot]["key"] not in found:
                        umount_slot(slot)
                active_keys = {s["key"] for s in slots if s}
                for key, (_path, vid, pid, name, _port) in found.items():
                    if key in active_keys:
                        continue
                    free_slot = next((i for i in range(4) if slots[i] is None), None)
                    if free_slot is None:
                        break
                    try:
                        fd = os.open(key, os.O_RDWR | os.O_NONBLOCK)
                        mount_slot(free_slot, key, fd, vid, pid, name)
                    except OSError as e:
                        print(f"Cannot open {key}: {e}", file=sys.stderr)

            # Read MIDI IN from mounted ALSA rawmidi devices
            fds = [s["fd"] for s in slots if s and s["fd"] is not None]
            if fds:
                rlist, _, _ = select.select(fds, [], [], 0.01)
                for fd in rlist:
                    slot = next((i for i, s in enumerate(slots) if s and s["fd"] == fd), None)
                    if slot is None:
                        continue
                    try:
                        raw = os.read(fd, 512)
                    except BlockingIOError:
                        raw = b""
                    except OSError:
                        umount_slot(slot)
                        continue
                    if raw:
                        pkts = slots[slot]["enc"].feed(raw)
                        for off in range(0, len(pkts), 64):
                            ser.write(encode_frame(CMD_MIDI_IN, bytes([slot]) + pkts[off : off + 64]))
            else:
                time.sleep(0.01)

            # Read frames from CYD
            data = ser.read(512)
            for b in data:
                if rx_state == 0:
                    if b == BR_SYNC0:
                        rx_state = 1
                elif rx_state == 1:
                    rx_state = 2 if b == BR_SYNC1 else 0
                elif rx_state == 2:
                    rx_cmd = b
                    rx_crc = b
                    rx_state = 3
                elif rx_state == 3:
                    rx_len = b
                    rx_crc ^= b
                    rx_state = 4
                elif rx_state == 4:
                    rx_len |= b << 8
                    rx_crc ^= b
                    rx_payload.clear()
                    rx_state = 6 if rx_len == 0 else (5 if rx_len <= 256 else 0)
                elif rx_state == 5:
                    rx_payload.append(b)
                    rx_crc ^= b
                    if len(rx_payload) >= rx_len:
                        rx_state = 6
                elif rx_state == 6:
                    rx_state = 0
                    if b == rx_crc:
                        handle_cyd_frame(rx_cmd, bytes(rx_payload))
    finally:
        for slot in range(4):
            umount_slot(slot)
        try:
            ser.write(encode_frame(CMD_BYE))
            ser.flush()
        except OSError:
            pass
        ser.close()
        print("Bridge closed cleanly", flush=True)


if __name__ == "__main__":
    main()
