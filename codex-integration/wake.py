"""Local streaming keyword detection. No audio leaves this detector."""
import time
from pathlib import Path

import numpy as np

from providers.audio import RATE

ROOT = Path(__file__).resolve().parent
FRAME_BYTES = RATE // 10 * 2


class WakeWord:
    def __init__(self):
        import sherpa_onnx
        root = ROOT / "models" / "kws"
        paths = {name: str(root / f"{name}-epoch-12-avg-2-chunk-16-left-64.onnx")
                 for name in ("encoder", "decoder", "joiner")}
        paths.update(tokens=str(root / "tokens.txt"), keywords_file=str(ROOT / "xiaoqiang.txt"))
        if not all(Path(p).is_file() for p in paths.values()):
            raise RuntimeError("缺少唤醒模型或词表，请运行 ./setup.sh --wake")
        self.engine = sherpa_onnx.KeywordSpotter(
            **paths, num_threads=1, keywords_score=1.0, keywords_threshold=0.25)
        self.reset()

    def reset(self):
        self.stream = None
        self.next_id = None
        self.last = 0

    def feed(self, seq, pcm):
        now = time.monotonic()
        if self.next_id != seq or now - self.last > 1:
            self.stream = self.engine.create_stream()
        self.next_id = (seq + 1) & 0xffffffff
        self.last = now
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        self.stream.accept_waveform(RATE, samples)
        while self.engine.is_ready(self.stream):
            self.engine.decode_stream(self.stream)
            if self.engine.get_result(self.stream):
                self.reset()
                return True
        return False
