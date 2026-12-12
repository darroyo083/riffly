"""Diagnostic test on tracking two melodic lines from perfect note events."""
from itertools import groupby
from pathlib import Path
from benchmarks.music_precision import load


def attribute(notes):
    voices = [None, None]
    guesses = []
    for _, events in groupby(sorted(notes, key=lambda row: row[:2]), key=lambda row: round(row[0]*20)):
        chord = sorted(events, key=lambda row: row[1])
        used = set()
        for start, pitch, player in chord:
            def cost(i):
                if voices[i] is None:
                    return 8
                previous, attack = voices[i]
                return abs(pitch-previous) + min(6, (start-attack)*3) + 6*(i in used)
            voice = min(range(2), key=cost)
            voices[voice] = pitch, start
            used.add(voice)
            guesses.append(voice == player)
    return max(sum(guesses), len(guesses)-sum(guesses))


if __name__ == "__main__":
    root = Path(".lab/music-precision/players")
    for case in ("electric","mixed","drive","mono","close","parallel4","parallel7","parallel12"):
        notes = [(n["start"],n["pitch"],i) for i in range(2)
                 for n in load(root/f"{case}-{i}.json")["notes"]]
        print(case, attribute(notes), len(notes), max(sum(p == i for _,_,p in notes) for i in range(2)))
