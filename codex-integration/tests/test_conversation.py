import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, call, patch
import zlib

import serial

import bridge


class ConversationTest(unittest.TestCase):
    def test_cue_is_trimmed_and_bounded(self):
        tts = Mock()
        tone = b"\x80\x01" * 8000
        tts.synthesize.return_value = bytes(12000) + tone + bytes(32000)
        cue = bridge.wake_cue(tts)
        tts.synthesize.assert_called_once_with("我在")
        self.assertIn(tone, cue)
        self.assertLess(len(cue), 21000)
        for invalid in (bytes(32000), tone * 5):
            tts.synthesize.return_value = invalid
            with self.assertRaises(ValueError):
                bridge.wake_cue(tts)

    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_await_cue_confirmation_and_ignore_queued_frames(self, _phase):
        cue = b"hi"
        port, wake = Mock(), Mock()
        audio = bytes(bridge.FRAME_BYTES)
        port.read.return_value = audio
        wake.feed.side_effect = [True, False]
        frame = f"{len(audio)} {zlib.crc32(audio)}".encode()
        port.readline.side_effect = [
            b"STACKCHAN 1", b"MIC 31 " + frame, b"MIC 32 " + frame,
            b"CUE 30", b"CUE 31", b"NEXT 0 0", b"CUE 31", serial.SerialException()]
        session = bridge.VoiceSession(Mock(), Mock(), cue=cue, follow=True)
        with self.assertRaises(serial.SerialException):
            bridge.serve(port, session, wake=wake)
        self.assertEqual(port.write.call_args_list, [
            call(b"READY 1 WAKE\nSTATE 0 IDLE\n"), call(b"LISTEN 31 CUE\n"),
            call(f"PLAY 0 2 {zlib.crc32(cue)}\n".encode()), call(cue)])
        session.respond.assert_not_called()

    @patch("bridge.desktop_phase", return_value="IDLE")
    def test_follow_only_after_completed_answer_in_wake_mode(self, _phase):
        def answer(pcm, progress):
            if pcm == b"ok":
                progress("DONE")
            return b"hi"

        with ThreadPoolExecutor(max_workers=1) as executor:
            for wake, follow in ((Mock(), True), (Mock(), False), (None, True)):
                session = bridge.VoiceSession(executor, answer, follow=follow)
                port = Mock(in_waiting=0)
                port.read.side_effect = [b"ok", b"??"]
                port.readline.side_effect = [
                    b"STACKCHAN 1", f"REC 1 2 {zlib.crc32(b'ok')}".encode(), b"NEXT 1 0",
                    b"FOLLOW OPEN", b"FOLLOW VOICE",
                    f"REC 2 2 {zlib.crc32(b'??')}".encode(), b"NEXT 2 0", serial.SerialException()]
                with self.assertRaises(serial.SerialException):
                    bridge.serve(port, session, wake=wake)
                plays = [c.args[0] for c in port.write.call_args_list
                         if c.args[0].startswith(b"PLAY ")]
                self.assertEqual(len(plays), 2)
                self.assertEqual(plays[0].endswith(b" FOLLOW\n"), bool(wake and follow))
                self.assertNotIn(b"FOLLOW", plays[1])
