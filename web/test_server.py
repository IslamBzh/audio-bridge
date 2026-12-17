import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from server import BlueZ, Failure, Mock, Selection, Server, address_of, parse_devices
import subprocess


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.mock = Mock()
        self.server = Server(0, self.mock)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, payload=None, **headers):
        conn = http.client.HTTPConnection(self.server.host, timeout=3)
        try:
            body = json.dumps(payload) if payload is not None else None
            if payload is not None:
                headers.setdefault("Content-Type", "application/json")
            conn.request(method, path, body, headers)
            res = conn.getresponse()
            data = res.read()
            self.assertEqual(res.getheader("X-Frame-Options"), "DENY")
            if "application/json" in res.getheader("Content-Type"):
                data = json.loads(data)
            return res.status, data
        finally:
            conn.close()

    def post(self, action, payload):
        return self.request("POST", "/api/" + action, payload, Origin=self.server.origin)

    def test_demo_workflow(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"app.js", page)
        self.assertEqual(self.request("GET", "/app.js")[0], 200)
        self.assertEqual(self.request("GET", "/style.css")[0], 200)
        self.assertEqual(self.request("GET", "/api/status")[1]["status"]["backend"], "mock")
        status, data = self.post("discover", {})
        self.assertEqual(status, 200)
        self.assertEqual(len(data["devices"]), 2)
        addr = {"address": data["devices"][0]["address"]}
        self.assertEqual(self.post("connect", addr)[0], 409)
        self.assertTrue(self.post("pair", addr)[1]["devices"][0]["paired"])
        self.assertFalse(self.post("connect", addr)[1]["devices"][0]["trusted"])
        self.assertEqual(self.request("GET", "/api/status")[1]["status"]["selected"], addr["address"])
        self.assertTrue(self.post("trust", addr)[1]["devices"][0]["trusted"])
        self.assertFalse(self.post("untrust", addr)[1]["devices"][0]["trusted"])
        disconnected = self.post("disconnect", addr)[1]
        self.assertFalse(disconnected["devices"][0]["connected"])
        self.assertIsNone(disconnected["status"]["selected"])

    def test_refuses_nonlocal_requests(self):
        self.assertEqual(self.request("GET", "/", Host="example.test:8765")[0], 403)
        self.assertEqual(self.request("GET", "/api/status", **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        for origin in ("http://example.test", "null"):
            self.assertEqual(self.request("POST", "/api/discover", {}, Origin=origin)[0], 403)
        self.assertEqual(self.request("POST", "/api/discover", {})[0], 403)
        self.assertEqual(self.request("POST", "/api/discover", {}, Origin=self.server.origin,
                                      **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("GET", "/api/discover")[0], 404)
        self.assertEqual(self.mock.devices(), [])

    def test_invalid_actions_and_addresses(self):
        self.assertEqual(self.post("pair", {"address": "--help"})[0], 400)
        self.assertEqual(self.post("pair", {"address": "02:00:00:00:00:01\nscan"})[0], 400)
        self.assertEqual(self.post("remove", {"address": "02:00:00:00:00:01"})[0], 404)
        self.assertEqual(self.post("discover", {"seconds": 100})[0], 400)


class BlueZTests(unittest.TestCase):
    def test_bluez_device_parser_and_mac(self):
        self.assertEqual(address_of("aa:bb:cc:dd:ee:ff"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(parse_devices("junk\nDevice aa:bb:cc:dd:ee:ff Sound Bar\n"),
                         {"AA:BB:CC:DD:EE:FF": "Sound Bar"})
        with self.assertRaises(Failure):
            address_of("hci0")

    @patch("server.subprocess.run")
    def test_known_scan_timer_exit(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, stdout="Discovery started\n")
        BlueZ("/usr/bin/bluetoothctl").ctl("scan", "bredr", seconds=9, scan=True)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/bluetoothctl", "--timeout", "9", "scan", "bredr"])
        self.assertEqual(run.call_args.kwargs["timeout"], 12)

    @patch("server.subprocess.run")
    def test_refuses_unconfirmed_scan(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, stdout="Waiting for bluetoothd\n")
        with self.assertRaises(Failure):
            BlueZ("/usr/bin/bluetoothctl").ctl("scan", "bredr", seconds=9, scan=True)

    @patch.object(BlueZ, "ctl")
    @patch.object(BlueZ, "devices", return_value=[])
    @patch.object(BlueZ, "route")
    def test_linux_connect_uses_audio_route(self, route, devices, ctl):
        addr = "02:00:00:00:00:01"
        ctl.side_effect = ["Paired: yes\nConnected: no\n", "Paired: yes\nConnected: yes\n"]
        BlueZ("/usr/bin/bluetoothctl").action("connect", addr)
        route.assert_called_once_with("--select", addr)
        self.assertEqual([call.args for call in ctl.call_args_list], [("info", addr), ("info", addr)])
        devices.assert_called_once()

    @patch.object(BlueZ, "ctl")
    @patch.object(BlueZ, "route")
    def test_existing_pairing_not_redone_and_no_implicit_trust(self, route, ctl):
        with patch.object(BlueZ, "devices", return_value=[]):
            addr = "02:00:00:00:00:01"
            ctl.return_value = "Paired: yes\nTrusted: no\n"
            BlueZ("/usr/bin/bluetoothctl").action("pair", addr)
            self.assertEqual(ctl.call_count, 2)
            self.assertTrue(all(call.args == ("info", addr) for call in ctl.call_args_list))
            route.assert_not_called()

    def test_route_selection_file_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "speaker"
            selection = Selection(path)
            self.assertIsNone(selection.get())
            path.write_text("02:00:00:00:00:01\n", encoding="ascii")
            self.assertEqual(selection.get(), "02:00:00:00:00:01")
            path.write_text("invalid", encoding="ascii")
            self.assertIsNone(selection.get())


if __name__ == "__main__":
    unittest.main()
