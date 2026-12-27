"""通过本地 HTTP 接口调用 Ollama，只依赖 Python 标准库。"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request


class LLMServiceError(RuntimeError):
    """服务未启动、模型不存在或接口返回错误。"""


class LLMTimeoutError(RuntimeError):
    """请求超过配置的等待时间。"""


class LLMResponseError(RuntimeError):
    """HTTP 成功，但返回的 JSON 不符合约定或内容为空。"""


class LLMClient:
    """最小可用的 Ollama /api/chat 客户端。"""

    def __init__(self, host: str, model: str, timeout: float = 60.0) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = float(timeout)

    @property
    def endpoint(self) -> str:
        return f"{self.host.rstrip('/')}/api/chat"

    def chat(self, messages: list[dict], temperature: float = 0.2) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": 600},
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_bytes = response.read()
        except urllib.error.HTTPError as exc:
            detail = self._http_error_detail(exc)
            if exc.code in (408, 504):
                raise LLMTimeoutError(
                    f"本地模型服务响应超时（HTTP {exc.code}）。可适当增大 CODECLINIC_TIMEOUT。"
                ) from exc
            if exc.code == 404:
                raise LLMServiceError(
                    f"接口或模型不存在：{detail or exc.reason}。请确认模型名并在终端执行 "
                    f"`ollama pull {self.model}`。"
                ) from exc
            raise LLMServiceError(f"本地模型服务返回 HTTP {exc.code}：{detail or exc.reason}") from exc
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (TimeoutError, socket.timeout)):
                raise LLMTimeoutError(
                    f"连接或等待模型回复超过 {self.timeout:g} 秒。请检查模型是否已加载，"
                    "或通过 CODECLINIC_TIMEOUT 增大超时时间。"
                ) from exc
            raise LLMServiceError(
                f"无法连接本地模型服务 {self.host}。请先启动 Ollama，并确认模型 "
                f"{self.model} 已拉取。底层原因：{reason}"
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise LLMTimeoutError(
                f"等待模型回复超过 {self.timeout:g} 秒。可换用更小模型或增大 CODECLINIC_TIMEOUT。"
            ) from exc
        except OSError as exc:
            raise LLMServiceError(f"请求本地模型失败：{exc}") from exc

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LLMResponseError("模型服务的返回不是合法 UTF-8 JSON，无法解析。") from exc
        if not isinstance(data, dict):
            raise LLMResponseError("模型服务返回的 JSON 顶层不是对象。")
        if data.get("error"):
            raise LLMServiceError(f"模型服务报告错误：{data['error']}")

        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError("模型返回了空内容或缺少 message.content 字段。")
        return content.strip()

    @staticmethod
    def _http_error_detail(exc: urllib.error.HTTPError) -> str:
        try:
            body = exc.read().decode("utf-8", errors="replace")
            data = json.loads(body)
            if isinstance(data, dict):
                return str(data.get("error") or body[:240])
            return body[:240]
        except Exception:
            return str(exc.reason)
