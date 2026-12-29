"""Dettato runs in a separate process and releases GPU memory after each job."""



import json

import logging

import os

from pathlib import Path

import subprocess

import sys

from tempfile import TemporaryFile

import time



from .music import Detection

from .providers import ProviderError, Transcription, pitch_range





def run_worker(command, status_path, report, errors, timeout, env=None):

    status_path.unlink(missing_ok=True)

    with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=errors, env=env) as process:

        started = time.monotonic()

        previous = ""

        try:

            while process.poll() is None:

                if time.monotonic() - started > timeout:

                    raise subprocess.TimeoutExpired(command, timeout)

                if status_path.is_file():

                    status = status_path.read_text(encoding="utf-8")

                    if status and status != previous:

                        report(status)

                        previous = status

                time.sleep(.35)

        finally:

            if process.poll() is None:

                process.kill()

    return process.returncode





def model_report(data, review):

    models = ["Dettato"]

    if data.get("used_tabcnn"):

        models.append("TabCNN")

    warning = ""

    if "coverage" in data:

        baseline, count, accepted = data["coverage"]

        sections = data.get("sections") if review == "balanced" else None

        partial = bool(sections and sections["accepted"] and data.get("original_notes"))

        models.append("YourMT3+" if accepted else "YourMT3+ (por secciones)" if partial else "YourMT3+ (descartado)")

        if review in ("medium", "large"):

            models.append(f"MuScriptor {review.title()} (verificación)")

        if partial:

            ratio = f"{count / baseline:.1%}" if baseline else "sin detecciones"

            warning = (f"Cobertura global de YourMT3+ {ratio}, inferior al 70 %. "

                       f"Refinado local en {sections['accepted']} de {sections['total']} secciones de 4 s; "

                       "en el resto se conservó Dettato.")

            models.append("refinado equilibrado local")

        elif not accepted:

            ratio = f"{count / baseline:.1%}" if baseline else "sin detecciones"

            warning = (f"Cobertura insuficiente de YourMT3+ ({count}/{baseline} notas, {ratio}, mínimo 70 %). "

                       "Se mantuvo Dettato." + (" No se aplicó el consenso." if review else ""))

        elif review == "balanced":

            models.append("refinado equilibrado" if data.get("original_notes") else "refinado sin cambios")

        elif review:

            models.append("consenso con recorte" if data.get("original_notes") else "consenso sin cambios")

    if data.get("metal_report") is not None:

        report = data["metal_report"]

        models.append("Verificador metal de ataques (experimental)" if report.get("variant") == "verified" else "Adaptador metal robusto (experimental)" if report.get("variant") == "robust" else f"Adaptador metal v{report.get('version', 1)} (experimental)")

        warning = (f"Adaptador metal: {report['added']} ataques añadidos y {report['removed']} omitidos. "

                   "Puedes recuperar Dettato con «Detección original».")

    elif data.get("metal_error"):

        warning = "El adaptador metal no estuvo disponible; se conservó Dettato."

    return " · ".join(models) + " · local", warning





class LocalDettato:

    def __init__(self, inference_lock, models_dir=None):

        self.lock = inference_lock

        path = models_dir / "tabcnn-gpfx.onnx" if models_dir else None

        self.tabcnn = path if path and path.is_file() else None

        self.models_dir = models_dir

        self.name = "Dettato + TabCNN · local" if self.tabcnn else "Dettato · GPU local"



    @property
    def metal_version(self):
        from .metal_adapter import bundle
        found = bundle(self.models_dir)
        return found[1]['version'] if found else None

    @property
    def metal_ready(self):
        return self.metal_version is not None

    @property
    def metal_robust_ready(self):
        from .metal_adapter import bundle
        return bundle(self.models_dir, "robust") is not None

    @property
    def metal_verified_ready(self):
        from .event_verifier import bundle
        return bundle(self.models_dir) is not None

    def transcribe(self, audio, track, duration, *, tempo_audio=None, progress=None, precision=False, review="", metal=False):

        result_path = audio.parent / ".dettato.json"

        status_path = result_path.with_suffix(".progress")

        status_path.unlink(missing_ok=True)

        command = [sys.executable, "-m", __name__, str(audio), str(tempo_audio or audio), str(result_path), track,

                   str(duration), str(self.tabcnn) if self.tabcnn else ""]

        try:

            with self.lock, TemporaryFile() as errors:

                checking = review in ("medium", "large")

                scale = .42 if checking else .75 if precision or metal else 1



                def stage(status):

                    if progress and status in DETTATO_STAGES:

                        fraction, text = DETTATO_STAGES[status]

                        progress(fraction * scale, text)



                code = run_worker(command, status_path, stage, errors, 600)

                if code:

                    errors.seek(0, 2)

                    errors.seek(max(0, errors.tell() - 3500))

                    logging.getLogger(__name__).error("Dettato failed: %s", errors.read().decode(errors="replace"))

                    raise ProviderError("Falló el transcriptor local Dettato. Revisa CUDA y los pesos instalados.")

                if metal:

                    if progress:

                        progress(.75, "Adaptador metal - contrastando alturas y ataques")

                    env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")

                    try:

                        run = subprocess.run([sys.executable, "-m", "riffly.metal_adapter", str(audio), str(result_path),

                                              str(self.models_dir), metal if metal in ("robust", "verified") else "standard"], stdout=subprocess.DEVNULL, stderr=errors,

                                             env=env, timeout=1200)

                        if run.returncode:

                            raise RuntimeError("Metal adapter worker failed")

                    except (OSError, RuntimeError, subprocess.TimeoutExpired):

                        baseline = json.loads(result_path.read_text(encoding="utf-8"))

                        baseline["metal_error"] = True

                        result_path.write_text(json.dumps(baseline), encoding="utf-8")

                    finally:

                        result_path.with_suffix(".metal.tmp").unlink(missing_ok=True)

                    if progress:

                        progress(.98, "Digitación del resultado")

                if precision:

                    if progress:

                        progress(.42 if checking else .75, "YourMT3+ · contrastando ataques con Dettato y TabCNN")

                    env = dict(os.environ, MT3_CHECKPOINT_DIR="/opt/mt3/checkpoints",

                               PYTHONPATH="/opt/mt3/mt3-infer:/opt/mt3/mt3-deps", HF_HUB_OFFLINE="1")

                    run = subprocess.run([sys.executable, "-m", "riffly.ensemble", str(audio),

                                          str(result_path), str(duration), review], env=env, timeout=1800)

                    if run.returncode:

                        raise ProviderError("Falló YourMT3+ local. Revisa los pesos y las dependencias de CUDA.")

                    if checking:

                        if progress:

                            progress(.6, f"Cargando MuScriptor {review.title()} en la GPU")



                        def update(status):

                            if progress and status.isdigit():

                                percent = min(100, int(status))

                                progress(.65 + .35 * percent / 100, f"MuScriptor {review.title()} · {percent} %")



                        command = [sys.executable, "-m", "riffly.local_muscriptor", str(audio),

                                   str(result_path), str(duration), review, str(self.tabcnn.parent)]

                        env = {k: v for k, v in os.environ.items() if not k.startswith("RIFFLY_")

                               and k not in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")}

                        env.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")

                        if run_worker(command, status_path, update, errors, 3600, env):

                            raise ProviderError("Falló la verificación local de MuScriptor. Comprueba los pesos y CUDA.")

            data = json.loads(result_path.read_text(encoding="utf-8"))

            from .tabcnn import attach_grids

            attach_grids(data)

            original = [Detection.model_validate(row) for row in data.get("original_notes", [])]

            return Transcription([Detection.model_validate(row) for row in data["notes"]], data["bpm"],

                                 original or None, data.get("grid_vote", 0), *model_report(data, review))

        except subprocess.TimeoutExpired as error:

            raise ProviderError("El transcriptor local agotó el tiempo de espera al procesar la pista.") from error

        except (OSError, ValueError, KeyError) as error:

            raise ProviderError("No se pudo leer el resultado del transcriptor local.") from error

        finally:

            result_path.unlink(missing_ok=True)

            status_path.unlink(missing_ok=True)





DETTATO_STAGES = {"loading": (0.02, "Cargando Dettato"), "detecting": (0.10, "Dettato · detectando notas"),

                   "eb_hint": (0.81, "TabCNN · contrastando Mi bemol"),

                   "d_hint": (0.85, "TabCNN · contrastando Re estándar"),

                   "tabcnn": (0.77, "TabCNN · comprobando cuerdas y trastes"),

                   "tempo": (0.88, "Estimando el tempo")}





def main(audio, original, output, track, duration, tabcnn):

    import librosa

    import numpy as np

    import torch

    from dettato import Dettato



    if not torch.cuda.is_available():

        raise RuntimeError("CUDA not available for Dettato")

    torch.set_num_threads(2)

    status = Path(output).with_suffix(".progress")

    status.write_text("loading", encoding="utf-8")

    engine = Dettato.from_pretrained("cuda")

    status.write_text("detecting", encoding="utf-8")

    result = engine.transcribe(audio)

    notes = [{"pitch": int(pitch), "start": float(start), "end": min(duration, float(end))}

             for instrument in result.tracks if not instrument.is_drum

             for start, end, pitch, _ in instrument.notes

             if int(pitch) in pitch_range(track) and 0 <= start < min(end, duration)]

    if len(notes) > 18000:

        raise ValueError("Too many notes")

    tab = []

    grids = {}

    vote = 0

    if tabcnn and track != "bass":

        from .tabcnn import add_position_evidence, grid_vote, tabcnn_notes



        status.write_text("tabcnn", encoding="utf-8")

        tab = tabcnn_notes(audio, tabcnn)

        add_position_evidence(notes, tab)

        for down, field in enumerate(("eb_hint", "d_hint"), 1):

            status.write_text(field, encoding="utf-8")

            grids[field] = tabcnn_notes(audio, tabcnn, down=down)

        vote = grid_vote(notes, [tab, grids["eb_hint"], grids["d_hint"]])

    status.write_text("tempo", encoding="utf-8")

    mix, rate = librosa.load(original, sr=22050, mono=True)

    bpm, _ = librosa.beat.beat_track(y=mix, sr=rate, trim=False)

    tempo = float(np.ravel(bpm)[0])

    Path(output).write_text(json.dumps({"used_tabcnn": bool(tabcnn and track != "bass"), "notes": notes, "tab": tab, "grids": grids, "grid_vote": vote,

                                        "bpm": round(tempo) if 40 <= tempo <= 240 else None}),

                            encoding="utf-8")





if __name__ == "__main__":

    audio, original, output, track, duration, tabcnn = sys.argv[1:]

    main(audio, original, output, track, float(duration), tabcnn)
