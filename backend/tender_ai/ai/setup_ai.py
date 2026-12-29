"""One-time download of pinned local sentence encoder files."""

import argparse
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile

from tender_ai.core.config import MODELS_DIR

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
FOLDER = MODELS_DIR / REVISION
FILES = {
    "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    "onnx/model_quint8_avx2.onnx": "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
}


def main():
    """Download missing model files and check their hashes before installation."""
    argparse.ArgumentParser(description="Download and verify the local multilingual model.").parse_args()
    import requests

    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = FOLDER / Path(name).name
        if target.is_file():
            with target.open("rb") as existing:
                if hashlib.file_digest(existing, "sha256").hexdigest() == expected:
                    continue
        print(f"Downloading {name}", flush=True)
        digest = hashlib.sha256()
        with NamedTemporaryFile(dir=FOLDER, delete=False) as output:
            temp = Path(output.name)
        try:
            url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
            with requests.get(url, stream=True, timeout=(15, 120)) as response, temp.open("wb") as stream:
                response.raise_for_status()
                for chunk in response.iter_content(1024 * 1024):
                    digest.update(chunk)
                    stream.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"Checksum failed for {name}")
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    print("Local AI files verified.")
