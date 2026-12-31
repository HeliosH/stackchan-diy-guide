import io
import unittest
import zlib
from unittest.mock import Mock, patch

import serial

import autostart
import bridge
from wake import FRAME_BYTES, WakeWord


class WakeTest(unittest.TestCase):
    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_only_checked_live_frames_go_to_detector(self, _phase):
        pcm = bytes(FRAME_BYTES)
        crc = zlib.crc32(pcm)
        port, wake, respond = Mock(), Mock(), Mock()
        port.readline.side_effect = [
            f"MIC 1 {FRAME_BYTES} {crc}".encode(),
            b"STACKCHAN 1",
            f"MIC 2 {FRAME_BYTES} 0".encode(),
            f"MIC 3 {FRAME_BYTES} {crc}".encode(),
            f"MIC 4 {FRAME_BYTES} {crc}".encode(),
            serial.SerialException(),
        ]
        port.read.return_value = pcm
        wake.feed.side_effect = [False, True]
        with self.assertRaises(serial.SerialException):
            bridge.serve(port, respond, wake=wake)
        self.assertEqual(port.read.call_count, 4)
        self.assertEqual([c.args[0] for c in wake.feed.call_args_list], [3, 4])
        self.assertEqual([c.args[0] for c in port.write.call_args_list],
                         [b"READY 1 WAKE\nSTATE 0 IDLE\n", b"LISTEN 4\n"])
        respond.assert_not_called()

    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_disabled_discards_stale_audio(self, _phase):
        port, respond = Mock(), Mock()
        port.read.return_value = bytes(FRAME_BYTES)
        port.readline.side_effect = [
            b"STACKCHAN 1", f"MIC 1 {FRAME_BYTES} 0".encode(), serial.SerialException()]
        with self.assertRaises(serial.SerialException):
            bridge.serve(port, respond)
        port.write.assert_called_once_with(b"READY 1\nSTATE 0 IDLE\n")
        respond.assert_not_called()

    def test_bad_length_forces_reconnect(self):
        for line in (b"MIC 1 65536 0", f"MIC 1 {FRAME_BYTES} 0".encode()):
            port = Mock()
            port.readline.return_value = line
            port.read.return_value = b"partial"
            with self.assertRaises(serial.SerialException):
                bridge.serve(port, Mock(), wake=Mock())

    @patch("wake.time.monotonic", side_effect=[0, .1, .2, 3])
    def test_sequence_gap_and_timeout_clear_partial_words(self, _clock):
        wake = WakeWord.__new__(WakeWord)
        wake.engine = Mock()
        wake.engine.is_ready.return_value = False
        wake.reset()
        for seq in (10, 11, 14, 15):
            self.assertFalse(wake.feed(seq, bytes(FRAME_BYTES)))
        self.assertEqual(wake.engine.create_stream.call_count, 3)

    @patch("autostart.shutil.which", return_value="/Example App/bin/codex")
    def test_login_job_pins_device_and_keeps_dialogue_private(self, _which):
        job = autostart.definition("board1", None, bridge.ROOT, True)
        args = job["ProgramArguments"]
        self.assertTrue(job["RunAtLoad"] and job["KeepAlive"])
        self.assertEqual(args[args.index("--device-id")+1], "board1")
        self.assertIn("--wake", args)
        self.assertIn("--background", args)
        self.assertNotIn("--allow-edits", args)
        self.assertEqual(set(job["EnvironmentVariables"]), {"PATH"})
        self.assertIn("/Example App/bin", job["EnvironmentVariables"]["PATH"])
        agent, asr = Mock(), Mock()
        asr.transcribe.return_value = "私密问题"
        agent.ask.return_value = "私密回复"
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            bridge.voice_turn(b"", asr, agent, Mock(), background=True)
        self.assertNotIn("私密", output.getvalue())
