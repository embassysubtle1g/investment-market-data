import os
from pathlib import Path


def load_dotenv_if_present(dotenv_path: Path | None = None) -> None:
    """若工作目錄存在 .env 檔案，載入尚未設定的環境變數（不覆蓋既有 env）。"""

    path = dotenv_path or (Path.cwd() / ".env")
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
