"""Replace experiment files atomically, including batch submission intents."""

import json
import os
import tempfile
from pathlib import Path


def write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf-8", errors="backslashreplace", delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            tmp.replace(path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            tmp.unlink(missing_ok=True)


def write_json(path, value):
    write_atomic(path, json.dumps(value, indent=2, allow_nan=False) + "\n")
