"""Tests for tools/probe/module_watch.py (no network access)."""
import importlib.util
import json
import pathlib
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("module_watch", ROOT / "tools/probe/module_watch.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

TRAFFIC = json.loads((ROOT / "tools/re/captures/link-25-module-traffic.json").read_text())


def block(kind, body):
    body += b"\0" * (-len(body) % 4)
    size = len(body) + 12
    return struct.pack("<II", kind, size) + body + struct.pack("<I", size)


def ipv4(src, ip_id):
    eth = bytes(6) + bytes.fromhex("0004a3c1ab85") + b"\x08\x00"
    hdr = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20, ip_id, 0, 100, 6, 0, bytes(map(int, src.split("."))), bytes(4))
    return eth + hdr


def packet(ts_units, frame):
    return block(6, struct.pack("<IIIII", 0, ts_units >> 32, ts_units & 0xFFFFFFFF, len(frame), len(frame)) + frame)


def pcapng(tsresol, frames):
    shb = block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))
    opts = b"" if tsresol is None else struct.pack("<HHB3x", 9, 1, tsresol) + struct.pack("<HH", 0, 0)
    idb = block(1, struct.pack("<HHI", 1, 0, 0) + opts)
    return shb + idb + b"".join(packet(t, f) for t, f in frames)


class PcapngTest(unittest.TestCase):
    def test_reads_module_ids_in_microseconds_by_default(self):
        data = pcapng(None, [(1_500_000, ipv4("192.168.1.101", 10)),
                             (1_600_000, ipv4("192.168.1.86", 99)),
                             (2_000_000, ipv4("192.168.1.101", 15))])
        ids = watch.module_ip_ids(watch.read_pcapng(data), "192.168.1.101")
        self.assertEqual([i for _, i in ids], [10, 15])
        self.assertAlmostEqual(ids[0][0], 1.5)
        gap = watch.hidden(ids)
        self.assertEqual(gap[0][1], 4)
        self.assertAlmostEqual(gap[0][2], 8.0)

    def test_honours_nanosecond_resolution(self):
        data = pcapng(9, [(3_250_000_000, ipv4("192.168.1.101", 1))])
        self.assertAlmostEqual(watch.read_pcapng(data)[0][0], 3.25)

    def test_counter_wraps(self):
        self.assertEqual(watch.hidden([(0.0, 65534), (1.0, 2)])[0][1], 3)


class CaptureTest(unittest.TestCase):
    """link-25: the hidden traffic exists only while a client is connected."""

    def setUp(self):
        samples = [(s["t"], s["id"]) for s in TRAFFIC["module_ip_id"] if "id" in s]
        self.gaps = watch.hidden(samples)
        self.closed = max(f["t"] for f in TRAFFIC["frames"] if f["dir"] == "tx")

    def test_quiet_before_the_connect(self):
        self.assertEqual(watch.rate(self.gaps, -3, 0), 0)

    def test_about_24_per_second_while_connected_without_requests(self):
        self.assertTrue(20 < watch.rate(self.gaps, 3, 19) < 28)

    def test_stops_some_seconds_after_the_close(self):
        self.assertTrue(20 < watch.rate(self.gaps, self.closed, self.closed + 6) < 28)
        # Only the 4 packets after the gateway ARP at +16 s remain.
        self.assertLess(watch.rate(self.gaps, self.closed + 10, self.closed + 40), 0.2)
        self.assertEqual(watch.rate(self.gaps, self.closed + 20, self.closed + 85), 0)
        end = watch.stream_end(self.gaps, self.closed)
        self.assertTrue(6 < end - self.closed < 9, end - self.closed)
        self.assertTrue(46 < end < 49, end)

    def test_no_stream_end_without_traffic(self):
        self.assertIsNone(watch.stream_end([(1.0, 0, 0.0), (2.0, 4, 4.0)], 0))

    def test_the_dsp_answered_only_the_first_two_requests(self):
        rx = [f for f in TRAFFIC["frames"] if f["dir"] == "rx"]
        self.assertEqual([bytes.fromhex(f["hex"])[5] for f in rx], [0x10, 0x13])
        self.assertTrue(all(f["t"] < 1 for f in rx))


class SafetyTest(unittest.TestCase):
    def test_only_read_only_frames(self):
        self.assertEqual(watch.frame(0x10).hex(" "), "10 02 00 01 01 10 10 03 11")
        for cmd in (0x12, 0x20, 0x21, 0x35):
            with self.assertRaises(ValueError):
                watch.frame(cmd)


if __name__ == "__main__":
    unittest.main()
