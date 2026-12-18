import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = (root / "backend" / ".env").read_text(encoding="utf-8")
cfg = (root / "device" / "config" / "config.yaml").read_text(encoding="utf-8")
tok = re.search(r"^MICRODUCK_DEVICE_TOKEN=(.*)$", env, re.M).group(1).strip()
y = re.search(r"^\s*token:\s*\"?([^\"\s]+)\"?\s*$", cfg, re.M).group(1)
print("token_length", len(tok), "distinct_chars", len(set(tok)), "match", tok == y, "looks_default", tok.lower() in {"changeme", "test", "microduck"})
