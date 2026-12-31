from pathlib import Path
import socket
import ssl
import tempfile
import unittest
from unittest.mock import Mock, patch
import zlib

import bridge
import pair_wifi
import wireless


class PairingTest(unittest.TestCase):
    def test_wifi_and_usb_must_refer_to_same_board(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "device").write_text("original")
            self.assertEqual(wireless.validate_pair(None, root), "original")
            with self.assertRaises(ValueError):
                wireless.validate_pair("other", root)

    def test_profile_size_and_no_truncation(self):
        data = pair_wifi.pack_profile(*([b"x"] * 7))
        self.assertEqual(len(data), 2610)
        for ssid in (b"", b"x"*33, b"a\0b"):
            with self.assertRaises(ValueError):
                pair_wifi.pack_profile(ssid, *([b"x"]*6))

    def test_pair_requires_usb_handshake(self):
        port = Mock()
        port.readline.side_effect = [b"STACKCHAN 1", b"NET ERROR"]
        with self.assertRaises(RuntimeError):
            pair_wifi.provision(port, b"secret")
        self.assertTrue(all(b"secret" not in c.args[0] for c in port.write.call_args_list))
        port.readline.side_effect = [b"STACKCHAN 1", b"NET READY", b"NET OK"]
        pair_wifi.provision(port, b"payload")
        port.write.assert_called_with(b"payload")


class WirelessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        pair_wifi.certificates(cls.root)

    def connect(self, paired=True):
        context = ssl.create_default_context(cafile=str(self.root / "ca.pem"))
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        if paired:
            context.load_cert_chain(self.root / "board.pem", self.root / "board.key")
        listener = wireless.Listener(self.root, address="127.0.0.1", port=0)
        self.addCleanup(listener.socket.close)
        raw = socket.create_connection(listener.socket.getsockname(), timeout=3)
        board = context.wrap_socket(raw, server_hostname="stackchan.local")
        self.addCleanup(board.close)
        return board, listener

    def test_requires_paired_client_certificate(self):
        with self.assertRaises(ssl.SSLError):
            self.connect(False)

    def test_fragmented_records_and_binary_payload(self):
        board, listener = self.connect()
        pcm = bytes(range(256)) * 32
        board.sendall(b"STACK")
        board.sendall(b"CHAN 1\nREC 1 8192 " + str(zlib.crc32(pcm)).encode() + b"\n" + pcm[:500])
        board.sendall(pcm[500:] + b"NEXT 1 0\n")
        with listener.ready.get(timeout=3) as peer:
            self.assertEqual(peer.readline(100), wireless.GREETING)
            self.assertTrue(peer.readline(100).startswith(b"REC 1 "))
            self.assertEqual(bridge.receive(peer, len(pcm)), pcm)
            self.assertEqual(peer.readline(100), b"NEXT 1 0\n")
            peer.write(b"READY 1\n")
            self.assertEqual(board.recv(99), b"READY 1\n")
            board.close()
            with self.assertRaises(OSError):
                peer.readline(10)

    @patch("bridge.port_candidates")
    @patch("bridge.serve")
    @patch("bridge.time.sleep")
    def test_fallback_to_same_usb(self, sleep, serve, scan):
        listener = Mock()
        peer = Mock()
        peer.__enter__ = Mock(return_value=peer)
        peer.__exit__ = Mock(return_value=False)
        listener.take.side_effect = [peer, None]
        scan.return_value = [Mock(device="USB1", serial_number="other"),
                             Mock(device="USB2", serial_number="original")]
        serve.side_effect = [ConnectionError(), KeyboardInterrupt()]
        with patch("bridge.serial.Serial") as usb, self.assertRaises(KeyboardInterrupt):
            bridge.connect_loop(None, Mock(), identity="original", wireless=listener)
        self.assertEqual(usb.call_args.args[0], "USB2")
        self.assertIs(serve.call_args_list[0].args[0], peer)
