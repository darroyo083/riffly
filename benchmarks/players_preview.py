"""Build a self-contained listening test for the validated fixed-pan pairs."""
import base64
import json
from pathlib import Path

OUT = Path(".lab/music-precision/players")


def encode(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def build():
    examples = {}
    for gp in sorted(OUT.glob("*.gp")):
        tracks = []
        for path in sorted((OUT/"inputs").glob(f"{gp.stem}-inverse-*.wav")):
            score = json.loads(path.with_suffix(".score.json").read_text())
            tracks.append({"notes": score["notes"], "audio": encode(path)})
        if tracks:
            examples[gp.stem] = {"tracks": tracks, "gp": encode(gp)}
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8-sig")
    (OUT/"comparar.html").write_text(template.replace("/*DATA*/", json.dumps(examples)), encoding="utf-8")


if __name__ == "__main__":
    build()
