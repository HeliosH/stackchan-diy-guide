import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import zlib

import serial

from alerts import Alerts
from approval_hook import configure
import bridge
import autostart


class AlertsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.marker = self.home / "space here" / "approval"
        state = sqlite3.connect(self.home / "state_5.sqlite")
        state.executescript("""
            CREATE TABLE threads(id,source,archived,thread_source);
            INSERT INTO threads VALUES('app','vscode',0,'user'),('terminal','cli',0,'user'),
                ('voice','exec',0,'user'),('worker','subagent',0,NULL);
        """)
        state.close()
        self.history = sqlite3.connect(self.home / "thread_history_1.sqlite")
        self.addCleanup(self.history.close)
        self.history.execute("CREATE TABLE thread_turns(thread_id,turn_id,status,completed_at,root_turn_id)")
        self.tts = Mock()
        self.tts.synthesize.return_value = b"ok"

    def event(self, number, status, source="app", root=None):
        self.history.execute("INSERT INTO thread_turns VALUES (?,?,?,?,?)",
                             (source, number, status, int(time.time()), root))
        self.history.commit()

    def test_terminal_status_filter_priority_and_reconnect(self):
        self.event(0, "completed")
        a = Alerts(self.tts, self.home, self.marker)
        self.event(1, "completed", "voice")
        self.event(2, "failed", "worker")
        self.event(3, "interrupted")
        self.event(4, "completed", root=3)
        self.event(5, "inProgress")
        self.assertIsNone(a.poll())
        self.event(6, "completed", "terminal")
        self.event(7, "completed")
        self.event(8, "failed")
        self.assertEqual(a.poll(), "FAIL")
        self.assertEqual(a.poll(), "FAIL")
        self.assertEqual(a.take("FAIL"), b"ok")
        self.assertEqual(a.poll(), "DONE")
        self.assertEqual(a.take("DONE"), b"ok")
        self.assertIsNone(a.poll())
        self.event(9, "completed")
        a.reset()
        self.assertIsNone(a.poll())

    def test_approval_is_notification_only_with_or_without_history(self):
        path = self.home / "hooks.json"
        other = {"hooks": {"PermissionRequest": [{"hooks": []}], "Stop": []}}
        path.write_text(json.dumps(other))
        for _ in range(2):
            configure(path, "install", self.marker)
        entries = json.loads(path.read_text())["hooks"]["PermissionRequest"]
        self.assertEqual(len(entries), 2)
        a = Alerts(self.tts, self.home / "missing", self.marker)
        proc = subprocess.run(entries[-1]["hooks"][0]["command"], shell=True, check=True,
                              input=b'{"tool_input":"private"}', capture_output=True)
        self.assertEqual(proc.stdout, b"")
        self.assertEqual(self.marker.read_bytes(), b"")
        self.assertEqual(a.poll(), "APPROVE")
        self.assertEqual(a.take("APPROVE"), b"ok")
        self.assertIsNone(a.poll())
        configure(path, "uninstall", self.marker)
        self.assertEqual(json.loads(path.read_text()), other)

    def test_stale_messages_expire(self):
        a = Alerts(self.tts, self.home, self.marker)
        a.pending = {"APPROVE": time.time()-13, "DONE": time.time()-121}
        self.assertIsNone(a.poll())

    def test_welcome_expires_and_yields_to_task_notifications(self):
        a = Alerts(self.tts, self.home, self.marker)
        a.welcome()
        self.event(10, "completed")
        self.assertEqual(a.poll(), "DONE")
        self.assertEqual(a.take("DONE"), b"ok")
        self.assertEqual(a.poll(), "HELLO")
        a.pending["HELLO"] -= 5
        self.assertIsNone(a.poll())

    @patch("bridge.desktop_phase", return_value="IDLE")
    @patch("builtins.print")
    def test_presence_greeting_plays_once_without_logging_or_agent(self, log, _phase):
        port = Mock()
        a = Alerts(self.tts, self.home, self.marker)
        session = bridge.VoiceSession(Mock(), Mock(), alerts=a)
        port.readline.side_effect = [
            b"SEEN", b"STACKCHAN 1", b"SEEN", b"STACKCHAN 1",
            b"NOTICE HELLO", b"NEXT 0 0", b"NOTICE END", b"STACKCHAN 1",
            serial.SerialException()]
        with self.assertRaises(serial.SerialException):
            bridge.serve(port, session)
        self.assertEqual([c.args[0] for c in port.write.call_args_list if
                          not c.args[0].startswith(b"READY")],
                         [b"NOTICE HELLO\n", f"PLAY 0 2 {zlib.crc32(b'ok')}\n".encode(), b"ok"])
        session.respond.assert_not_called()
        for token in ("HELLO", "SEEN", "NOTICE END"):
            self.assertNotIn(token, str(log.call_args_list))

    def test_voice_agent_failure_uses_in_turn_message_no_followup(self):
        def fail(pcm, progress):
            progress("THINK")
            raise RuntimeError("private")

        with ThreadPoolExecutor(max_workers=1) as executor:
            port = Mock(in_waiting=0)
            a = Alerts(self.tts, self.home, self.marker)
            session = bridge.VoiceSession(executor, fail, alerts=a, follow=True)
            self.assertEqual(session(port, 42, b"data"), b"ok")
            self.assertFalse(session.offer_follow)
            port.write.assert_called_with(b"STATE 42 STOP\n")
            self.assertIsNone(a.poll())

    @patch("autostart.time.sleep")
    @patch("autostart.subprocess.run")
    def test_reinstall_waits_for_previous_launch_agent(self, run, sleep):
        run.side_effect = [Mock(returncode=5, stderr="Bootstrap failed: 5: Input/output error"),
                           Mock(returncode=0)]
        autostart.bootstrap()
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once()

    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_wait_for_idle_confirmation_and_do_not_request_followup(self, _phase):
        port = Mock()
        alerts = Mock()
        alerts.poll.return_value = "FAIL"
        alerts.take.return_value = b"ok"
        session = bridge.VoiceSession(Mock(), Mock(), alerts=alerts, follow=True)
        port.readline.side_effect = [
            b"FOLLOW OPEN", b"STACKCHAN 1", b"FOLLOW TIMEOUT", b"STACKCHAN 1",
            b"NOTICE DONE", b"NOTICE FAIL", b"NEXT 0 0", b"NOTICE FAIL", b"NOTICE END",
            serial.SerialException()]
        with self.assertRaises(serial.SerialException):
            bridge.serve(port, session)
        alerts.poll.assert_called_once()
        alerts.take.assert_called_once_with("FAIL")
        session.respond.assert_not_called()
        self.assertEqual([c.args[0] for c in port.write.call_args_list], [
            b"READY 1\nSTATE 0 IDLE\nPRESENCE 1\n", b"READY 1\nSTATE 0 IDLE\nPRESENCE 1\n",
            b"NOTICE FAIL\n",
            f"PLAY 0 2 {zlib.crc32(b'ok')}\n".encode(), b"ok"])
