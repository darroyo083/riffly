from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from .harmony import conventional_grip, infer_scale, scale_window
from .music import Detection, FingeringSettings, Note, Technique, tuning_for
from .tuning import open_pedals

Location = tuple[int, int]
LINKS = frozenset({"slide", "legato_slide", "hammer_on", "pull_off"})
ONSET_GROUP = 0.018
RELEASE_TOLERANCE = 0.060
POSITION_EVIDENCE_WEIGHT = 4.0
POLYPHONIC_EVIDENCE_WEIGHT = 1.5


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
    released: tuple[int, ...] = ()


@dataclass(slots=True)
class Arrangement:
    notes: list[Note]
    unplaced_notes: int
    unplaced_techniques: int
    out_of_range_notes: int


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


def release_tails(events: list[Detection], held: tuple[tuple[int, Location], ...],
                  location: Location, start: float, onset_group: float, tolerance: float, instrument: str):
    """Release near-end fretted notes only when an incoming attack needs the fingers."""
    eligible = [(index, loc) for index, loc in held
                if loc[1] and loc[0] != location[0]
                and start - events[index].start > onset_group
                and events[index].end - start <= min(tolerance, start - events[index].start)]
    for count in range(1, len(eligible) + 1):
        for released in combinations(eligible, count):
            remaining = tuple(note for note in held if note not in released)
            if physically_playable(tuple(loc for _, loc in remaining) + (location,), instrument):
                yield remaining, tuple(index for index, _ in released)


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


def repeated_position(events: list[Detection], index: int, begin: int, end: int,
                      candidates: tuple[Location, ...]) -> Location | None:
    """Use only original observations within this phrase, never inferred hints."""
    event = events[index]
    if event.position_hint or event.techniques or event.bend:
        return None
    observed = None
    last_vote = None
    votes = 0
    for other in events[max(begin, index - 24):min(end, index + 25)]:
        if other.pitch != event.pitch or not .04 <= abs(other.start - event.start) < 3:
            continue
        hint = other.position_hint
        if not hint or hint not in candidates or other.techniques or other.bend:
            continue
        if observed and hint != observed:
            return None
        observed = hint
        if last_vote is None or other.start - last_vote >= .04:
            votes += 1
            last_vote = other.start
    return observed if votes >= 2 else None


def repeat_cost(previous: Detection, current: Detection, gap: float) -> float:
    if (previous.pitch != current.pitch or not .025 < gap < .22 or previous.techniques
            or current.techniques or previous.bend or current.bend):
        return 0.
    if previous.position_hint and current.position_hint and previous.position_hint != current.position_hint:
        return 0.
    return 2 * min(1., (.22 - gap) / .10)


def release_repeats(ordered: list[Detection]) -> list[Detection]:
    """Release short residual tails at an isolated reattack, keeping both onsets."""
    result = ordered.copy()
    for i, first in enumerate(ordered[:-1]):
        second = ordered[i+1]
        if first.pitch != second.pitch or not .04 < second.start - first.start < .20:
            continue
        if not 0 < first.end - second.start <= .16 or first.end > second.end + .03:
            continue
        if first.bend or second.bend or first.techniques or second.techniques:
            continue
        if first.position_hint and second.position_hint and first.position_hint != second.position_hint:
            continue
        if ((i and first.start - ordered[i-1].start < .04)
                or (i+2 < len(ordered) and ordered[i+2].start - second.start < .04)):
            continue
        result[i] = first.model_copy(update={"end": second.start})
    return result


def finger_notes(events: list[Detection], settings: FingeringSettings, *,
                 beam_width: int = 8, use_harmony: bool = True,
                 onset_group: float = ONSET_GROUP, release_tolerance: float = RELEASE_TOLERANCE,
                 evidence_weight: float = POSITION_EVIDENCE_WEIGHT) -> Arrangement:
    ordered = sorted(events, key=lambda event: (event.start, -event.confidence, event.pitch))
    tuning = settings.tuning
    for down, field in enumerate(("eb_hint", "d_hint"), 1):
        if tuning == tuple(p - down for p in tuning_for("guitar")):
            ordered = [n.model_copy(update={"position_hint": getattr(n, field)})
                       if getattr(n, field) or (n.position_hint and n.position_hint not in
                                                candidate_positions(n.pitch, tuning)) else n for n in ordered]
            break
    prefer_repeats = settings.instrument != "bass" and settings.mode in ("auto", "solo")
    if prefer_repeats:
        ordered = release_repeats(ordered)
    weights = WEIGHTS[settings.mode]
    pedals, reserved = (open_pedals(ordered, tuning) if settings.instrument != "bass"
                        and settings.mode in ("auto", "solo") else (set(), {}))
    song_scale = infer_scale(ordered) if use_harmony else frozenset()
    positions = {pitch: candidate_positions(pitch, tuning) for pitch in {event.pitch for event in ordered}}
    decisions: list[tuple[int, Location, tuple[int, ...]]] = []
    for begin, end in phrases(ordered):
        scale = (infer_scale(ordered[begin:end]) or song_scale) if use_harmony else frozenset()
        frontier = [State(0, 0, 2, ())]
        group_start = ordered[begin].start
        previous_end = 0.0
        for index in range(begin, end):
            event = ordered[index]
            polyphonic = previous_end > event.start + 1e-8 or (
                index + 1 < end and ordered[index + 1].start < event.end - 1e-8
            )
            previous_end = max(previous_end, event.end)
            hint_weight = min(evidence_weight, POLYPHONIC_EVIDENCE_WEIGHT) if polyphonic else evidence_weight
            evidence = event.position_hint
            if (not evidence and index not in pedals and settings.instrument != "bass"
                    and settings.mode in ("auto", "solo")):
                evidence = repeated_position(ordered, index, begin, end, positions[event.pitch])
                hint_weight = min(1.0, hint_weight)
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
                                 or ordered[idx].end - event.start > min(release_tolerance,
                                                                         event.start - ordered[idx].start))
                    sounding = tuple(loc for _, loc in held) + (location,)
                    released = ()
                    if not physically_playable(sounding, settings.instrument):
                        alternatives = release_tails(ordered, held, location, event.start, onset_group,
                                                     release_tolerance, settings.instrument)
                        alternative = min(alternatives, default=None, key=lambda option: (
                            len(option[1]), sum(ordered[idx].end - event.start for idx in option[1])))
                        if alternative is None:
                            continue
                        held, released = alternative
                        sounding = tuple(loc for _, loc in held) + (location,)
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
                        preference -= hint_weight
                    if fret == 0:
                        preference += weights.open_string + (1.7 if event.bend else 0)
                        if index in pedals:
                            preference -= 3
                    elif reserved.get(index) == string:
                        preference += 2.5
                    if fret > 12 and settings.instrument == "acoustic":
                        preference += 0.29 * (fret - 12)
                    transition = 0.0
                    if new_group and state.last:
                        last_index, last_location = state.last
                        string_gap = abs(string - last_location[0])
                        transition = weights.string_change * string_gap / (1 + 4 * gap)
                        if prefer_repeats and string_gap:
                            transition += repeat_cost(ordered[last_index], event, gap)
                        if gap < 0.6:
                            transition += 2.5 * sum(not matching_link(tech, last_location, location)
                                                   for tech in ordered[last_index].techniques if tech in LINKS)
                    chord = group + (location,)
                    harmony = -weights.scale * scale_window(tuning, scale, anchor)
                    release_cost = 0.9 * (len(ringing) - len(held))
                    cost = (state.cost + movement + preference + weights.stretch * max(0, span - 2) ** 2
                            + transition + harmony + release_cost)
                    options.append(State(cost, state.missed, anchor, held + ((index, location),),
                                         (index, location), chord, (index, location), state, released))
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
        path: list[tuple[int, Location, tuple[int, ...]]] = []
        selected = frontier[0]
        while selected is not None:
            if selected.decision is not None:
                path.append((*selected.decision, selected.released))
            selected = selected.previous
        decisions.extend(reversed(path))
    out_of_range = sum(not positions[event.pitch] for event in ordered)
    return render_arrangement(ordered, decisions, out_of_range)


def render_arrangement(events: list[Detection], decisions: list[tuple[int, Location, tuple[int, ...]]],
                       out_of_range: int) -> Arrangement:
    next_on_string = {}
    notes = []
    techniques_in = sum(len(event.techniques) for event in events)
    techniques_out = 0
    released_at = {}
    for index, location, released in reversed(decisions):
        event = events[index]
        for prior in released:
            released_at[prior] = event.start
        target = next_on_string.get(location[0])
        target_location = target[1] if target and target[0] - event.end <= 0.6 else None
        techniques = tuple(tech for tech in event.techniques if tech not in LINKS
                           or matching_link(tech, location, target_location))
        end = min(event.end, target[0]) if target else event.end
        end = min(end, released_at.get(index, end))
        notes.append(Note(start=event.start, end=end, string=location[0], fret=location[1],
                          confidence=event.confidence, bend=event.bend, techniques=techniques))
        techniques_out += len(techniques)
        next_on_string[location[0]] = (event.start, location)
    return Arrangement(sorted(notes, key=lambda note: (note.start, note.string)),
                       len(events) - len(notes), techniques_in - techniques_out, out_of_range)
