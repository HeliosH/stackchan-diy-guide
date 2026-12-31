"""Read only recent Codex turn metadata and the local permission hook signal."""
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import subprocess
import time

from providers.audio import RATE

MARKER = Path(__file__).resolve().parent / ".cache" / "approval-request"
MESSAGES = {
    "APPROVE": "有一项操作需要审批，请看电脑。",
    "FAIL": "任务执行失败了，请查看电脑上的提示。",
    "DONE": "任务完成啦，可以查看结果了。",
    "HELLO": "嗨，见到你真开心。",
}
TTL = {"APPROVE": 12, "FAIL": 120, "DONE": 120, "HELLO": 4}


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def recent_turns(home, since):
    """Version-specific, optional adapter. Never select chat text or command data."""
    history = (home / "thread_history_1.sqlite").as_uri() + "?mode=ro"
    state = (home / "state_5.sqlite").as_uri() + "?mode=ro"
    db = sqlite3.connect(history, uri=True, timeout=0.025)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("ATTACH DATABASE ? AS meta", (state,))
        return db.execute("""
            SELECT t.thread_id, t.turn_id, t.status, t.completed_at
              FROM thread_turns t JOIN meta.threads s ON t.thread_id = s.id
             WHERE t.completed_at >= ? AND t.status IN ('failed', 'completed')
               AND s.source IN ('vscode', 'cli') AND s.archived = 0
               AND (s.thread_source IS NULL OR s.thread_source = 'user')
               AND (t.root_turn_id IS NULL OR t.root_turn_id = t.turn_id)
        """, (since,)).fetchall()
    finally:
        db.close()


class Alerts:
    def __init__(self, tts, home=None, marker=MARKER, *, companion=None, executor=None):
        self.companion = companion
        self.executor = executor
        self.tts = tts
        self.generation = None
        self.pending = {}
        self.home = home or codex_home()
        self.marker = marker
        self.audio = {}
        for kind, message in MESSAGES.items():
            if companion and kind == "HELLO":
                continue
            try:
                clip = tts.synthesize(message)
                if not 0 < len(clip) <= 16 * RATE or len(clip) % 2:
                    raise ValueError("提醒音频长度无效")
                self.audio[kind] = clip
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                print("无法生成提醒音频", kind, flush=True)
        self.unavailable = False
        self.reset()

    def reset(self):
        # Baseline at each connection, including a service restart.
        self.cancel_welcome()
        self.started = time.time()
        self.seen = set()
        self.pending.clear()
        self.last_approval = self.started
        self.poll(initial=True)

    def poll(self, initial=False):
        now = time.time()
        if self.generation:
            future, stamp, update = self.generation
            if not 0 <= now - stamp <= TTL["HELLO"]:
                self.cancel_welcome()
            elif future.done():
                self.generation = None
                try:
                    clip = future.result()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    clip = None
                if clip and 0 < len(clip) <= 16 * RATE and not len(clip) % 2:
                    self.audio["HELLO"] = clip
                    self.briefing = update
                    self.pending["HELLO"] = stamp
        try:
            stamp = self.marker.stat().st_mtime
            if self.last_approval < stamp <= now:
                self.last_approval = stamp
                self.pending["APPROVE"] = stamp
        except OSError:
            pass
        try:
            rows = recent_turns(self.home, int(max(self.started, now - 120)))
        except (OSError, sqlite3.Error, ValueError):
            if not self.unavailable:
                print("Codex 任务状态暂不可用，保留审批提醒和语音对话", flush=True)
            self.unavailable = True
        else:
            if self.unavailable or initial:
                print("已连接 Codex 任务状态", flush=True)
            self.unavailable = False
            current = set()
            for thread, turn, status, stamp in rows:
                key = (thread, turn)
                current.add(key)
                if not initial and key not in self.seen and stamp <= now:
                    kind = "FAIL" if status == "failed" else "DONE"
                    self.pending[kind] = max(stamp, self.pending.get(kind, 0))
            self.seen = current
        # Coalesce bursts of the same type. Only acknowledge after the board
        # has drained its microphone and requested the corresponding sound.
        self.pending = {k: t for k, t in self.pending.items()
                        if k in self.audio and 0 <= now - t <= TTL[k]}
        return next((kind for kind in MESSAGES if kind in self.pending), None)

    def take(self, kind):
        stamp = self.pending.pop(kind, None)
        if stamp is not None and time.time() - stamp <= TTL[kind]:
            if kind == "HELLO" and self.companion:
                self.companion.last_greeting = time.monotonic()
                if self.briefing:
                    self.companion.briefed = self.briefing
            return self.audio[kind]

    def cancel_welcome(self):
        if self.generation:
            self.generation[0].cancel()
            self.generation = None
        self.briefing = None
        self.pending.pop("HELLO", None)

    def welcome(self):
        if not self.companion:
            self.pending["HELLO"] = time.time()
            return
        if self.generation or "HELLO" in self.pending:
            return
        greeting = self.companion.greeting(datetime.now(), time.monotonic())
        if greeting:
            # Keep draining the microphone during local speech synthesis.
            phrase, update = greeting
            self.generation = self.executor.submit(self.tts.synthesize, phrase), time.time(), update
