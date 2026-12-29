from itertools import product
from statistics import median
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Track = Literal["guitar", "lead", "rhythm", "bass"]
Mode = Literal["auto", "beginner", "authentic", "solo", "rhythm"]
Instrument = Literal["electric", "acoustic", "bass"]
Technique = Literal["slide", "legato_slide", "vibrato", "hammer_on", "pull_off", "palm_mute"]
TUNINGS = {"guitar": (64, 59, 55, 50, 45, 40), "bass": (43, 38, 33, 28)}


def tuning_for(track: Track) -> tuple[int, ...]:
    return TUNINGS["bass" if track == "bass" else "guitar"]


class FingeringSettings(BaseModel):
    mode: Mode = "auto"
    instrument: Instrument
    tuning: tuple[int, ...]

    @model_validator(mode="after")
    def playable_tuning(self):
        size = len(self.tuning)
        bass = self.instrument == "bass"
        if (bass and not 4 <= size <= 6) or (not bass and size != 6):
            raise ValueError("La afinación no coincide con el número de cuerdas del instrumento.")
        if any(not (16 if bass else 24) <= pitch <= 76 for pitch in self.tuning):
            raise ValueError("Hay notas al aire fuera del registro permitido.")
        return self


def default_fingering(track: Track) -> FingeringSettings:
    instrument = "bass" if track == "bass" else "electric"
    mode = {"lead": "solo", "rhythm": "rhythm"}.get(track, "auto")
    return FingeringSettings(mode=mode, instrument=instrument, tuning=tuning_for(track))


class EventTiming(BaseModel):
    start: float = Field(ge=0, le=600)
    end: float = Field(gt=0, le=600)
    bend: int = Field(default=0, ge=0, le=4, description="Peak bend in semitones")
    confidence: float = Field(default=1, ge=0, le=1)
    techniques: tuple[Technique, ...] = ()

    @model_validator(mode="after")
    def positive_duration(self):
        if self.end <= self.start:
            raise ValueError("La nota debe terminar después de empezar.")
        return self


class Note(EventTiming):
    string: int = Field(ge=1, le=6)
    fret: int = Field(ge=0, le=24)


class Score(BaseModel):
    bpm: int = Field(ge=40, le=240)
    notes: list[Note] = Field(max_length=18000)
    fingering: FingeringSettings | None = None
    unplaced_notes: int = Field(default=0, ge=0)
    unplaced_techniques: int = Field(default=0, ge=0)
    out_of_range_notes: int | None = Field(default=None, ge=0)
    low_register_pitch: int | None = Field(default=None, ge=24, le=76)


class Detection(EventTiming):
    pitch: int = Field(ge=0, le=127)
    position_hint: tuple[int, int] | None = None
    eb_hint: tuple[int, int] | None = None
    d_hint: tuple[int, int] | None = None


def allocate_frets(events: list[Detection], tuning: tuple[int, ...]) -> list[Note]:
    """Choose one playable voicing per onset, favoring a stable hand position."""
    groups: list[list[Detection]] = []
    for event in sorted(events, key=lambda event: event.start):
        if not groups or event.start - groups[-1][0].start > 0.045:
            groups.append([])
        groups[-1].append(event)

    position = 3.0
    sounding: dict[int, Note] = {}
    notes: list[Note] = []
    for group in groups:
        strongest: dict[int, Detection] = {}
        for event in sorted(group, key=lambda event: -event.confidence):
            strongest.setdefault(event.pitch, event)
        candidates = [
            (event, [(string, event.pitch - pitch) for string, pitch in enumerate(tuning, 1)
                     if 0 <= event.pitch - pitch <= 24])
            for event in list(strongest.values())[:len(tuning)]
        ]
        best_cost = float("inf")
        best_voicing = []
        for choice in product(*[[None, *locations] for _, locations in candidates]):
            placed = [location for location in choice if location is not None]
            strings = [string for string, _ in placed]
            if len(set(strings)) != len(strings):
                continue
            frets = [fret for _, fret in placed if fret]
            new_position = median(frets) if frets else position
            span = max(frets) - min(frets) if len(frets) > 1 else 0
            cost = (
                sum(10 + 15 * event.confidence for (event, _), location in zip(candidates, choice)
                    if location is None)
                + abs(position - new_position) * 0.5
                + sum(frets) * 0.18
                + max(0, span - 3) ** 2 * 1.6
                + sum(4 for string in strings if string in sounding
                      and sounding[string].end > group[0].start + 0.05)
            )
            if cost < best_cost:
                best_cost, best_voicing, best_position = cost, choice, new_position
        if not best_voicing:
            continue
        position = best_position
        for (event, _), location in zip(candidates, best_voicing):
            if location is None:
                continue
            string, fret = location
            previous = sounding.get(string)
            if previous and previous.end > event.start:
                previous.end = max(previous.start + 0.001, event.start)
            note = Note(start=event.start, end=event.end, string=string, fret=fret,
                        confidence=event.confidence, bend=event.bend)
            sounding[string] = note
            notes.append(note)
    return sorted(notes, key=lambda note: (note.start, note.string))
