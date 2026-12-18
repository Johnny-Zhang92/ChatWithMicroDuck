"""Rotate the local M1 device token without printing it.

Rewrites backend/.env and device/config/config.yaml with a fresh random token.
"""
import re
import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
token = secrets.token_urlsafe(36)
env = root / "backend" / ".env"
cfg = root / "device" / "config" / "config.yaml"

if env.exists():
    text = env.read_text(encoding="utf-8")
    if re.search(r"^MICRODUCK_DEVICE_TOKEN=", text, re.M):
        text = re.sub(r"^MICRODUCK_DEVICE_TOKEN=.*$", f"MICRODUCK_DEVICE_TOKEN={token}", text, flags=re.M)
    else:
        text += f"\nMICRODUCK_DEVICE_TOKEN={token}\n"
else:
    text = f"MICRODUCK_DEVICE_TOKEN={token}\nAI_PROVIDER=mock\n"
env.write_text(text, encoding="utf-8")

if cfg.exists():
    text = cfg.read_text(encoding="utf-8")
    if re.search(r'^\s*token:\s*.*$', text, re.M):
        text = re.sub(r'^(\s*token:\s*).*$', rf'\1"{token}"', text, count=1, flags=re.M)
    else:
        text = text.rstrip() + f'\nauth:\n  token: "{token}"\n'
else:
    text = f'auth:\n  token: "{token}"\n'
cfg.parent.mkdir(parents=True, exist_ok=True)
cfg.write_text(text, encoding="utf-8")
print("token rotated; length", len(token))
