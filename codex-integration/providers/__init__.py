"""Provider contracts and allowlisted constructors for the three independent stages."""
import tomllib
from pathlib import Path
from typing import Protocol

from . import compatible, local


class ASR(Protocol):
    def transcribe(self, pcm: bytes) -> str: ...


class TTS(Protocol):
    def synthesize(self, text: str) -> bytes: ...


class Agent(Protocol):
    def ask(self, text: str, *, progress=None) -> str: ...
    def reset(self) -> None: ...


DEFAULTS = {"asr": "paraformer", "tts": "say", "agent": "codex"}
PROVIDERS = {
    "asr": {"paraformer": local.Paraformer, "compatible": compatible.Transcriptions},
    "tts": {"say": local.MacSay, "compatible": compatible.Speech},
    "agent": {"codex": local.Codex, "compatible": compatible.Chat},
}


class Settings:
    """Load only an explicitly chosen file. Never import code named by TOML."""
    def __init__(self, path: Path | None = None):
        config = {} if path is None else tomllib.loads(path.read_text(encoding="utf-8"))
        from companion import Options
        try:
            self.companion = Options(**config.pop("companion", {}))
        except TypeError as exc:
            raise ValueError("请检查 [companion] 的参数") from exc
        unknown = config.keys() - PROVIDERS.keys()
        if unknown:
            raise ValueError(f"未知配置段：{', '.join(sorted(unknown))}")
        self.names = {}
        self.options = {}
        for role, choices in PROVIDERS.items():
            section = config.get(role, {})
            if not isinstance(section, dict):
                raise ValueError(f"请用 [{role}] 配置服务")
            name = section.get("provider", DEFAULTS[role])
            if not isinstance(name, str) or name not in choices:
                raise ValueError(f"{role}.provider 可选 {', '.join(choices)}")
            for key, value in section.items():
                if key != "provider" and (key not in choices or not isinstance(value, dict)):
                    raise ValueError(f"请将 {role} 参数放在 [{role}.{name}] 中")
            self.names[role] = name
            self.options[role] = section.get(name, {})

    def _build(self, role, **overrides):
        name = self.names[role]
        opts = {**self.options[role], **overrides}
        try:
            return PROVIDERS[role][name](**opts)
        except TypeError as exc:
            raise ValueError(f"请检查 [{role}.{name}] 的参数：{exc}") from None
        except (ValueError, RuntimeError) as exc:
            raise ValueError(f"[{role}.{name}] {exc}") from None

    def asr(self) -> ASR:
        return self._build("asr")

    def tts(self, voice=None) -> TTS:
        return self._build("tts", **({"voice": voice} if voice is not None else {}))

    def agent(self, project=None, allow_edits=False) -> Agent:
        if self.names["agent"] == "codex":
            if self.options["agent"]:
                raise ValueError("Codex 目录和写权限仅能通过 --project 和 --allow-edits 指定")
            return self._build("agent", project=project or local.ROOT, allow_edits=allow_edits)
        if project is not None or allow_edits:
            raise ValueError("--project 和 --allow-edits 仅适用于 Codex")
        return self._build("agent")
