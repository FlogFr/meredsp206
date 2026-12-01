#!/usr/bin/env python3
"""Watch what the DSP 206's Ethernet module sends while a client is connected.

The module's IP stack stamps every packet it sends with one global IP
identification counter. A capture of the packets it sends *us* therefore
shows, in the gaps between their IDs, how many packets it sent to anyone else
(claude/docs/connection.md section 4). The DSP stops answering while the
module sends that hidden traffic.

The session: UDP discovery to port 30303 every 0.5 s (each reply is an ID
sample), a TCP connect, 0x10 and 0x13, IDLE seconds with no request, 0x13
every 2 s for TAIL seconds, 0x11 and close, then AFTER seconds of samples.
Only read-only commands are sent (claude/rules/device-safety.md). Needs
dumpcap and membership of the wireshark group. Wait at least 60 s between
two runs.
"""
import argparse
import importlib.util
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_spec = importlib.util.spec_from_file_location("dsp206_dump", Path(__file__).with_name("dsp206_dump.py"))
_dump = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_dump)
READ_ONLY = _dump.READ_ONLY
DISCOVERY = b"Discovery: Who is out there?\0"


def frame(cmd, dev=1):
    if cmd not in READ_ONLY:
        raise ValueError("command 0x%02x is not in the read-only whitelist" % cmd)
    return _dump.frame(dev, cmd)


def read_pcapng(data):
    """(timestamp, interface, frame) for every packet of a little-endian pcapng file."""
    out, resol, i = [], [], 0
    while i + 12 <= len(data):
        kind, size = struct.unpack_from("<II", data, i)
        if size < 12:
            break
        if kind == 0x0A0D0D0A:
            resol = []
        elif kind == 1:  # interface description: look for if_tsresol (option 9)
            r, j = 1e-6, i + 16
            while j + 4 <= i + size - 4:
                code, n = struct.unpack_from("<HH", data, j)
                if code == 0:
                    break
                if code == 9:
                    v = data[j + 4]
                    r = 2.0 ** -(v & 0x7F) if v & 0x80 else 10.0 ** -v
                j += 4 + (n + 3) // 4 * 4
            resol.append(r)
        elif kind == 6:  # enhanced packet
            iface, hi, lo, caplen = struct.unpack_from("<IIII", data, i + 8)
            ts = ((hi << 32) | lo) * (resol[iface] if iface < len(resol) else 1e-6)
            out.append((ts, iface, data[i + 28 : i + 28 + caplen]))
        i += size
    return out


def module_ip_ids(packets, host):
    """(timestamp, IP identification) of the IPv4 packets sent by `host`."""
    src = socket.inet_aton(host)
    return [
        (ts, struct.unpack_from(">H", f, 18)[0])
        for ts, _, f in packets
        if len(f) >= 34 and f[12:14] == b"\x08\x00" and f[26:30] == src
    ]


def hidden(samples):
    """(time, packets sent elsewhere since the previous sample, per second) between samples."""
    out = []
    for (t0, a), (t1, b) in zip(samples, samples[1:]):
        n = (b - a - 1) % 65536
        out.append((t1, n, n / (t1 - t0) if t1 > t0 else 0.0))
    return out


def rate(gaps, start, end):
    """Hidden packets per second over the samples taken in [start, end)."""
    inside = [g for g in gaps if start <= g[0] < end]
    span = (inside[-1][0] - inside[0][0]) if len(inside) > 1 else 0
    return sum(g[1] for g in inside[1:]) / span if span else 0.0


def stream_end(gaps, after, min_rate=5.0):
    """Time of the last sample after `after` that closes an interval with at
    least `min_rate` hidden packets per second, or None."""
    busy = [t for t, _, r in gaps if t > after and r >= min_rate]
    return busy[-1] if busy else None


class Sampler(threading.Thread):
    def __init__(self, host):
        super().__init__(daemon=True)
        self.host, self.period, self.stop = host, 0.5, threading.Event()

    def run(self):
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.settimeout(0.3)
        while not self.stop.is_set():
            t = time.monotonic()
            u.sendto(DISCOVERY, (self.host, 30303))
            try:
                u.recvfrom(512)
            except socket.timeout:
                pass
            self.stop.wait(max(0.0, self.period - (time.monotonic() - t)))


def session(host, idle, tail, log):
    def ask(cmd):
        f = frame(cmd)
        s.sendall(f)
        log.append({"t": time.time(), "dir": "tx", "hex": f.hex()})
        if cmd == 0x11:
            return
        try:
            r = s.recv(256)
            log.append({"t": time.time(), "dir": "rx", "hex": r.hex()})
        except socket.timeout:
            pass

    s = socket.create_connection((host, 9761), timeout=3)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    s.settimeout(0.8)
    connected = time.time()
    ask(0x10)
    ask(0x13)
    time.sleep(idle)
    end = time.monotonic() + tail
    while time.monotonic() < end:
        ask(0x13)
        time.sleep(1.2)
    ask(0x11)
    s.close()
    return connected, time.time()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="192.168.1.101")
    ap.add_argument("--iface", default="enp42s0", help="capture interface (dumpcap -i)")
    ap.add_argument("--idle", type=float, default=20)
    ap.add_argument("--tail", type=float, default=10)
    ap.add_argument("--after", type=float, default=30)
    ap.add_argument("-o", "--out", default="module-watch.json")
    a = ap.parse_args()

    fd, pcap = tempfile.mkstemp(suffix=".pcapng")
    os.close(fd)
    cap = subprocess.Popen(["dumpcap", "-q", "-i", a.iface, "-f", f"host {a.host}", "-w", pcap],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sampler = Sampler(a.host)
    log = []
    try:
        time.sleep(1.5)
        sampler.start()
        time.sleep(2)
        connected, closed = session(a.host, a.idle, a.tail, log)
        sampler.period = 1.0
        time.sleep(a.after)
    finally:
        sampler.stop.set()
        time.sleep(0.5)
        cap.terminate()
        cap.wait()
    gaps = hidden([(t - connected, i) for t, i in module_ip_ids(read_pcapng(Path(pcap).read_bytes()), a.host)])
    os.unlink(pcap)
    up = closed - connected
    replies = sum(1 for e in log if e["dir"] == "rx")
    print(f"replies: {replies} of {sum(1 for e in log if e['dir'] == 'tx') - 1} requests")
    for label, lo, hi in (("before the connect", -9, 0), ("first second", 0, 1), ("connected, from 2 s", 2, up)):
        print(f"hidden packets per second, {label:>20}: {rate(gaps, lo, hi):5.1f}")
    end = stream_end(gaps, up)
    if end is None:
        print("no hidden traffic after the close")
    elif gaps and end >= gaps[-1][0] - 2:
        print(f"hidden traffic still running {end - up:.1f} s after the close (end of the samples)")
    else:
        print(f"hidden traffic ended {end - up:.1f} s after the close, {end:.1f} s after the connect")
    with open(a.out, "w") as fh:
        json.dump({"host": a.host, "closed_at": round(up, 3),
                   "frames": [dict(e, t=round(e["t"] - connected, 4)) for e in log],
                   "hidden": [[round(t, 3), n] for t, n, _ in gaps]}, fh, indent=0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
