"""Adapters for services implementing OpenAI-style, non-streaming endpoints."""
import json
import os
import re
from urllib.parse import urlsplit

import requests

from .audio import decode_wav, encode_wav


def required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"请设置 {name}")
    return value.strip()


class Endpoint:
    def __init__(self, *, base_url, model, api_key_env=None):
        self.url = required(base_url, "base_url").rstrip("/")
        url = urlsplit(self.url)
        if not url.hostname or url.username is not None or url.query or url.fragment:
            raise ValueError("base_url 应仅包含服务地址及路径，不能带凭据或查询参数")
        if url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise ValueError("仅本机服务可用 HTTP，其他地址请使用 HTTPS")
        self.model = required(model, "model")
        self.headers = {}
        if api_key_env is not None:
            if not isinstance(api_key_env, str) or not re.fullmatch(r"[A-Za-z_]\w*", api_key_env):
                raise ValueError("api_key_env 必须是环境变量名")
            key = os.environ.get(api_key_env, "").strip()
            if not key:
                raise ValueError(f"请设置环境变量 {api_key_env}")
            self.headers["Authorization"] = f"Bearer {key}"

    def post(self, path, timeout, **kwargs):
        # Do not redirect a recording, prompt, or credential to another endpoint.
        try:
            with requests.post(self.url + path, headers=self.headers, timeout=timeout,
                               allow_redirects=False, stream=True, **kwargs) as res:
                if not 200 <= res.status_code < 300:
                    raise RuntimeError(f"{path} 返回 HTTP {res.status_code}")
                data = bytearray()
                for chunk in res.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > 18 * 1024 * 1024:
                        raise RuntimeError(f"{path} 返回内容过大")
                return bytes(data)
        except requests.RequestException:
            raise RuntimeError(f"{path} 连接失败或超时，请检查地址和网络") from None


class Transcriptions(Endpoint):
    def transcribe(self, pcm: bytes) -> str:
        data = self.post("/audio/transcriptions", 20,
                         data={"model": self.model, "response_format": "json"},
                         files={"file": ("voice.wav", encode_wav(pcm), "audio/wav")})
        try:
            text = json.loads(data)["text"]
            if isinstance(text, str):
                return text.strip()
        except (KeyError, ValueError, TypeError):
            pass
        raise ValueError("ASR 响应缺少有效的 text")


class Speech(Endpoint):
    def __init__(self, *, voice, **kwargs):
        super().__init__(**kwargs)
        self.voice = required(voice, "voice")

    def synthesize(self, text: str) -> bytes:
        data = self.post("/audio/speech", 25, json={
            "model": self.model, "input": text, "voice": self.voice, "response_format": "wav",
        })
        return decode_wav(data)


class Chat(Endpoint):
    """Text chat only. No shell, tools, or local project access."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.history = []

    def reset(self) -> None:
        self.history.clear()

    def ask(self, text: str, *, progress=None) -> str:
        system = {"role": "system", "content": "你是桌面机器人。用适合朗读的简短中文回答。"
                  "输入来自语音转写，意图不清时请先确认。你不能访问电脑或执行命令。"}
        user = {"role": "user", "content": text}
        data = self.post("/chat/completions", 120, json={
            "model": self.model, "messages": [system, *self.history, user],
        })
        try:
            reply = json.loads(data)["choices"][0]["message"]["content"]
        except (IndexError, KeyError, TypeError, ValueError):
            raise ValueError("Agent 响应缺少有效的消息") from None
        reply = required(reply, "Agent 回复内容")
        self.history.extend([user, {"role": "assistant", "content": reply}])
        del self.history[:-12]  # Keep the last six successful turns in memory.
        return reply
