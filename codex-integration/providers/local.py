"""Default Mac providers. Only the Codex CLI needs a network connection."""
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from uuid import UUID

import numpy as np

from .audio import RATE, decode_wav

ROOT = Path(__file__).resolve().parents[1]


class MacSay:
    def __init__(self, voice="Tingting"):
        if not shutil.which("say"):
            raise RuntimeError("找不到 macOS say 命令")
        if not isinstance(voice, str) or not voice.strip():
            raise ValueError("请指定有效的 macOS 音色")
        self.voice = voice

    def synthesize(self, text: str) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.wav"
            # Some macOS voices truncate if the output rate is forced to 16 kHz.
            subprocess.run(["say", "-v", self.voice, "-o", str(path),
                            "--file-format=WAVE", "--data-format=LEI16", "-f", "-"],
                           input=text, text=True, check=True, timeout=25)
            return decode_wav(path.read_bytes())


class Paraformer:
    def __init__(self):
        import sherpa_onnx
        model = ROOT / "models" / "model.int8.onnx"
        tokens = model.with_name("tokens.txt")
        if not model.is_file() or not tokens.is_file():
            raise FileNotFoundError("未找到语音模型，请先运行 ./setup.sh")
        self.model = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(model), tokens=str(tokens), num_threads=3)

    def transcribe(self, pcm: bytes) -> str:
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        if len(samples) < RATE // 3:
            return ""
        samples -= samples.mean()
        peak = np.abs(samples).max()
        if peak < 100 or np.sqrt(np.mean(samples**2)) < 15:
            return ""
        stream = self.model.create_stream()
        stream.accept_waveform(RATE, samples / max(peak * 1.1, 1500))
        self.model.decode_stream(stream)
        return stream.result.text.strip()


class Codex:
    def __init__(self, project, allow_edits=False):
        if not shutil.which("codex"):
            raise RuntimeError("请安装 Codex CLI 并登录")
        self.project = project.resolve(strict=True)
        if not self.project.is_dir():
            raise ValueError("Codex 工作目录必须为文件夹")
        self.mode = "workspace-write" if allow_edits else "read-only"
        print(f"Codex 工作目录 {self.project} · {self.mode}", flush=True)
        self.thread = None

    def reset(self) -> None:
        self.thread = None

    def ask(self, text: str, *, progress=None) -> str:
        prompt = ("你是用户桌上的小机器人。用简短自然的中文回答，适合朗读，尽量在八十字以内。"
                  "输入是语音转写，可能有同音错误，意图不明确时先询问。不要朗读密钥或隐私，"
                  "不要自行发送消息、发布或删除。当前沙箱模式为" + self.mode + "。\n用户说：" + text)
        with tempfile.TemporaryDirectory() as tmp:
            answer = Path(tmp) / "answer.txt"
            args = ["codex", "exec", "--ignore-user-config", "--sandbox", self.mode,
                    "-c", 'approval_policy="never"', "--skip-git-repo-check",
                    "--json", "-o", str(answer)]
            if self.thread:
                args.extend(["resume", self.thread])
            # Read JSONL as it arrives. Separate files keep stdin and stderr
            # from blocking the event stream, even on long tool executions.
            with tempfile.TemporaryFile("w+") as stdin, tempfile.TemporaryFile("w+") as err:
                stdin.write(prompt)
                stdin.seek(0)
                with subprocess.Popen([*args, "-"], cwd=self.project, stdin=stdin,
                                      stdout=subprocess.PIPE, stderr=err, text=True) as proc:
                    timer = threading.Timer(150, proc.kill)
                    timer.start()
                    try:
                        for line in proc.stdout:
                            event = json.loads(line)
                            if event["type"] == "thread.started":
                                self.thread = str(UUID(event["thread_id"]))
                            if progress:
                                report_event(event, progress)
                        proc.wait()
                    except BaseException:
                        proc.kill()
                        raise
                    finally:
                        timer.cancel()
                    if proc.returncode or not answer.exists() or not answer.read_text().strip():
                        err.seek(0)
                        raise RuntimeError("Codex 调用失败，请检查登录、网络或超时。"
                                           + err.read()[-400:])
                return answer.read_text().strip()


def report_event(event, progress):
    """Only send activity names. Never send commands, file paths or model text."""
    kind = event.get("type")
    item = event.get("item", {}).get("type")
    activity = {"command_execution": "RUN", "file_change": "EDIT"}.get(item)
    if activity and kind in ("item.started", "item.completed"):
        progress(activity)
        if kind == "item.completed":
            progress("THINK")
