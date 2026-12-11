from dataclasses import dataclass
from typing import NamedTuple

from .harmony import conventional_grip, infer_scale, scale_window
from .music import Detection, FingeringSettings, Note, Technique

Location = tuple[int, int]
LINKS = frozenset({"slide", "legato_slide", "hammer_on", "pull_off"})
ONSET_GROUP = 0.018
RELEASE_TOLERANCE = 0.045


class Weights(NamedTuple):
    movement: float
    stretch: float
    position: float
    open_string: float
    string_change: float
    chords: float
    scale: float


WEIGHTS = {
    "auto": Weights(2.4, 0.67, 0.05, 0.05, 1.12, 1.65, 0.25),
    "beginner": Weights(2.8, 1.08, 0.28, -0.65, 0.64, 1.85, 0.12),
    "authentic": Weights(2.0, 0.60, 0.025, 0.16, 1.18, 2.05, 0.29),
    "solo": Weights(1.8, 0.51, 0.04, 0.52, 1.35, 0.7, 0.43),
    "rhythm": Weights(2.4, 0.76, 0.14, -0.33, 0.65, 2.45, 0.16),
}
# Nominal scale length in cm and maximum simultaneous longitudinal reach.
INSTRUMENTS = {"electric": (64.8, 15.0), "acoustic": (64.5, 14.0), "bass": (86.4, 16.0)}


@dataclass(slots=True)
class State:
    cost: float
    missed: int
    anchor: int
    active: tuple[tuple[int, Location], ...]
    last: tuple[int, Location] | None = None
    group: tuple[Location, ...] = ()
    decision: tuple[int, Location] | None = None
    previous: "State | None" = None


@dataclass(slots=True)
class Arrangement:
    notes: list[Note]
    unplaced_notes: int
    unplaced_techniques: int


def physically_playable(locations: tuple[Location, ...], instrument: str) -> bool:
    if len({string for string, _ in locations}) != len(locations):
        return False
    pressed = [(string, fret) for string, fret in locations if fret]
    if not pressed:
        return True
    bottom = min(fret for _, fret in pressed)
    top = max(fret for _, fret in pressed)
    scale_length, reach = INSTRUMENTS[instrument]
    if scale_length * (2 ** (-bottom / 12) - 2 ** (-top / 12)) > reach:
        return False
    if len(pressed) <= 4:
        return True
    barre = [string for string, fret in pressed if fret == bottom]
    if len(barre) < len(pressed) - 3:
        return False
    # A barre cannot cross a sounding open string.
    return not any(fret == 0 and min(barre) < string < max(barre) for string, fret in locations)


def matching_link(technique: Technique, origin: Location, target: Location | None) -> bool:
    if target is None or origin[0] != target[0]:
        return False
    delta = target[1] - origin[1]
    if technique == "hammer_on":
        return delta > 0
    if technique == "pull_off":
        return delta < 0
    return delta != 0 and origin[1] > 0 and target[1] > 0


def candidate_positions(pitch: int, tuning: tuple[int, ...]) -> tuple[Location, ...]:
    return tuple((string, pitch - open_pitch) for string, open_pitch in enumerate(tuning, 1)
                 if 0 <= pitch - open_pitch <= 24)


def phrases(events: list[Detection]):
    begin = 0
    last_release = 0.0
    for index, event in enumerate(events):
        if index > begin and event.start >= last_release + 0.42:
            yield begin, index
            begin = index
        last_release = max(last_release, event.end)
    if begin < len(events):
        yield begin, len(events)


def finger_notes(events: list[Detection], settings: FingeringSettings, *,
                 beam_width: int = 8, use_harmony: bool = True,
                 onset_group: float = ONSET_GROUP, release_tolerance: float = RELEASE_TOLERANCE,
                 evidence_weight: float = 1.5) -> Arrangement:
    ordered = sorted(events, key=lambda event: (event.start, -event.confidence, event.pitch))
    tuning = settings.tuning
    weights = WEIGHTS[settings.mode]
    song_scale = infer_scale(ordered) if use_harmony else frozenset()
    positions = {pitch: candidate_positions(pitch, tuning) for pitch in {event.pitch for event in ordered}}
    decisions: list[tuple[int, Location]] = []
    for begin, end in phrases(ordered):
        scale = (infer_scale(ordered[begin:end]) or song_scale) if use_harmony else frozenset()
        frontier = [State(0, 0, 2, ())]
        group_start = ordered[begin].start
        for index in range(begin, end):
            event = ordered[index]
            evidence = event.position_hint
            if evidence and (not 1 <= evidence[0] <= len(tuning) or tuning[evidence[0] - 1] + evidence[1] != event.pitch):
                evidence = None
            new_group = event.start - group_start > onset_group
            if new_group:
                group_start = event.start
            end_group = index + 1 == end or ordered[index + 1].start - group_start > onset_group
            states = {}
            for state in frontier:
                ringing = tuple((idx, location) for idx, location in state.active if ordered[idx].end > event.start + 1e-8)
                group = () if new_group else state.group
                skip = State(state.cost + event.confidence * 2, state.missed + 1, state.anchor,
                             ringing, state.last, group, previous=state)
                options = [skip]
                for location in positions[event.pitch]:
                    string, fret = location
                    held = tuple((idx, loc) for idx, loc in ringing
                                 if loc[0] != string or event.start - ordered[idx].start <= onset_group
                                 or ordered[idx].end - event.start > release_tolerance)
                    sounding = tuple(loc for _, loc in held) + (location,)
                    if not physically_playable(sounding, settings.instrument):
                        continue
                    pressed = [value for _, value in sounding if value]
                    anchor = state.anchor
                    if pressed:
                        anchor = min(min(pressed), max(anchor, max(pressed) - 3))
                    span = max(pressed) - min(pressed) if pressed else 0
                    gap = event.start - ordered[state.last[0]].start if state.last else 0.25
                    effort = 1.35 if settings.instrument == "bass" else 1.0
                    movement = effort * weights.movement * abs(anchor - state.anchor) / (1 + 3 * gap)
                    preference = weights.position * (0.65 * fret + 0.35 * anchor)
                    if location == evidence:
                        preference -= evidence_weight
                    if fret == 0:
                        preference += weights.open_string + (1.7 if event.bend else 0)
                    if fret > 12 and settings.instrument == "acoustic":
                        preference += 0.29 * (fret - 12)
                    transition = 0.0
                    if new_group and state.last:
                        last_index, last_location = state.last
                        string_gap = abs(string - last_location[0])
                        transition = weights.string_change * string_gap / (1 + 4 * gap)
                        if gap < 0.6:
                            transition += 2.5 * sum(not matching_link(tech, last_location, location)
                                                   for tech in ordered[last_index].techniques if tech in LINKS)
                    chord = group + (location,)
                    harmony = -weights.scale * scale_window(tuning, scale, anchor)
                    release_cost = 0.9 if len(held) < len(ringing) else 0
                    cost = (state.cost + movement + preference + weights.stretch * max(0, span - 2) ** 2
                            + transition + harmony + release_cost)
                    options.append(State(cost, state.missed, anchor, held + ((index, location),),
                                         (index, location), chord, (index, location), state))
                for option in options:
                    if end_group:
                        grip = tuple(sorted(option.group))
                        if use_harmony and conventional_grip(tuning, grip):
                            option.cost -= weights.chords
                        option.group = ()
                    signature = option.anchor, option.active, option.last, option.group
                    existing = states.get(signature)
                    if existing is None or (option.missed, option.cost) < (existing.missed, existing.cost):
                        states[signature] = option
            frontier = sorted(states.values(), key=lambda state: (state.missed, state.cost))[:beam_width]
        path: list[tuple[int, Location]] = []
        selected = frontier[0]
        while selected is not None:
            if selected.decision is not None:
                path.append(selected.decision)
            selected = selected.previous
        decisions.extend(reversed(path))
    return render_arrangement(ordered, decisions)


def render_arrangement(events: list[Detection], decisions: list[tuple[int, Location]]) -> Arrangement:
    next_on_string = {}
    notes = []
    techniques_in = sum(len(event.techniques) for event in events)
    techniques_out = 0
    for index, location in reversed(decisions):
        event = events[index]
        target = next_on_string.get(location[0])
        target_location = target[1] if target and target[0] - event.end <= 0.6 else None
        techniques = tuple(tech for tech in event.techniques if tech not in LINKS
                           or matching_link(tech, location, target_location))
        end = min(event.end, target[0]) if target else event.end
        notes.append(Note(start=event.start, end=end, string=location[0], fret=location[1],
                          confidence=event.confidence, bend=event.bend, techniques=techniques))
        techniques_out += len(techniques)
        next_on_string[location[0]] = (event.start, location)
    return Arrangement(sorted(notes, key=lambda note: (note.start, note.string)),
                       len(events) - len(notes), techniques_in - techniques_out)
