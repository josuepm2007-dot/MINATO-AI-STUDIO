from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]

PATHS = {
    "root": ROOT,
    "config": ROOT / "config",
    "data": ROOT / "data",
    "backups": ROOT / "backups",
    "logs": ROOT / "logs",
}

def load_json(name, default=None):
    path = PATHS["config"] / name

    if not path.exists():
        return default if default is not None else {}

    return json.loads(path.read_text(encoding="utf-8"))


def save_json(name, data):
    path = PATHS["config"] / name
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

    path.chmod(0o600)
