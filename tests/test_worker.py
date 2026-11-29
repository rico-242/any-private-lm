import locale
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from privatelm_worker.discovery import service, TYPE
from privatelm_worker.planner import plan
from privatelm_worker.protocol import assign_ports, parse_qr, Worker, worker_id


class ContractTests(unittest.TestCase):
    worker = Worker("192.168.7.9", 50053, "PC & GPU + Ü", 16001, 24.25, "abc")

    def test_dns_sd(self):
        with patch.object(locale, "localeconv", return_value={"decimal_point": ","}):
            info = service(self.worker)
        self.assertEqual(info.type, "_privatelm._tcp.local.")
        self.assertTrue(info.name.endswith(TYPE))
        self.assertEqual(info.parsed_addresses(), [self.worker.host])
        self.assertEqual(info.port, 50053)
        self.assertEqual(info.properties, {b"ram": b"16001", b"bw": b"24.2",
                         b"model": self.worker.name.encode(), b"v": b"rpc7", b"id": b"abc"})

    def test_qr(self):
        w = self.worker
        self.assertEqual(parse_qr(w.uri()), dict(host=w.host, port=w.port, name=w.name,
                         model=w.name, ram=w.ram, bw=24.2, id=w.id))
        sparse = parse_qr("privatelm://anything?host=pc&port=7&ram=oops")
        self.assertEqual(sparse, dict(host="pc", port=7, name="pc", model=None, ram=None, bw=None, id=None))
        for bad in ["https://worker?host=x&port=1", "privatelm://worker?port=1",
                    "privatelm://worker?host=x&port=no"]:
            with self.assertRaises(ValueError):
                parse_qr(bad)

    def test_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            first = worker_id(path, "GPU0")
            self.assertEqual(UUID(first).version, 4)
            self.assertNotEqual(first, worker_id(path, "GPU1"))
            self.assertEqual(first, worker_id(path, "GPU0"))

    def test_ports(self):
        self.assertEqual(list(assign_ports(50052, 3)), [50052, 50053, 50054])
        self.assertEqual(list(assign_ports(65535, 1)), [65535])
        for first, n in [(65535, 2), (0, 1), (1, 0)]:
            with self.assertRaises(ValueError):
                assign_ports(first, n)

    def test_planner(self):
        self.assertAlmostEqual(plan(100, 200, 1, [(20, 20)])[0], 95)
        self.assertEqual(plan(1000, 200, 1, [(None, None)]), [0, 1100])
        self.assertAlmostEqual(plan(100, 200, 1, [(100, 20)], False)[0], 110)
        with self.assertRaises(ValueError):
            plan(2000, 100, 1, [(None, None)])
