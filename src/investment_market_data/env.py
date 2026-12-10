import os
from pathlib import Path


def load_dotenv_if_present(dotenv_path: Path | None = None) -> None:
    """若工作目錄存在 .env 檔案，載入尚未設定的環境變數（不覆蓋既有 env）。"""

    if dotenv_path is not None:
        candidates = [dotenv_path]
    else:
        candidates = [Path.cwd() / ".env", Path.cwd().parent / ".env"]

    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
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
