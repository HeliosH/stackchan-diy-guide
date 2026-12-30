"""CoreS3 USB voice companion for macOS. Audio on the wire is mono PCM16 LE."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
import zlib
from pathlib import Path
from uuid import UUID

import numpy as np
import serial
from serial.tools import list_ports

ROOT = Path(__file__).resolve().parent
RATE = 16000
MAX_INPUT = RATE * 2 * 15
MAX_REPLY = RATE * 2 * 45
CHUNK = 2048


def synthesize(text, voice):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "speech.wav"
        # Use the native rate. Some macOS voices truncate when forced to 16 kHz.
        subprocess.run(["say", "-v", voice, "-o", str(path), "--file-format=WAVE",
                        "--data-format=LEI16", "-f", "-"], input=text, text=True,
                       check=True, timeout=25)
        with wave.open(str(path), "rb") as wav:
            if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                raise ValueError("请选用单声道的系统音色")
            rate = wav.getframerate()
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        if samples.size < rate // 5:
            raise ValueError("合成音频过短，请检查系统音色")
        positions = np.arange(0, len(samples), rate / RATE)
        pcm = np.interp(positions, np.arange(len(samples)), samples).astype("<i2")
        return pcm.tobytes()[:MAX_REPLY]


def spoken(answer):
    text = re.sub(r"```.*?(?:```|$)", "代码请看终端。", answer, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://[^\s，。！？]+", "链接", text)
    text = re.sub(r"[#*`_>|]", "", text)
    text = " ".join(text.split())
    if len(text) > 140:
        text = text[:125] + "。其余内容请看终端。"
    return text or "请查看终端里的回复。"


class Recognizer:
    def __init__(self):
        import sherpa_onnx
        model = ROOT / "models" / "model.int8.onnx"
        tokens = model.with_name("tokens.txt")
        if not model.is_file() or not tokens.is_file():
            raise FileNotFoundError("未找到语音模型，请先运行 ./setup.sh")
        self.model = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(model), tokens=str(tokens), num_threads=3)

    def __call__(self, pcm):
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


class Conversation:
    def __init__(self, project, allow_edits=False):
        self.project = project.resolve(strict=True)
        self.mode = "workspace-write" if allow_edits else "read-only"
        self.thread = None

    def ask(self, text):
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
            result = subprocess.run([*args, "-"], cwd=self.project, input=prompt,
                                    text=True, capture_output=True, timeout=150)
            if result.returncode or not answer.exists() or not answer.read_text().strip():
                raise RuntimeError("Codex 调用失败，请检查 codex login status 和网络。"
                                   + result.stderr[-400:])
            for line in result.stdout.splitlines():
                event = json.loads(line)
                if event.get("type") == "thread.started":
                    self.thread = str(UUID(event["thread_id"]))
            return answer.read_text().strip()


def receive(port, size):
    if not 0 < size <= MAX_INPUT or size % 2:
        raise ValueError("录音大小不合法")
    data = port.read(size)
    if len(data) != size:
        raise ValueError("录音传输中断")
    return data


def send_audio(port, turn, pcm):
    if not 0 < len(pcm) <= MAX_REPLY or len(pcm) % 2:
        raise ValueError("回复大小不合法")
    port.write(f"PLAY {turn} {len(pcm)} {zlib.crc32(pcm)}\n".encode())
    # Device requests one block at a time to avoid overflowing its USB RX queue.
    for offset in range(0, len(pcm), CHUNK):
        if port.readline(80).strip() != f"NEXT {turn} {offset}".encode():
            raise ValueError("设备未确认音频块")
        port.write(pcm[offset:offset + CHUNK])


def serve(port, respond):
    connected = False
    while True:
        line = port.readline(100).strip()
        if line == b"STACKCHAN 1":
            port.write(b"READY 1\n")
            if not connected:
                print("已连接。按住屏幕说话，松开发送。", flush=True)
                connected = True
            continue
        match = re.fullmatch(rb"REC (\d{1,10}) (\d{1,6}) (\d{1,10})", line)
        if not connected or not match:
            continue
        turn, size, checksum = map(int, match.groups())
        try:
            pcm = receive(port, size)
            if zlib.crc32(pcm) != checksum:
                raise ValueError("录音校验失败")
            reply = respond(pcm)
            send_audio(port, turn, reply)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            print(f"本轮失败：{exc}", file=sys.stderr)
            port.write(f"ERROR {turn}\n".encode())


def find_port():
    devices = [d.device for d in list_ports.comports()
               if d.vid == 0x303A and d.device.startswith("/dev/cu.")]
    if len(devices) != 1:
        raise RuntimeError("请接入一台 CoreS3，或用 --port 指定串口。"
                           f" 当前候选：{devices}")
    return devices[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--self-test", action="store_true", help="本地语音合成和识别回测")
    group.add_argument("--ask", help="无需硬件，向 Codex 提问并生成 WAV")
    group.add_argument("--echo", action="store_true", help="设备录音原样回放，不调用 Codex")
    parser.add_argument("--out", type=Path, default=ROOT / "reply.wav")
    parser.add_argument("--voice", default="Tingting")
    parser.add_argument("--project", type=Path, default=ROOT)
    parser.add_argument("--port")
    parser.add_argument("--allow-edits", action="store_true")
    opts = parser.parse_args()
    if opts.self_test:
        sample = synthesize("你好，请介绍一下这个项目。", opts.voice)
        text = Recognizer()(sample)
        print(f"合成 {len(sample)/(2*RATE):.2f} 秒，识别结果：{text}")
        if "项目" not in text:
            raise RuntimeError("未能识别测试句中的“项目”")
        return
    if opts.echo:
        respond = lambda pcm: pcm
    else:
        if not shutil.which("codex"):
            raise RuntimeError("请安装 Codex CLI 并登录")
        chat = Conversation(opts.project, opts.allow_edits)
        print(f"Codex 工作目录 {chat.project} · {chat.mode}", flush=True)

        def answer(text):
            print("你说：", text, flush=True)
            reply = chat.ask(text)
            print("Codex：", reply, flush=True)
            return synthesize(spoken(reply), opts.voice)

        if opts.ask:
            pcm = answer(opts.ask)
            with wave.open(str(opts.out), "wb") as out:
                out.setparams((1, 2, RATE, 0, "NONE", ""))
                out.writeframes(pcm)
            print(opts.out)
            return
        recognize = Recognizer()

        def respond(pcm):
            text = recognize(pcm)
            if text in ("重新开始对话", "开启新对话"):
                chat.thread = None
                return synthesize("好的，我们重新聊。", opts.voice)
            if not text:
                return synthesize("没听清，请再说一遍。", opts.voice)
            return answer(text)

    device = opts.port or find_port()
    print(f"等待 {device} 上的 StackChan 固件…", flush=True)
    with serial.Serial(device, 115200, timeout=6, write_timeout=5, exclusive=True) as port:
        serve(port, respond)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
