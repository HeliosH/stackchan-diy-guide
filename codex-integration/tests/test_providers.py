import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import requests

import bridge
from providers import Settings, compatible, local
from providers.audio import RATE, decode_wav, encode_wav


def settings(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.toml"
        path.write_text(source)
        return Settings(path)


def response(body, code=200):
    res = requests.Response()
    res.status_code = code
    res._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    res._content_consumed = True
    return res


class ProviderTests(unittest.TestCase):
    @patch("shutil.which", return_value="/fake/tool")
    def test_no_config_and_template_use_local_defaults(self, _):
        for cfg in (Settings(), Settings(bridge.ROOT / "config.example.toml")):
            self.assertEqual(cfg.names, {"tts": "say", "asr": "paraformer", "agent": "codex"})
            self.assertIsInstance(cfg.tts(), local.MacSay)
            self.assertEqual(cfg.tts().voice, "Tingting")
            self.assertEqual(cfg.tts("Sinji").voice, "Sinji")
            self.assertEqual(cfg.agent().mode, "read-only")
            self.assertEqual(cfg.agent(allow_edits=True).mode, "workspace-write")

    def test_swap_one_role_at_a_time(self):
        for role, cls in [("tts", compatible.Speech), ("asr", compatible.Transcriptions),
                          ("agent", compatible.Chat)]:
            config = f'''[{role}]
provider = "compatible"
[{role}.compatible]
model = "test"
base_url = "http://localhost:1234/v1"
'''
            cfg = settings(config + ('voice = "test"' if role == "tts" else ""))
            self.assertIsInstance(getattr(cfg, role)(), cls)
            self.assertEqual(cfg.names, {**Settings().names, role: "compatible"})

    def test_bad_config_does_not_fall_back(self):
        for source in ('[astr]', '[asr]\nprovider="unknown"', '[tts]\nvoice="a"',
                       '[agent.codex]\nallow_edits=true',
                       '[agent]\nprovider="compatible"',
                       '''[agent]
provider="compatible"
[agent.compatible]
base_url="http://example.org/v1"
model="test"'''):
            with self.subTest(source=source), self.assertRaises(ValueError):
                settings(source).agent()
        with self.assertRaisesRegex(ValueError, "仅适用于 Codex"):
            settings('[agent]\nprovider="compatible"').agent(allow_edits=True)

    @patch.dict(os.environ, {}, clear=True)
    def test_keys_and_sensitive_errors(self):
        cfg = settings('''[tts]
provider="compatible"
[tts.compatible]
base_url="https://example.org/v1"
model="speech"
voice="soft"
api_key_env="TEST_KEY"
''')
        with self.assertRaisesRegex(ValueError, "TEST_KEY"):
            cfg.tts()
        os.environ["TEST_KEY"] = "private-value"
        for code in (302, 401, 503):
            with patch("requests.post", return_value=response(b"private-value", code)) as post:
                with self.assertRaisesRegex(RuntimeError, str(code)) as err:
                    cfg.tts().synthesize("你好")
                self.assertNotIn("private-value", str(err.exception))
                self.assertFalse(post.call_args.kwargs["allow_redirects"])
                self.assertEqual(post.call_args.kwargs["headers"]["Authorization"],
                                 "Bearer private-value")

    @patch("requests.adapters.HTTPAdapter.send")
    def test_compatible_voice_pipeline(self, send):
        cfg = settings("\n".join(
            f'[{role}]\nprovider="compatible"\n[{role}.compatible]\n'
            f'model="test-{role}"\nbase_url="https://{role}.example.org/v1/"\n'
            + ('voice="soft"' if role == "tts" else "")
            for role in ("asr", "agent", "tts")))
        pcm = b"\x01\x00" * RATE
        send.side_effect = [
            response({"text": "你是谁"}),
            response({"choices": [{"message": {"content": "**机器人**"}}]}),
            response(encode_wav(pcm)),
        ]
        out = bridge.voice_turn(pcm, cfg.asr(), cfg.agent(), cfg.tts("bright"))
        self.assertEqual(out, pcm)
        asr, chat, tts = [call.args[0] for call in send.call_args_list]
        self.assertEqual(asr.url, "https://asr.example.org/v1/audio/transcriptions")
        self.assertIn(encode_wav(pcm), asr.body)
        self.assertIn(b"test-asr", asr.body)
        self.assertEqual(chat.url, "https://agent.example.org/v1/chat/completions")
        self.assertEqual(json.loads(chat.body)["messages"][-1]["content"], "你是谁")
        self.assertEqual(tts.url, "https://tts.example.org/v1/audio/speech")
        self.assertEqual(json.loads(tts.body), {"voice": "bright", "model": "test-tts",
                                                "response_format": "wav", "input": "机器人"})

    def test_history_reset_and_errors(self):
        chat = compatible.Chat(model="test", base_url="http://127.0.0.1:3000/v1")
        with patch.object(chat, "post", return_value=b'{"choices":[{"message":{"content":"ok"}}]}') as post:
            for i in range(8):
                self.assertEqual(chat.ask(str(i)), "ok")
            messages = post.call_args.kwargs["json"]["messages"]
            self.assertEqual(len(messages), 14)
            self.assertEqual(messages[-2], {"role": "assistant", "content": "ok"})
            post.return_value = b'{"choices":[]}'
            with self.assertRaises(ValueError):
                chat.ask("invalid")
            self.assertEqual(chat.history[-2]["content"], "7")
            asr, tts = Mock(), Mock()
            asr.transcribe.side_effect = ["开启新对话。", ""]
            bridge.voice_turn(b"", asr, chat, tts)
            self.assertEqual(chat.history, [])
            bridge.voice_turn(b"", asr, chat, tts)
            self.assertEqual(post.call_count, 9)
            tts.synthesize.assert_called_with("没听清，请再说一遍。")

    @patch("bridge.Settings")
    def test_cli_skips_unused_providers(self, settings_class):
        cfg = settings_class.return_value
        cfg.names = Settings().names
        cfg.tts.return_value.synthesize.return_value = b"\0\0" * RATE
        cfg.agent.return_value.ask.return_value = "答复"
        cfg.asr.return_value.transcribe.return_value = "这个项目"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "answer.wav"
            with patch("sys.argv", ["bridge.py", "--ask", "你好", "--out", str(out)]):
                bridge.main()
            self.assertTrue(out.read_bytes().startswith(b"RIFF"))
            cfg.asr.assert_not_called()
            cfg.agent.return_value.ask.assert_called_once_with("你好")
        cfg.reset_mock()
        with patch("sys.argv", ["bridge.py", "--self-test"]):
            bridge.main()
        cfg.agent.assert_not_called()
        cfg.asr.return_value.transcribe.assert_called_once()
        cfg.reset_mock()
        with patch("sys.argv", ["bridge.py", "--check-config"]):
            bridge.main()
        cfg.agent.return_value.ask.assert_not_called()
        cfg.tts.return_value.synthesize.assert_not_called()
        cfg.asr.return_value.transcribe.assert_not_called()

    @patch("bridge.serve")
    @patch("bridge.serial.Serial")
    @patch("bridge.Settings")
    def test_echo_needs_no_providers(self, settings_class, port, serve):
        with patch("sys.argv", ["bridge.py", "--port", "fake", "--echo"]):
            bridge.main()
        settings_class.assert_not_called()
        self.assertEqual(serve.call_args.args[1](b"pcm"), b"pcm")

    def test_audio_format(self):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setparams((2, 2, 24000, 0, "NONE", ""))
            out.writeframes(b"\x04\x00\x02\x00" * 24000)
        self.assertEqual(decode_wav(buf.getvalue()), b"\x03\x00" * RATE)
        with self.assertRaises(ValueError):
            decode_wav(b"not audio")
