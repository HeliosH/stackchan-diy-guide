"""CoreS3 USB voice companion. Audio on the wire is mono PCM16 LE."""
import argparse
import queue
import select
import time
from concurrent.futures import ThreadPoolExecutor
import re
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import serial
from serial.tools import list_ports

from activity import desktop_phase
from alerts import Alerts
from companion import Companion
from providers import ASR, TTS, Agent, Settings
from providers.local import MacSay
from providers.audio import MAX_INPUT, MAX_REPLY, RATE, encode_wav
from wake import FRAME_BYTES, WakeWord
from wireless import PAIR, Listener, NetworkPort, server_context, validate_pair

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


def wake_cue(tts):
    """Generate once per launch. Trim TTS padding so the mic opens promptly."""
    pcm = tts.synthesize("我在")
    samples = np.frombuffer(pcm, dtype="<i2")
    active = np.flatnonzero(np.abs(samples.astype(np.int32)) > 100)
    if not len(active):
        raise ValueError("唤醒提示音无声")
    clip = samples[max(0, active[0] - RATE // 25):active[-1] + RATE // 12]
    if len(clip) > 2 * RATE:
        raise ValueError("唤醒提示音超过两秒")
    return clip.tobytes()


def send_audio(port, turn, pcm, *, follow=False):
    if not 0 < len(pcm) <= MAX_REPLY or len(pcm) % 2:
        raise ValueError("回复大小不合法")
    flag = " FOLLOW" if follow else ""
    port.write(f"PLAY {turn} {len(pcm)} {zlib.crc32(pcm)}{flag}\n".encode())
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


class VoiceSession:
    """Keep providers across connections. Only the main thread touches USB."""
    def __init__(self, executor, respond, *, cue=b"", follow=False, alerts=None):
        self.executor = executor
        self.respond = respond
        self.pending = None
        self.cue = cue
        self.alerts = alerts
        self.follow = follow
        self.offer_follow = False

    def __call__(self, port, turn, pcm):
        self.offer_follow = False
        if self.pending and not self.pending.done():
            raise RuntimeError("上一轮仍在执行，请稍后重试")
        events = queue.SimpleQueue()
        self.pending = self.executor.submit(self.respond, pcm, events.put)
        phase = "ASR"
        sent = 0
        hold = 0
        while True:
            now = time.monotonic()
            if not sent or now - sent >= 2:
                port.write(f"STATE {turn} {phase}\n".encode())
                sent = now
            # A reset during a slow model call invalidates this turn. Never
            # replay its audio or submit the same task again on reconnect.
            if port.in_waiting and port.readline(100).strip() == b"STACKCHAN 1":
                raise serial.SerialException("设备已重启")
            if self.pending.done() and events.empty() and now >= hold:
                try:
                    result = self.pending.result()
                except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
                    # Voice turns use codex exec and are excluded from the
                    # desktop watcher. Report an agent error in this turn.
                    if (phase in {"THINK", "RUN", "EDIT"} and self.alerts
                            and "FAIL" in self.alerts.audio):
                        port.write(f"STATE {turn} STOP\n".encode())
                        print("语音任务执行失败", flush=True)
                        return self.alerts.audio["FAIL"]
                    raise
                self.offer_follow = self.follow and phase == "DONE"
                return result
            if now < hold:
                time.sleep(0.05)
                continue
            try:
                next_phase = events.get(timeout=0.15)
            except queue.Empty:
                continue
            if next_phase != phase:
                phase, sent = next_phase, 0
                if phase in {"RUN", "EDIT", "DONE"}:
                    hold = time.monotonic() + 0.65


def port_candidates():
    return [d for d in list_ports.comports()
            if d.vid == 0x303A and d.device.startswith("/dev/cu.")]


def select_port(devices, requested, identity):
    if identity:
        matches = [d for d in devices if d.serial_number == identity]
    elif requested:
        matches = [d for d in devices if d.device == requested]
    else:
        matches = devices
    return matches[0] if len(matches) == 1 else None


def connect_loop(requested, respond, wake=None, identity=None, wireless=None):
    waiting = False
    while True:
        try:
            peer = wireless.take() if wireless else None
            if peer:
                waiting = False
                with peer:
                    print("Wi-Fi 已连接，双向 TLS 已验证", flush=True)
                    serve(peer, respond, wake=wake)
                continue
            devices = port_candidates()
            device = select_port(devices, requested, identity)
            if not device:
                if not waiting:
                    print("等待原设备重新连接…" if identity else
                          "等待 CoreS3。多台设备请用 --port 指定串口。", flush=True)
                    waiting = True
            else:
                waiting = False
                print(f"正在连接 {device.device}…", flush=True)
                with serial.Serial(device.device, 115200, timeout=6, write_timeout=5,
                                   exclusive=True) as port:
                    def connected():
                        nonlocal identity, requested
                        identity = device.serial_number
                        requested = device.device

                    serve(port, respond, connected, wake, wireless)
                    continue
        except (serial.SerialException, OSError) as exc:
            print("设备连接中断，正在重试", type(exc).__name__, flush=True)
        time.sleep(.5 if wireless else 1.5)


def serve(port, respond, on_connected=lambda: None, wake=None, wireless=None):
    connected = False
    session = respond if isinstance(respond, VoiceSession) and wake else None
    alerts = respond.alerts if isinstance(respond, VoiceSession) else None
    offered = None
    following = False
    welcoming = False
    pending_cue = None
    if wake:
        wake.reset()
    last_seen = time.monotonic()
    while True:
        if wireless:
            if not wireless.ready.empty():
                return
            if not select.select([port], [], [], .35)[0]:
                if time.monotonic() - last_seen > (55 if connected else 6):
                    raise serial.SerialException("USB 心跳超时")
                continue
        line = port.readline(100).strip()
        if not line:
            # A long recording or playback intentionally pauses idle beacons.
            if (not connected or time.monotonic() - last_seen > 55 or
                    (not isinstance(port, NetworkPort) and
                     not any(d.device == port.port for d in port_candidates()))):
                raise serial.SerialException("未收到设备心跳")
            continue
        last_seen = time.monotonic()
        if line in (b"FOLLOW OPEN", b"FOLLOW CANCEL", b"FOLLOW VOICE", b"FOLLOW TIMEOUT"):
            following = line == b"FOLLOW OPEN"
            print(line.decode("ascii"), flush=True)
            continue
        if line == b"SEEN":
            if connected and alerts and not following:
                alerts.welcome()
            continue
        if line in (b"NOTICE END", b"NOTICE STOP"):
            if not welcoming:
                print(line.decode("ascii"), flush=True)
            welcoming = False
            continue
        if line == b"STACKCHAN 1":
            ready = "READY 1 WAKE" if wake else "READY 1"
            presence = "PRESENCE 1\n" if alerts else ""
            port.write(f"{ready}\nSTATE 0 {desktop_phase()}\n{presence}".encode())
            if not connected:
                print("已连接，可说“小墙”唤醒或按住说话。" if wake else
                      "已连接。按住屏幕说话，松开发送。", flush=True)
                connected = True
                on_connected()
                if alerts:
                    alerts.reset()
            if alerts and not following:
                offered = alerts.poll()
                if offered:
                    port.write(f"NOTICE {offered}\n".encode())
            continue
        if offered and line == f"NOTICE {offered}".encode():
            kind, offered = offered, None
            clip = alerts.take(kind)
            if not clip:
                continue
            if wake:
                wake.reset()
            try:
                send_audio(port, 0, clip)
                welcoming = kind == "HELLO"
                if not welcoming:
                    print("已传输提醒", kind, flush=True)
            except ValueError as exc:
                raise serial.SerialException("提醒传输失败") from exc
            continue
        frame = re.fullmatch(rb"MIC (\d{1,10}) (\d{1,6}) (\d{1,10})", line)
        if frame:
            seq, size, crc = map(int, frame.groups())
            if size != FRAME_BYTES:
                raise serial.SerialException("监听帧长度异常")
            try:
                pcm = receive(port, size)
            except ValueError as exc:
                raise serial.SerialException("监听传输中断") from exc
            if connected and wake and zlib.crc32(pcm) == crc and wake.feed(seq, pcm):
                if alerts:
                    alerts.cancel_welcome()
                pending_cue = seq if session and session.cue else None
                suffix = " CUE" if pending_cue is not None else ""
                port.write(f"LISTEN {seq}{suffix}\n".encode())
                print("已检测到唤醒词", flush=True)
            continue
        # The device drains the mic before requesting playback. Any previous
        # MIC packets have now been consumed, so NEXT cannot race with them.
        if pending_cue is not None and line == f"CUE {pending_cue}".encode():
            pending_cue = None
            try:
                send_audio(port, 0, session.cue)
                print("唤醒提示音已传输", flush=True)
            except ValueError as exc:
                raise serial.SerialException("唤醒提示音传输失败") from exc
            continue
        match = re.fullmatch(rb"REC (\d{1,10}) (\d{1,6}) (\d{1,10})", line)
        if not connected or not match:
            continue
        turn, size, checksum = map(int, match.groups())
        following = False
        offered = None
        pending_cue = None
        if alerts:
            alerts.cancel_welcome()
        if wake:
            wake.reset()
        try:
            pcm = receive(port, size)
            if zlib.crc32(pcm) != checksum:
                raise ValueError("录音校验失败")
            print("已收到录音", flush=True)
            reply = respond(port, turn, pcm)
            send_audio(port, turn, reply, follow=bool(session and session.offer_follow))
            print("回复音频已传输", flush=True)
            last_seen = time.monotonic()
        except serial.SerialException:
            raise
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            print("本轮失败", type(exc).__name__, flush=True)
            print(f"本轮失败：{exc}", file=sys.stderr)
            port.write(f"ERROR {turn}\n".encode())


def find_port():
    devices = [d.device for d in port_candidates()]
    if len(devices) != 1:
        raise RuntimeError("请接入一台 CoreS3，或用 --port 指定串口。"
                           f" 当前候选：{devices}")
    return devices[0]


def answer(text: str, agent: Agent, tts: TTS, progress=None, *, background=False) -> bytes:
    if not background:
        print("你说：", text, flush=True)
    if progress:
        progress("THINK")
        reply = agent.ask(text, progress=progress)
        progress("DONE")
    else:
        reply = agent.ask(text)
    if not background:
        print("回复：", reply, flush=True)
    return tts.synthesize(spoken(reply))


def voice_turn(pcm: bytes, asr: ASR, agent: Agent, tts: TTS, progress=None, *,
               background=False, companion=None, local_tts=None) -> bytes:
    text = asr.transcribe(pcm).strip()
    if text.rstrip("。！？!?.") in ("重新开始对话", "开启新对话"):
        agent.reset()
        if companion:
            companion.clear_until = None
        return tts.synthesize("好的，我们重新聊。")
    if not text:
        return tts.synthesize("没听清，请再说一遍。")
    if companion:
        reply = companion.local(text, agent)
        if reply is not None:
            if progress:
                progress("DONE")
            return (local_tts or tts).synthesize(reply)
        text = companion.prompt(text)
    return answer(text, agent, tts, progress, background=background)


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
    parser.add_argument("--device-id", help="按 USB 序列号绑定设备")
    parser.add_argument("--wake", action="store_true", help="使用本机模型检测“小墙”")
    parser.add_argument("--no-follow-up", action="store_true", help="每轮都需要说唤醒词")
    parser.add_argument("--alerts", action="store_true", help="播报本机 Codex 任务和审批提醒")
    parser.add_argument("--wifi", action="store_true", help="优先使用配对的 Wi-Fi，USB 备用")
    parser.add_argument("--background", action="store_true", help="隐藏对话内容")
    parser.add_argument("--allow-edits", action="store_true")
    opts = parser.parse_args()
    if (opts.wake or opts.wifi) and opts.allow_edits:
        parser.error("唤醒和无线模式不支持 --allow-edits")
    def open_listener():
        if not opts.wifi:
            return None
        try:
            opts.device_id = validate_pair(opts.device_id)
            if opts.check_config:
                server_context(PAIR)
                return None
            listener = Listener()
            print("Wi-Fi 服务已启动，等待配对设备", flush=True)
            return listener
        except (OSError, ValueError) as exc:
            if opts.check_config or not opts.device_id:
                raise
            print("Wi-Fi 服务不可用，仅使用 USB", type(exc).__name__, flush=True)
            return None

    wake = WakeWord() if opts.wake else None
    if opts.echo:
        wireless = open_listener()
        return connect_loop(opts.port, lambda port, turn, pcm: pcm, wake, opts.device_id, wireless)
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
            if wake:
                sample = tts.synthesize("小墙") + bytes(2 * RATE)
                if not any(wake.feed(i, sample[i*FRAME_BYTES:(i+1)*FRAME_BYTES])
                           for i in range(len(sample) // FRAME_BYTES)):
                    raise RuntimeError("未检测到合成的唤醒词")
                print("唤醒词“小墙”检测通过")
            return
        agent = settings.agent(opts.project, opts.allow_edits)
        print(f"Agent · {settings.names['agent']}", flush=True)
        companion = None
        local_tts = None
        if opts.ask is None and (settings.companion.enabled or opts.alerts):
            local_tts = tts if isinstance(tts, MacSay) else MacSay()
        if settings.companion.enabled and opts.ask is None:
            if opts.allow_edits:
                parser.error("长期记忆只支持只读模式")
            try:
                companion = Companion(settings.companion)
            except (ValueError, OSError) as exc:
                raise RuntimeError("无法读取本机记忆，原文件已保留，请检查 companion.json") from exc
            print("本机长期记忆已启用" + ("，按时段主动问候" if opts.alerts else ""), flush=True)
        if opts.check_config:
            open_listener()
            print("配置检查通过，尚未连接服务。")
            return
        if opts.ask is not None:
            opts.out.write_bytes(encode_wav(answer(opts.ask, agent, tts)))
            print(opts.out)
            return

        def respond(pcm, progress):
            return voice_turn(pcm, asr, agent, tts, progress, background=opts.background,
                              companion=companion, local_tts=local_tts)

    with ThreadPoolExecutor(max_workers=1) as executor:
        cue = b""
        if wake:
            try:
                cue = wake_cue(tts)
            except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
                print("提示音生成失败，保留屏幕唤醒提示", flush=True)
        alerts = None
        if opts.alerts:
            alerts = Alerts(local_tts, companion=companion, executor=executor)
        session = VoiceSession(executor, respond, cue=cue, follow=not opts.no_follow_up,
                               alerts=alerts)
        # Don't start accepting TLS before loading models and preparing speech:
        # the board needs a READY response within its five-second lease.
        wireless = open_listener()
        connect_loop(opts.port, session, wake, opts.device_id, wireless)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
