"""CoreS3 USB voice companion. Audio on the wire is mono PCM16 LE."""
import argparse
import re
import subprocess
import sys
import zlib
from pathlib import Path

import serial
from serial.tools import list_ports

from providers import ASR, TTS, Agent, Settings
from providers.audio import MAX_INPUT, MAX_REPLY, RATE, encode_wav

ROOT = Path(__file__).resolve().parent
CHUNK = 2048


def spoken(answer):
    text = re.sub(r"```.*?(?:```|$)", "代码请看终端。", answer, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://[^\s，。！？]+", "链接", text)
    text = re.sub(r"[#*`_>|]", "", text)
    text = " ".join(text.split())
    if len(text) > 140:
        text = text[:125] + "。其余内容请看终端。"
    return text or "请查看终端里的回复。"


def receive(port, size):
    if not 0 < size <= MAX_INPUT or size % 2:
        raise ValueError("录音大小不合法")
    data = port.read(size)
    if len(data) != size:
        raise ValueError("录音传输中断")
    return data


def control_line(port):
    # A queued idle heartbeat or an ESP-IDF log can precede a protocol response.
    for _ in range(8):
        line = port.readline(120).strip()
        if line != b"STACKCHAN 1" and not line.startswith((b"E (", b"W (", b"I (")):
            return line
    raise ValueError("串口没有返回控制消息")


def send_audio(port, turn, pcm):
    if not 0 < len(pcm) <= MAX_REPLY or len(pcm) % 2:
        raise ValueError("回复大小不合法")
    port.write(f"PLAY {turn} {len(pcm)} {zlib.crc32(pcm)}\n".encode())
    # Device requests one block at a time to avoid overflowing its USB RX queue.
    for offset in range(0, len(pcm), CHUNK):
        if control_line(port) != f"NEXT {turn} {offset}".encode():
            raise ValueError(f"设备未确认音频块，偏移 {offset}")
        port.write(pcm[offset:offset + CHUNK])


def speaker_test(port, pcm):
    """Exercise USB playback without recording or invoking the agent."""
    port.reset_input_buffer()
    for _ in range(10):
        line = port.readline(100)
        if not line:
            break
        if line.strip() == b"STACKCHAN 1":
            port.write(b"READY 1\nINFO\n")
            info = control_line(port)
            if not info.startswith(b"INFO "):
                raise RuntimeError("设备未报告硬件信息，请检查固件版本")
            print(info.decode("ascii"), flush=True)
            send_audio(port, 0, pcm)
            port.timeout = len(pcm) / (2 * RATE) + 5
            status = control_line(port)
            if status != b"TEST DONE":
                raise RuntimeError("设备未确认播报完成，请检查串口和扬声器")
            print("设备已完成播放，请确认是否听到测试语音。")
            return
    raise RuntimeError("未收到设备握手，请检查固件和串口")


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


def answer(text: str, agent: Agent, tts: TTS) -> bytes:
    print("你说：", text, flush=True)
    reply = agent.ask(text)
    print("回复：", reply, flush=True)
    return tts.synthesize(spoken(reply))


def voice_turn(pcm: bytes, asr: ASR, agent: Agent, tts: TTS) -> bytes:
    text = asr.transcribe(pcm).strip()
    if text.rstrip("。！？!?.") in ("重新开始对话", "开启新对话"):
        agent.reset()
        return tts.synthesize("好的，我们重新聊。")
    if not text:
        return tts.synthesize("没听清，请再说一遍。")
    return answer(text, agent, tts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--speaker-test", action="store_true", help="通过 CoreS3 播放一句测试语音")
    group.add_argument("--self-test", action="store_true", help="使用选定的 TTS 和 ASR 回测")
    group.add_argument("--check-config", action="store_true", help="初始化并检查配置，不发请求")
    group.add_argument("--ask", help="无需硬件，向 Agent 提问并生成 WAV")
    group.add_argument("--echo", action="store_true", help="设备录音原样回放，不加载服务")
    parser.add_argument("--config", type=Path, help="TOML 服务配置文件")
    parser.add_argument("--out", type=Path, default=ROOT / "reply.wav")
    parser.add_argument("--voice", help="覆盖当前 TTS 的音色")
    parser.add_argument("--project", type=Path, help="Codex 工作目录")
    parser.add_argument("--port")
    parser.add_argument("--allow-edits", action="store_true")
    opts = parser.parse_args()
    if opts.echo:
        respond = lambda pcm: pcm
    else:
        settings = Settings(opts.config)
        tts = settings.tts(opts.voice)
        print(f"TTS · {settings.names['tts']}", flush=True)
        if opts.speaker_test:
            pcm = tts.synthesize("你好，我是你的桌面伙伴。")
            with serial.Serial(opts.port or find_port(), 115200, timeout=5,
                               write_timeout=5, exclusive=True) as port:
                speaker_test(port, pcm)
            return
        if opts.ask is None:
            asr = settings.asr()
            print(f"ASR · {settings.names['asr']}", flush=True)
        if opts.self_test:
            sample = tts.synthesize("你好，请介绍一下这个项目。")
            text = asr.transcribe(sample)
            print(f"合成 {len(sample)/(2*RATE):.2f} 秒，识别结果：{text}")
            if "项目" not in text:
                raise RuntimeError("未能识别测试句中的“项目”")
            return
        agent = settings.agent(opts.project, opts.allow_edits)
        print(f"Agent · {settings.names['agent']}", flush=True)
        if opts.check_config:
            print("配置检查通过，尚未连接服务。")
            return
        if opts.ask is not None:
            opts.out.write_bytes(encode_wav(answer(opts.ask, agent, tts)))
            print(opts.out)
            return

        def respond(pcm):
            return voice_turn(pcm, asr, agent, tts)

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
