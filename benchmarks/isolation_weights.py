"""Install and verify weights for Riffly's local isolation models."""

import argparse
import hashlib
import tempfile
from pathlib import Path

import httpx


FILES = (
    ("HRSadeghi/demucs-onnx", "htdemucs_6s.onnx",
     "8bf891f10eb208f6fd945f427c8e348ddddef38069d47b8afb7d4aabc24bc15f"),
    ("HRSadeghi/demucs-onnx", "htdemucs_6s.json",
     "c770b3a2c1583b555f6da293c753547bab5e52d3995432ea50ec72bab510bcb0"),
)
CUDA_FILES = (
    ("becruily/mel-band-roformer-guitar", "becruily_guitar.ckpt",
     "83472bbf125774af5282d2e0b86df89eaf2dd45e8a4ec8d68e820ebf3e42a83c"),
    ("becruily/mel-band-roformer-guitar", "config_guitar_becruily.yaml",
     "b681c3f886251b04b666b3f06e87ce65d7ec610e40b5d75915c01782e5444b0e"),
    ("cstr/tabcnn-onnx", "tabcnn-gpfx.onnx",
     "8d9ce59157bdab37fb4816d32d7f29f3da0cdbf3c7876707c819af4d1f88e6b7"),
)
QUALITY_FILES = (
    ("dshdaaf/separation-models", "bs-roformer-6s.ckpt",
     "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e",
     "6STEMS/6STEMS-BS-Roformer-SW/BS-Rofo-SW-Fixed.ckpt"),
    ("dshdaaf/separation-models", "bs-roformer-6s.yaml",
     "f9fada9f94e5ba2d2e4600196299459294bc5f532b314c209cc156ac63e4329b",
     "6STEMS/6STEMS-BS-Roformer-SW/BS-Rofo-SW-Fixed.yaml"),
)
EXPERIMENTAL_FILES = (
    ("leejsool/dsmuse-models", "becruily_guitar_8s.fp16.onnx",
     "50f97bb31aa93522aa38e121a8f065c9c47d0a837accadb3eb393d8c750303ab"),
)


def digest(path: Path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def download(client: httpx.Client, folder: Path, repository: str, name: str, checksum: str, source: str | None = None):
    destination = folder / name
    if destination.exists() and digest(destination) == checksum:
        return
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        target = Path(temp) / name
        url = f"https://huggingface.co/{repository}/resolve/main/{source or name}"
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with target.open("wb") as file:
                for block in response.iter_bytes(1024 * 1024):
                    file.write(block)
        if digest(target) != checksum:
            raise RuntimeError(f"La huella de {name} no coincide con la versión verificada.")
        target.replace(destination)
        print(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".lab/isolation/models"))
    parser.add_argument("--cuda", action="store_true", help="Incluye Mel-Band RoFormer para uso personal.")
    parser.add_argument("--quality", action="store_true", help="Incluye BS-RoFormer-SW para CUDA (700 MB).")
    parser.add_argument("--experimental", action="store_true", help="Incluye la conversión ONNX de Becruily.")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        files = FILES + (CUDA_FILES if args.cuda else ()) + (QUALITY_FILES if args.quality else ())
        if args.experimental:
            files += EXPERIMENTAL_FILES
        for variant in files:
            download(client, args.directory, *variant)


if __name__ == "__main__":
    main()
