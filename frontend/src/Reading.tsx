import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { defaultFingering, type Draft, type Note, type Track } from './model';

const pitches = ['C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B'];
type Column = { time: number; notes: Note[]; beat: number };

function layout(draft: Draft, duration: number, capacity: number) {
  const pulse = 60 / draft.bpm;
  const beats: Column[][] = Array.from({ length: Math.ceil(duration / (4 * pulse)) * 4 }, () => []);
  for (const note of [...draft.notes].sort((a,b) => a.start - b.start)) {
    const beat = Math.min(beats.length - 1, Math.floor(note.start / pulse));
    const group = beats[beat];
    const last = group.at(-1);
    if (last && note.start - last.time <= .02 && !last.notes.some(n => n.string === note.string))
      last.notes.push(note);
    else group.push({ time: note.start, notes: [note], beat });
  }
  const lines: Column[][] = [];
  for (let beat = 0; beat < beats.length; beat++) {
    const group = beats[beat];
    if (!group.length || group[0].time - beat * pulse > pulse * .2)
      group.unshift({ time: beat * pulse, notes: [], beat });

    if (beat % 4 === 0 || lines.at(-1)!.length + group.length > capacity) lines.push([]);
    for (const col of group) {
      if (lines.at(-1)!.length >= capacity) lines.push([]);
      lines.at(-1)!.push(col);
    }
  }
  return lines;
}

const Staff = memo(function Staff({ lines, tuning }: { lines: Column[][]; tuning: number[] }) {
  return lines.map((row, i) => <div key={i} className="tab-line">
    <div className="tuning"><b>{1 + Math.floor(row[0].beat / 4)}</b>
      {tuning.map((n, k) => <span key={k}>{pitches[n % 12]}</span>)}
    </div>
    {row.map((col, j) => {
      const first = !j || col.beat !== row[j-1].beat;
      return <button key={j} className={first ? 'attack pulse' : 'attack'} data-time={col.time}
        aria-label={`Compás ${1+Math.floor(col.beat / 4)}, pulso ${1+col.beat%4}, ${col.notes.map(n => 'cuerda '+n.string+' traste '+n.fret).join(', ')}`}>
        <small>{first ? col.beat % 4 + 1 : ''}</small>
        {col.notes.map(n => <span key={n.string} style={{ gridRow: n.string + 1 }}>{n.fret}</span>)}
      </button>;
    })}
  </div>);
});

export function Reading({ draft, track, duration, zoom, time, playing, seek }: {
  draft: Draft; track: Track; duration: number; zoom: number; time: number;
  playing: boolean; seek: (time: number) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(360);
  const tuning = (draft.fingering ?? defaultFingering(track)).tuning;
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(root.current!);
    return () => observer.disconnect();
  }, []);
  const capacity = Math.max(1, Math.floor((width / zoom - 34) / 29));
  const lines = useMemo(() => layout(draft, duration, capacity), [draft, duration, capacity]);
  const columns = useMemo(() => lines.flat(), [lines]);
  const nodes = useRef<HTMLButtonElement[]>([]);
  useEffect(() => { nodes.current = Array.from(root.current!.querySelectorAll('button')); }, [lines]);
  let left = 0, right = columns.length;
  while (left < right) {
    const mid = (left + right) >>> 1;
    if (columns[mid].time <= time) left = mid + 1;
    else right = mid;
  }
  const active = Math.max(0, left - 1);
  const previous = useRef(time);
  const previousLayout = useRef<typeof lines | null>(null);
  const jumped = Math.abs(previous.current - time) > .3 || (time > 0 && previousLayout.current !== lines);
  useEffect(() => { previousLayout.current = lines; }, [lines]);
  useEffect(() => { previous.current = time; }, [time]);
  useEffect(() => {
    const button = nodes.current[active];
    if (!button) return;
    button.classList.add('current');
    const rect = button.getBoundingClientRect();
    const top = document.querySelector('.reader-player')!.getBoundingClientRect().bottom;
    if ((playing || jumped) && (rect.top < top || rect.bottom > innerHeight - 12))
      window.scrollBy(0, rect.top - top - 12);
    return () => button.classList.remove('current');
  }, [active, lines, playing, jumped]);
  return <div ref={root} className="reading" aria-label="Tablatura de lectura"
    style={{ fontSize: 17 * zoom, '--strings': tuning.length } as React.CSSProperties}
    onClick={event => {
      const button = (event.target as Element).closest('button');
      if (button) seek(Number(button.dataset.time));
    }}>
    <Staff lines={lines} tuning={tuning} />
  </div>;
}
