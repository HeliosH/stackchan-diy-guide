import io
import os
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest.mock import Mock, patch

import serial

import bridge
from providers.local import Codex


class BridgeTest(unittest.TestCase):
    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_serial_round_trip(self, _phase):
        # Simulate an ESP32 on a real pseudo-terminal, including boot noise,
        # a corrupt frame, and audio that doesn't end on a block boundary.
        master, slave = os.openpty()
        device = os.fdopen(master, "r+b", buffering=0)
        self.addCleanup(device.close)
        self.addCleanup(os.close, slave)
        with serial.Serial(os.ttyname(slave), 115200, timeout=2) as port:
            def run():
                try:
                    bridge.serve(port, lambda port, turn, pcm: pcm)
                except (serial.SerialException, OSError):
                    pass

            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            import select

            def read(count):
                data = b""
                while len(data) < count:
                    self.assertTrue(select.select([master], [], [], 3)[0], "serial timeout")
                    data += device.read(count - len(data))
                return data

            device.write(b"boot\nSTACKCHAN 1\n")
            self.assertEqual(read(21), b"READY 1\nSTATE 0 IDLE\n")
            device.write(b"REC 7 2 0\nxx")
            self.assertEqual(read(8), b"ERROR 7\n")
            pcm = bytes(range(256)) * 23
            params = f"8 {len(pcm)} {zlib.crc32(pcm)}\n".encode()
            device.write(b"REC " + params + pcm)
            self.assertEqual(read(5 + len(params)), b"PLAY " + params)
            for index in range(0, len(pcm), bridge.CHUNK):
                device.write(f"NEXT 8 {index}\n".encode())
                chunk = pcm[index:index + bridge.CHUNK]
                self.assertEqual(read(len(chunk)), chunk)
            device.close()
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def test_speaker_check_requires_completion(self):
        for status in (b"TEST DONE", b"TEST STOP", b"TEST ERROR", b""):
            with self.subTest(status=status):
                device = Mock()
                device.readline.side_effect = [
                    b"STACKCHAN 1", b"STACKCHAN 1", b"INFO psram=8388608",
                    b"NEXT 0 0", b"E (383) I2S: driver log", status,
                ]
                if status == b"TEST DONE":
                    bridge.speaker_test(device, b"ab")
                else:
                    with self.assertRaises(RuntimeError):
                        bridge.speaker_test(device, b"ab")
                device.write.assert_any_call(b"READY 1\nINFO\n")
                device.write.assert_any_call(b"ab")

    def test_input_bounds(self):
        for n in (-1, 0, 3, 4, bridge.MAX_INPUT + 2):
            with self.assertRaises(ValueError):
                bridge.receive(io.BytesIO(b"ab"), n)

    def test_wrong_block(self):
        with self.assertRaises(ValueError):
            bridge.send_audio(io.BytesIO(), 1, b"ab")

    def test_no_code_or_long_url_read_aloud(self):
        result = bridge.spoken("**你好** [手册](https://abc)\n```py\nsecret\n```")
        self.assertEqual(result, "你好 手册 代码请看终端。")
        self.assertLess(len(bridge.spoken("长" * 500)), 145)

    @patch("shutil.which", return_value="/fake/codex")
    def test_explicit_thread_resume(self, _which):
        thread = "11111111-2222-3333-4444-555555555555"
        calls = []

        def cli(args, **kwargs):
            calls.append(args)
            kwargs["stdin"].seek(0)
            self.assertIn("--dangerously", kwargs["stdin"].read())
            self.assertNotIn("--dangerously", args)
            Path(args[args.index("-o")+1]).write_text("回答")
            proc = Mock(returncode=0, stdout=[
                '{"type":"thread.started","thread_id":"' + thread + '"}',
                '{"type":"item.started","item":{"type":"command_execution"}}',
                '{"type":"item.completed","item":{"type":"file_change"}}',
            ])
            return Mock(__enter__=Mock(return_value=proc), __exit__=Mock(return_value=False))

        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.Popen", cli):
            chat = Codex(Path(tmp))
            for _ in range(2):
                phases = []
                self.assertEqual(chat.ask("--dangerously", progress=phases.append), "回答")
                self.assertEqual(phases, ["RUN", "EDIT", "THINK"])
            chat.reset()
            self.assertIsNone(chat.thread)
        self.assertIn("read-only", calls[0])
        self.assertNotIn("resume", calls[0])
        self.assertEqual(calls[1][-3:], ["resume", thread, "-"])


if __name__ == "__main__":
    unittest.main()
