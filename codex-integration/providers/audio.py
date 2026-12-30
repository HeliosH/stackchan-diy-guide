"""Audio at every provider boundary is raw mono PCM16 LE at 16 kHz."""
import io
import wave

import numpy as np

RATE = 16000
MAX_INPUT = RATE * 2 * 15
MAX_REPLY = RATE * 2 * 45


def encode_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(pcm)
    return buf.getvalue()


def decode_wav(data: bytes) -> bytes:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            rate, channels = wav.getframerate(), wav.getnchannels()
            if wav.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 96000:
                raise ValueError("TTS 需要 8–96 kHz 的单声道或立体声 PCM16 WAV")
            raw = wav.readframes(rate * 45)
    except (wave.Error, EOFError) as exc:
        raise ValueError("TTS 没有返回可读的 WAV") from exc
    samples = np.frombuffer(raw, dtype="<i2").reshape(-1, channels)
    if len(samples) < rate // 5:
        raise ValueError("合成音频过短，请检查音色或服务")
    mono = samples.mean(axis=1)
    if rate != RATE:
        positions = np.arange(0, len(mono), rate / RATE)
        mono = np.interp(positions, np.arange(len(mono)), mono)
    return mono.astype("<i2").tobytes()[:MAX_REPLY]
