import json

import logging

import shutil

import subprocess

import time

from pathlib import Path



from .fingering import finger_notes

from .music import Detection, FingeringSettings, Score, Track, default_fingering

from .providers import MuScriptor, ProviderError, RemoteProviders

from .register import lead_positions

from .tuning import estimate_tuning, tuning_name, suspected_low_pitch



MAX_SECONDS = 600

LOGGER = logging.getLogger(__name__)





class AudioError(Exception):

    pass





def ffmpeg() -> str:

    if path := shutil.which("ffmpeg"):

        return path

    from imageio_ffmpeg import get_ffmpeg_exe

    return get_ffmpeg_exe()





def decode(source: Path, destination: Path, *, trusted_format: bool = False) -> float:

    import soundfile as sf



    input_options = [] if trusted_format else ["-f", source.suffix[1:]]

    try:

        response = subprocess.run(

            [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1",

             "-protocol_whitelist", "file,pipe", *input_options, "-i", str(source),

             "-map", "0:a:0", "-vn", "-t", str(MAX_SECONDS + 1), "-ar", "44100", "-ac", "2",

             "-c:a", "pcm_s16le", "-y", str(destination)],

            capture_output=True, timeout=90,

        )

        if response.returncode:

            raise AudioError("No se pudo leer el audio. Comprueba que sea un MP3 o WAV válido.")

        duration = sf.info(destination).duration

    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:

        raise AudioError("No se pudo preparar el archivo de audio.") from error

    if not 0.25 <= duration <= MAX_SECONDS:

        raise AudioError("Usa una grabación de entre 0,25 segundos y 10 minutos.")

    return duration





def filter_role(events: list[Detection], track: Track) -> list[Detection]:

    if track in ("guitar", "bass"):

        return events

    ordered = sorted(events, key=lambda event: event.start)

    groups: list[list[Detection]] = []

    for event in ordered:

        if not groups or event.start - groups[-1][0].start > 0.065:

            groups.append([])

        groups[-1].append(event)

    if track == "lead":

        return [max(group, key=lambda event: event.pitch) for group in groups]

    return [event for group in groups for event in group

            if len(group) > 1 or event.pitch <= 59]





def notes_for_job(events: list[Detection], job: dict) -> list[Detection]:

    # Local separators provide the complete guitar stem. Use lead/rhythm as

    # fingering modes without deleting attacks based on a guessed role.

    return events if job.get("isolation_model") else filter_role(events, job["track"])





def arrange_score(events: list[Detection], bpm: int, settings: FingeringSettings) -> Score:

    arrangement = finger_notes(events, settings, onset_group=min(0.018, 60 / bpm / 20))

    protected = frozenset(

        (event.start, event.pitch) for event in events

        if any(h and 1 <= h[0] <= len(settings.tuning) and settings.tuning[h[0] - 1] + h[1] == event.pitch

               for h in (event.position_hint, event.eb_hint, event.d_hint))

    )

    notes = lead_positions(arrangement.notes, settings, protected)

    return Score(bpm=bpm, notes=notes, fingering=settings,

                 unplaced_notes=arrangement.unplaced_notes, unplaced_techniques=arrangement.unplaced_techniques,

                 out_of_range_notes=arrangement.out_of_range_notes)





def prepare_playback(folder: Path, source: Path, job: dict) -> tuple[Path, float]:

    import soundfile as sf



    original = folder / "audio.wav"

    if original.is_file():

        return original, sf.info(original).duration

    pending = folder / ".decoded.wav"

    try:

        duration = decode(source, pending)

        if origin := job.get("origin"):

            tolerance = 1 if origin.get("at_end") else 0.1

            if abs(duration - (origin["end"] - origin["start"])) > tolerance:

                raise AudioError("La duración del audio descargado no coincide con el fragmento solicitado.")

        pending.replace(original)

        return original, duration

    finally:

        pending.unlink(missing_ok=True)





def compact_audio(source: Path, destination: Path) -> Path:

    if source.suffix != ".wav" or source.stat().st_size <= 16 * 1024 * 1024:

        return source

    try:

        result = subprocess.run(

            [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1", "-f", "wav", "-i", str(source),

             "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", "192k", "-y", str(destination)],

            capture_output=True, timeout=45,

        )

        return destination if result.returncode == 0 else source

    except (OSError, subprocess.TimeoutExpired):

        return source





def isolate(audio: Path, folder: Path, stem: str, duration: float, progress,

            providers: RemoteProviders) -> tuple[Path | None, str | None]:

    candidates = providers.separators(stem)

    deadline = time.monotonic() + providers.separation_budget

    target = folder / f"{stem}.wav"

    target.unlink(missing_ok=True)

    remote = folder / "remote-stem"

    pending = folder / ".isolated.wav"

    for round_index in range(providers.separation_attempts):

        retryable = []

        for index, provider in enumerate(candidates):

            remaining = deadline - time.monotonic()

            if remaining <= 0:

                break

            budget = min(providers.separation_timeout, remaining / (len(candidates) - index))

            progress("separating", detail=f"{provider.name} · intento {round_index + 1}/{providers.separation_attempts}")

            try:

                provider.separate(audio, stem, remote, timeout=budget)

                if abs(decode(remote, pending, trusted_format=True) - duration) > 0.25:

                    raise AudioError("La pista aislada y el audio original tienen duraciones incompatibles.")

                pending.replace(target)

                return target, provider.name

            except (ProviderError, AudioError) as error:

                LOGGER.warning("Separation failed with %s: %s", provider.name, error)

                if isinstance(error, ProviderError) and error.retryable:

                    retryable.append(provider)

            finally:

                remote.unlink(missing_ok=True)

                pending.unlink(missing_ok=True)

        candidates = tuple(retryable)

        remaining = deadline - time.monotonic()

        if not candidates or round_index + 1 == providers.separation_attempts or remaining <= providers.separation_retry_delay:

            break

        progress("separating", detail="Esperando antes de reintentar la separación…")

        time.sleep(providers.separation_retry_delay)

    return None, None





def transcribe(folder: Path, source: Path, job: dict, progress,

               providers: RemoteProviders | None = None, local_stem=None, local_transcriber=None):

    providers = providers or RemoteProviders.from_env()

    original, duration = prepare_playback(folder, source, job)

    if local_stem is not None:

        progress("decoding", audio_duration=duration)

    compact = folder / "provider-input.mp3"

    warning = isolated_by = None

    try:

        target = None

        stem = "bass" if job["track"] == "bass" else "guitar"

        if local_stem is not None:

            target, isolated_by = local_stem(original, stem, progress)

            saved = folder / f"{stem}.wav"

            saved.unlink(missing_ok=True)

            try:

                saved.hardlink_to(target)

            except OSError:

                shutil.copyfile(target, saved)

            target = saved

            input_audio = target if local_transcriber else compact_audio(target, compact)

        else:

            input_audio = compact_audio(source if source.is_file() else original, compact)

        if job["separate"] and local_stem is None:

            target, isolated_by = isolate(input_audio, folder, stem, duration, progress, providers)

            if target is None:

                warning = "No se pudo aislar el instrumento con los proveedores disponibles. La tablatura usa el audio original."

        transcriber = local_transcriber or ((providers.original_transcription or providers.transcription)

                                            if warning else providers.transcription)

        progress("detecting", detail=transcriber.name, warning=warning)

        transcription_audio = input_audio if local_stem else target or input_audio

        profile, _, review = job.get("profile", "stable").partition("-")

        precision = profile in ("precision", "both")

        multi = profile in ("multi", "both")

        metal = profile == "metal"

        reports = []

        if local_transcriber:

            result = transcriber.transcribe(

                transcription_audio, job["track"], duration, tempo_audio=original,

                **({"precision": True, "review": review} if precision else {"metal": review if review in ("robust", "verified") else True} if metal else {}),

                progress=lambda fraction, detail: progress("detecting", detail=detail, fraction=fraction / 3 if multi else fraction),

            )

            if multi:

                from .spatial import split



                manifest = folder / "parts.json"

                manifest.unlink(missing_ok=True)

                progress("detecting", detail="Buscando posiciones estéreo persistentes", fraction=.33)

                paths = split(transcription_audio)

                parts = []

                for i, path in enumerate(paths):

                    def report(value, detail):

                        progress("detecting", fraction=(i+1+value)/3, detail=f"Guitarra {i+1} · {detail}")



                    take = transcriber.transcribe(path, job["track"], duration, tempo_audio=original,

                                                  precision=precision, review=review, progress=report)

                    reports.append((f"Guitarra {i+1}", take))

                    if not take.notes:

                        break

                    settings = estimate_tuning(take.notes, path, default_fingering(job["track"]),

                                               getattr(take, "grid_vote", 0))

                    draft = arrange_score(take.notes, job["bpm"] or result.bpm or 120, settings)

                    if not draft.notes:

                        break

                    parts.append(draft.model_dump())

                if len(parts) == 2:

                    manifest.write_text(json.dumps(parts))

                    warning = "Dos posiciones estéreo estimadas. Puede haber efectos o varias guitarras en cada pista."

                else:

                    for path in paths:

                        path.unlink(missing_ok=True)

                    warning = "Número de guitarras incierto. Se conserva la tablatura conjunta por falta de separación fiable."

        elif isinstance(transcriber, MuScriptor) and local_stem:

            result = transcriber.transcribe(transcription_audio, job["track"], duration,

                                            progress=lambda fraction: progress("detecting", detail=transcriber.name,

                                                                               fraction=fraction))

        else:

            result = transcriber.transcribe(transcription_audio, job["track"], duration)

        if local_stem is not None and not result.notes:

            raise AudioError("El transcriptor no detectó notas en la pista aislada. Puedes elegir otro modelo y volver a intentarlo.")

        if local_stem is None and target is not None and not result.notes:

            warning = "El modelo no detectó notas en la pista aislada. El borrador usa el audio original."

            transcriber = providers.original_transcription or providers.transcription

            progress("detecting", detail=transcriber.name, warning=warning)

            result = transcriber.transcribe(input_audio, job["track"], duration)

    except ProviderError as error:

        raise AudioError(str(error)) from error

    finally:

        compact.unlink(missing_ok=True)

    label = getattr(result, "model_report", "") or transcriber.name

    for scope, take in [("Mezcla", result), *reports]:

        if take is not result and getattr(take, "model_report", ""):

            label += f" | {scope} · {take.model_report}"

        if message := getattr(take, "coverage_warning", ""):

            warning = " ".join(filter(None, (warning, f"{scope} · {message}")))

    original_notes = getattr(result, "original_notes", None)

    if original_notes:

        removed = len(original_notes) - len(result.notes)

        if profile == "metal":

            message = "El adaptador es experimental. La detección original de Dettato se conserva para regenerar."

        elif review == "balanced":

            change = (f"redujo en {removed} el número de detecciones" if removed > 0 else

                      f"aumentó en {-removed} el número de detecciones" if removed < 0 else

                      "conservó el número de detecciones")

            message = (f"El refinado equilibrado contrastó los ataques y {change}. "

                       "Puedes recuperar los tiempos y notas con «Detección original».")

        else:

            message = (f"El consenso omitió {removed} ataques de la mezcla. Para recuperarlos, regenera la "

                       "digitación con «Detección original».")

        warning = f"{warning} {message}" if warning else message

    settings = default_fingering(job["track"])
    low_pitch = None

    if local_stem is not None and local_transcriber:

        estimated = estimate_tuning(result.notes, transcription_audio, settings, getattr(result, "grid_vote", 0))

        if estimated != settings:

            name = tuning_name(estimated.tuning)

            message = (f"Afinación estimada a partir del audio y las posiciones de guitarra: {name}. "

                       "Puedes cambiarla y regenerar la digitación sin transcribir de nuevo.")

            warning = f"{warning} {message}" if warning else message

            settings = estimated

        low_pitch = suspected_low_pitch(result.notes, transcription_audio, settings)

        if low_pitch is not None:

            note_name = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")[low_pitch % 12] + str(low_pitch // 12 - 1)

            message = (f"Registro grave recurrente ({note_name}) por debajo de la afinación elegida. "

                       "Puede indicar una afinación más baja o fuga de bajo; revisa la afinación manual antes de regenerar.")

            warning = f"{warning} {message}" if warning else message

    progress("arranging", warning=warning)

    score = arrange_score(notes_for_job(result.notes, job), job["bpm"] or result.bpm or 120, settings)
    if low_pitch is not None:
        score = score.model_copy(update={"low_register_pitch": low_pitch})

    return duration, score, warning, original_notes or result.notes, isolated_by, label
