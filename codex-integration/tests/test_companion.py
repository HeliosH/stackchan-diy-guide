from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import bridge
from alerts import Alerts
from companion import Companion, Options, daily_counts, report
from providers import Settings


class CompanionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "profile" / "companion.json"
        self.agent = Mock()
        self.pet = self.load()

    def load(self, **opts):
        return Companion(Options(enabled=True, **opts), self.path)

    def say(self, text):
        return self.pet.local(text, self.agent)

    def test_explicit_only_and_persists_across_restart(self):
        self.assertIsNone(self.say("我叫小明"))
        self.assertFalse(self.path.exists())
        self.say("小墙，请记住，我叫小明。")
        self.say("记住我喜欢喝咖啡")
        self.say("帮我记住我的项目是小车")
        self.say("记住我的当前任务是测试电机")
        self.say("记住，下周要换电池")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.pet = self.load()
        self.assertEqual(self.pet.data, {"称呼": "小明", "偏好": "喝咖啡", "任务": "测试电机",
                                         "项目": "小车", "备忘": "下周要换电池"})
        self.assertIn("电池", self.say("你记住了什么"))
        self.assertIn("小明", self.say("你还记得我叫什么吗"))
        self.say("以后叫我小张")
        self.say("忘记我的任务")
        self.assertNotIn("小明", self.path.read_text())
        self.assertNotIn("任务", self.load().data)
        self.assertIn("小张", self.say("我叫什么名字"))
        self.agent.reset.assert_called()

    @patch("companion.time.monotonic")
    def test_clear_needs_immediate_unexpired_confirmation_and_preserves_pause(self, tick):
        tick.return_value = 10
        self.say("记住今天下雨")
        self.say("暂停主动问候")
        self.say("忘记所有记忆")
        tick.return_value = 41
        self.say("确认清空记忆")
        self.assertIn("备忘", self.load().data)
        self.say("清空记忆")
        self.say("别删了")
        self.say("确认清空记忆")
        self.assertIn("备忘", self.load().data)
        self.say("删除全部记忆")
        self.say("确认清空记忆")
        self.assertEqual(self.load().data, {"paused": True})
        self.say("恢复主动问候")
        self.assertFalse(self.load().data["paused"])

    def test_failure_does_not_overwrite_or_disclose(self):
        for text in ("记住我的密码是测试", "以后叫我[[test]]", "记住" + "长" * 33, "记住我的令牌"):
            self.assertIn("没有保存", self.say(text))
        self.assertFalse(self.path.exists())
        self.say("记住晴天")
        with patch("companion.os.replace", side_effect=OSError):
            self.assertIn("没能保存", self.say("记住下雨"))
        self.assertEqual(self.pet.data, self.load().data)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.path.write_text("[]")
        with self.assertRaises(ValueError):
            self.load()
        self.assertEqual(self.path.read_text(), "[]")

    def test_local_voice_never_calls_agent_or_external_tts(self):
        asr, remote, local, progress = Mock(), Mock(), Mock(), Mock()
        asr.transcribe.side_effect = ["以后叫我小文", "重新开始对话", "我叫什么名字", "记住我的密码是秘密"]
        for _ in range(4):
            bridge.voice_turn(b"pcm", asr, self.agent, remote, progress, companion=self.pet,
                              background=True, local_tts=local)
        self.agent.ask.assert_not_called()
        remote.synthesize.assert_called_once_with("好的，我们重新聊。")
        self.assertIn("小文", local.synthesize.call_args_list[1].args[0])
        self.assertNotIn("秘密", str(local.synthesize.call_args_list))
        progress.assert_called_with("DONE")

    def test_only_requested_field_is_sent(self):
        self.say("记住我喜欢简短的回答")
        self.say("记住我的项目是智能花盆")
        self.say("记住我的任务是检查传感器")
        self.say("记住私人信息")
        self.assertEqual(self.pet.prompt("你好"), "尽量用一两句话回答。\n你好")
        text = "结合我的项目给我一点建议"
        self.assertIsNone(self.say(text))
        prompt = self.pet.prompt(text)
        self.assertIn("智能花盆", prompt)
        for value in ("私人信息", "检查传感器", "简短的回答"):
            self.assertNotIn(value, prompt)
        self.say("忘记我的项目")
        self.assertIn("请先", self.say(text))

    @patch("companion.daily_counts", return_value=(4, 1))
    def test_quiet_and_summary(self, counts):
        now = datetime(2026, 12, 31, 15)
        self.say("以后叫我小文")
        self.say("记住我的任务是私密任务")
        for hour in (22, 23, 0, 7):
            self.assertIsNone(self.pet.greeting(now.replace(hour=hour), 0))
        counts.assert_not_called()
        phrase, update = self.pet.greeting(now, 0)
        self.assertIn("小文", phrase)
        self.assertIn("完成4项", phrase)
        self.assertNotIn("私密", phrase)
        self.pet.briefed = update
        self.pet.last_greeting = 10
        self.assertIsNone(self.pet.greeting(now, 1809))
        phrase, update = self.pet.greeting(now, 1810)
        self.assertNotIn("完成", phrase)
        self.assertNotIn("私密", phrase)
        self.say("暂停主动问候")
        self.assertIsNone(self.load().greeting(now, 2000))
        self.say("恢复主动问候")
        self.assertIsNone(self.load(quiet_start=14, quiet_end=16).greeting(now, 1))

    @patch("alerts.recent_turns", return_value=[])
    @patch("companion.daily_counts", return_value=(1, 0))
    def test_async_hello_priority_expiration_and_reconnect(self, counts, recent):
        pool = Mock()
        a = Alerts(Mock(synthesize=Mock(return_value=b"ok")), home=self.root, marker=self.root / "marker", companion=self.load(
            quiet_start=0, quiet_end=0), executor=pool)
        pool.submit.return_value = Future()
        a.welcome()
        self.assertIsNone(a.poll())
        a.cancel_welcome()
        self.assertTrue(pool.submit.return_value.cancelled())
        pool.submit.return_value = Future()
        a.welcome()
        future, stamp, update = a.generation
        a.generation = (future, stamp - 6, update)
        future.set_result(b"late")
        self.assertIsNone(a.poll())
        pool.submit.return_value = Future()
        a.welcome()
        pool.submit.return_value.set_result(b"hi")
        a.pending["APPROVE"] = a.generation[1]
        self.assertEqual(a.poll(), "APPROVE")
        a.take("APPROVE")
        self.assertEqual(a.poll(), "HELLO")
        self.assertEqual(a.take("HELLO"), b"hi")
        self.assertEqual(a.companion.briefed[1], (1, 0))
        a.reset()
        a.welcome()
        self.assertIsNone(a.generation)

    @patch("companion.recent_turns")
    def test_daily_report_only_counts_finished_turns_since_midnight(self, turns):
        now = datetime(2026, 12, 31, 17, 15)
        stamp = now.timestamp()
        turns.return_value = [("a", 1, "completed", stamp-1), ("b", 2, "failed", stamp),
                              ("a", 3, "completed", stamp+1)]
        self.assertEqual(daily_counts(now), (1, 1))
        self.assertEqual(turns.call_args.args[1], int(datetime(2026, 12, 31).timestamp()))
        turns.side_effect = sqlite3.Error()
        self.assertIn("暂时", report(daily_counts(now)))

    def test_config_validation(self):
        cfg = self.root / "config.toml"
        self.assertFalse(Settings().companion.enabled)
        for line in ('enabled="yes"', 'interval=1', 'quiet_start=24', 'cooldown_minutes=false'):
            cfg.write_text("[companion]\n" + line)
            with self.assertRaises(ValueError):
                Settings(cfg)
