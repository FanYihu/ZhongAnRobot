from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib import request


BACKEND_DIR = Path(__file__).resolve().parents[2]
DOTENV_PATH = BACKEND_DIR / ".env"


def load_dotenv() -> Dict[str, str]:
    if not DOTENV_PATH.exists():
        raise RuntimeError(f"缺少配置文件: {DOTENV_PATH}")

    config: Dict[str, str] = {}
    with DOTENV_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            config[key.strip()] = value.strip().strip('"').strip("'")
    return config


class DeepSeekClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = 60,
    ) -> None:
        config = load_dotenv()
        self.api_key = api_key or config.get("DEEPSEEK_API_KEY")
        self.base_url = (base_url or config.get("DEEPSEEK_BASE_URL") or "").rstrip("/")
        self.model = model or config.get("DEEPSEEK_MODEL")
        self.timeout = timeout

        missing = [
            key
            for key, value in {
                "DEEPSEEK_API_KEY": self.api_key,
                "DEEPSEEK_BASE_URL": self.base_url,
                "DEEPSEEK_MODEL": self.model,
            }.items()
            if not value
        ]
        if missing:
            raise RuntimeError("配置文件缺少: " + ", ".join(missing))

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: str = "auto",
    ) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("DEEPSEEK_API_KEY 未配置")

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        req = request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
