"""Fail if any locally configured secret appears outside its intended local file.

Checks the device token, DashScope API key, and Qwen Workspace ID from
backend/.env against all project text files (skipping ignored/runtime dirs and
the intended secret files). Prints only secret names and file paths, never
values. Run from the project or any directory.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env_path = root / "backend" / ".env"
if not env_path.exists():
    print("backend/.env not found; nothing to scan against")
    sys.exit(0)
env_text = env_path.read_text(encoding="utf-8")
values = dict(re.findall(r"^([A-Z0-9_]+)=(.*)$", env_text, re.M))
secret_names = ["MICRODUCK_DEVICE_TOKEN", "DASHSCOPE_API_KEY", "QWEN_WORKSPACE_ID"]
secrets = {name: values.get(name, "").strip() for name in secret_names}
skip_dirs = {".venv", "node_modules", "__pycache__", ".git", "logs", "data", "dist"}
allowed = {
    (root / "backend" / ".env").resolve(),
    (root / "device" / "config" / "config.yaml").resolve(),
    (root / ".env").resolve(),
}
leaks: list[tuple[str, str]] = []
scanned = 0
for path in root.rglob("*"):
    if not path.is_file():
        continue
    if any(part in skip_dirs for part in path.parts):
        continue
    if path.resolve() in allowed:
        continue
    try:
        data = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    scanned += 1
    for name, value in secrets.items():
        if value and value in data:
            leaks.append((name, str(path.relative_to(root))))
print("secrets_checked", [n for n, v in secrets.items() if v], "files_scanned", scanned)
if leaks:
    for name, rel in leaks:
        print("LEAK", name, rel)
    sys.exit(1)
print("files_scanned_ok")
