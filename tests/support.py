"""测试辅助：把临时目录放在项目内，兼容只允许写工作区的受控环境。"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEST_TMP_ROOT = PROJECT_ROOT / ".test_tmp"
TEST_TMP_ROOT.mkdir(exist_ok=True)


class LocalTemporaryDirectory:
    """不经过 tempfile 的 Windows 受限 ACL，直接在项目内创建可写临时目录。"""

    def __init__(self) -> None:
        self.name = str(TEST_TMP_ROOT / f"tmp_{uuid.uuid4().hex[:12]}")
        Path(self.name).mkdir()

    def cleanup(self) -> None:
        shutil.rmtree(self.name, ignore_errors=True)

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cleanup()


def local_tempdir() -> LocalTemporaryDirectory:
    return LocalTemporaryDirectory()
