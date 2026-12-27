"""运行配置。

配置集中在本文件，便于在不改业务代码的情况下切换模型、服务地址和数据目录。
所有配置都可以用环境变量覆盖；命令行参数在 main.py 中做更高优先级的覆盖。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent

DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5:1.5b-instruct"
DEFAULT_TIMEOUT = 60.0
DEFAULT_HISTORY_LIMIT = 10
DEFAULT_MAX_CODE_CHARS = 20000


@dataclass(frozen=True)
class Settings:
    """一次运行所需的全部配置。"""

    host: str
    model: str
    timeout: float
    data_dir: Path
    history_limit: int
    max_code_chars: int

    @property
    def history_dir(self) -> Path:
        return self.data_dir / "history"

    @property
    def model_error_dir(self) -> Path:
        return self.data_dir / "model_errors"

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "Settings":
        env = os.environ if environ is None else environ
        data_dir = Path(env.get("CODECLINIC_DATA_DIR", str(PROJECT_ROOT / "data")))
        return cls(
            host=env.get("CODECLINIC_HOST", env.get("OLLAMA_HOST", DEFAULT_HOST)).rstrip("/"),
            model=env.get("CODECLINIC_MODEL", DEFAULT_MODEL),
            timeout=float(env.get("CODECLINIC_TIMEOUT", str(DEFAULT_TIMEOUT))),
            data_dir=data_dir,
            history_limit=int(env.get("CODECLINIC_HISTORY_LIMIT", str(DEFAULT_HISTORY_LIMIT))),
            max_code_chars=int(env.get("CODECLINIC_MAX_CODE_CHARS", str(DEFAULT_MAX_CODE_CHARS))),
        )


def ensure_data_dirs(settings: Settings) -> None:
    """按需创建 data、data/history 和 data/model_errors。"""

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.history_dir.mkdir(parents=True, exist_ok=True)
    settings.model_error_dir.mkdir(parents=True, exist_ok=True)
