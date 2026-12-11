"""Time real isolation runs and write comparable WAV files and JSON Lines."""

import argparse
import json
import subprocess
from pathlib import Path
from threading import Event, Thread
import time

import psutil

from backend.riffly.isolation_engine import MODELS, load_engine, run_engine


class Resources:
    def __init__(self, gpu):
        self.gpu = gpu
        self.process = psutil.Process()
        self.stop = Event()
        self.ram = self.gpu_used = self.gpu_busy = 0
        self.cpu_start = sum(self.process.cpu_times()[:2])
        self.start = time.perf_counter()
        self.thread = Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            self.ram = max(self.ram, self.process.memory_info().rss)
            if self.gpu:
                try:
                    line = subprocess.check_output(
                        ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                        text=True, timeout=3,
                    ).splitlines()[0]
                    memory, utilisation = (int(value) for value in line.split(","))
                    self.gpu_used = max(self.gpu_used, memory)
                    self.gpu_busy = max(self.gpu_busy, utilisation)
                except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                    pass
            self.stop.wait(0.7)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def summary(self):
        cpu = sum(self.process.cpu_times()[:2]) - self.cpu_start
        seconds = time.perf_counter() - self.start
        return {
            "peak_rss_mib": round(self.ram / 2**20, 1),
            "mean_cpu_cores": round(cpu / seconds, 2),
            "peak_vram_device_mib": self.gpu_used or None,
            "peak_gpu_percent": self.gpu_busy if self.gpu_used else None,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--models-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda", "directml"), default="cpu")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--lengths", nargs="+", default=["15", "30", "60", "330", "full"])
    parser.add_argument("--stems", nargs="+", default=["guitar"])
    args = parser.parse_args()
    start = time.perf_counter()
    engine = load_engine(args.model, args.models_dir, args.device, args.threads)
    load = time.perf_counter() - start
    print(json.dumps({"load": load, "model": args.model, "device": args.device}), flush=True)
    args.output.mkdir(parents=True, exist_ok=True)
    for label in args.lengths:
        seconds = None if label == "full" else int(label)
        directory = args.output / f"{args.model}-{args.device}-{label}"
        with Resources(args.device != "cpu") as resources:
            start = time.perf_counter()
            duration = run_engine(engine, args.source, directory, tuple(args.stems), lambda *_: None,
                                  start=20 if seconds is not None and seconds <= 60 else 0, seconds=seconds)
            processing = time.perf_counter() - start
        result = {
            "model": args.model, "device": args.device, "threads": args.threads,
            "input": args.source.name, "length": label, "audio_seconds": duration,
            "load_seconds": round(load, 3), "processing_seconds": round(processing, 3),
            "weights_bytes": sum((args.models_dir / f).stat().st_size for f in MODELS[args.model].files),
            **resources.summary(),
        }
        line = json.dumps(result)
        print(line, flush=True)
        with (args.output / "results.jsonl").open("a", encoding="utf-8") as file:
            file.write(line + "\n")


if __name__ == "__main__":
    main()
