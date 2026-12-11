"""Build an experimental HTDemucs copy with dynamic INT8 for linear layers."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

from onnxruntime.quantization import QuantType, quantize_dynamic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    source = args.source / "htdemucs_6s.onnx"
    target = args.destination / source.name
    if source.resolve() == target.resolve():
        parser.error("Usa un directorio diferente para el modelo experimental.")
    quantize_dynamic(source, target, op_types_to_quantize=["MatMul", "Gemm"], weight_type=QuantType.QInt8)
    copyfile(args.source / "htdemucs_6s.json", args.destination / "htdemucs_6s.json")
    print(json.dumps({"original_bytes": source.stat().st_size, "int8_bytes": target.stat().st_size}))


if __name__ == "__main__":
    main()
