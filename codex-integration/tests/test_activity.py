import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock, MagicMock, call

import serial

import activity
import bridge


def usb(path, identity):
    return SimpleNamespace(device=path, serial_number=identity)


class ActivityTests(unittest.TestCase):
    def test_desktop_status_expires_and_excludes_payloads(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(activity, "STATUS", Path(tmp)/"status"):
            self.assertEqual(activity.desktop_phase(), "IDLE")
            for name, tool, expected in [
                ("UserPromptSubmit", None, "THINK"), ("PreToolUse", "Bash", "RUN"),
                ("PreToolUse", "apply_patch", "EDIT"), ("PostToolUse", "Bash", "THINK"),
                ("Stop", None, "DONE"), ("Interrupt", None, "STOP"),
            ]:
                phase = activity.hook_phase({"hook_event_name": name, "tool_name": tool,
                                             "prompt": "do not write this"})
                activity.write_status(phase)
                self.assertEqual(activity.STATUS.read_text(), expected)
                self.assertEqual(activity.desktop_phase(), expected)
                os.utime(activity.STATUS, (1, 1))
                self.assertEqual(activity.desktop_phase(), "IDLE")

    def test_voice_status_and_board_reset(self):
        port = Mock(in_waiting=0)
        def respond(pcm, progress):
            for name in ("THINK", "RUN", "EDIT", "DONE"):
                progress(name)
            return pcm
        with ThreadPoolExecutor(max_workers=1) as executor:
            session = bridge.VoiceSession(executor, respond)
            self.assertEqual(session(port, 31, b"reply"), b"reply")
            self.assertEqual(port.write.call_args_list, [
                call(f"STATE 31 {name}\n".encode())
                for name in ("ASR", "THINK", "RUN", "EDIT", "DONE")])
            port.in_waiting = 1
            port.readline.return_value = b"STACKCHAN 1\n"
            with self.assertRaises(serial.SerialException):
                session(port, 32, b"stale reply")

    @patch("bridge.time.sleep")
    @patch("bridge.port_candidates")
    @patch("bridge.serial.Serial")
    def test_unplug_then_reconnect_same_board_renumbered(self, opens, scan, sleep):
        first, other, moved = usb("A", "123"), usb("A", "456"), usb("B", "123")
        scan.side_effect = [[], [first], [], [other], [other, moved]]
        old, new = MagicMock(), MagicMock()
        opens.side_effect = [old, new]
        old.__enter__.return_value.readline.side_effect = [
            b"STACKCHAN 1\n", serial.SerialException("unplugged")]
        new.__enter__.return_value.readline.side_effect = [b"STACKCHAN 1\n", KeyboardInterrupt()]
        handler = Mock()
        with self.assertRaises(KeyboardInterrupt):
            bridge.connect_loop("A", handler)
        self.assertEqual([c.args[0] for c in opens.call_args_list], ["A", "B"])
        self.assertTrue(old.__exit__.called)
        self.assertTrue(new.__enter__.return_value.write.called)
        handler.assert_not_called()

    def test_ambiguous_boards(self):
        devices = [usb("a", "abc"), usb("b", "def")]
        self.assertIsNone(bridge.select_port(devices, None, None))
        self.assertIsNone(bridge.select_port(devices, "b", "missing"))
        self.assertEqual(bridge.select_port(devices, "a", None), devices[0])
