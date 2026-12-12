import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AlphaTabApi, NotationElement, TabRhythmMode } from '@coderline/alphatab';
import { Guitar } from '@phosphor-icons/react';
import { type Draft, type Track, timecode } from './model';
import { parseParts, parseScore } from './notation';
import './styles.css';
import './viewer.css';
import { Reading } from './Reading';
import { useReaderPlayer } from './ReaderPlayer';

interface Song {
  title: string;
  track: Track;
  duration: number;
  score: Draft;
  parts: Draft[];
}

function Sheet({ song }: { song: Song }) {
  const [detail, setDetail] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [part, setPart] = useState('mix');

  const draft = song.parts[Number(part)] ?? song.score;
  return <>
    <div className="reader-tools">
      <strong>{draft.bpm} BPM · {timecode(Math.round(song.duration))}</strong>
      {song.parts.length > 0 && <select aria-label="Pista" value={part} onChange={e => setPart(e.target.value)}>
        <option value="mix">Mezcla</option><option value="all">Todas las guitarras</option>
        {song.parts.map((_, i) => <option key={i} value={i}>Guitarra {i+1}</option>)}
      </select>}
      {part !== 'all' && <select aria-label="Vista" value={detail ? 'detail' : 'read'}
        onChange={e => setDetail(e.target.value === 'detail')}>
        <option value="read">Lectura</option><option value="detail">Partitura</option>
      </select>}
      <select aria-label="Zoom" value={zoom} onChange={e => setZoom(Number(e.target.value))}>
        {[0.75, 1, 1.25, 1.5].map(z => <option key={z} value={z}>{z*100} %</option>)}
      </select>
    </div>
    <Practice key={part} song={song} draft={draft} part={part} zoom={zoom} detail={detail || part === 'all'} />
  </>;
}

type Selection = { song: Song; draft: Draft; part: string; zoom: number };

function Practice({ song, draft, part, zoom, detail }: Selection & { detail: boolean }) {
  const { controls, ...player } = useReaderPlayer(part === 'all' ? song.parts : [draft], song.track, song.duration);
  return <>
    {controls}
    {detail ? <Detail song={song} draft={draft} part={part} zoom={zoom} /> :
      <Reading draft={draft} track={song.track} duration={song.duration} zoom={zoom} {...player} />}
  </>;
}

function Detail({ song, draft, part, zoom }: Selection) {
  const box = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const api = new AlphaTabApi(box.current!, {
      core: { fontDirectory: '/alphatab/font/', useWorkers: false },
      notation: { rhythmMode: TabRhythmMode.ShowWithBars },
      display: { scale: zoom, systemPaddingTop: 22, systemPaddingBottom: 20, stretchForce: 1.16 },
    });
    api.settings.notation.elements.set(NotationElement.ScoreTitle, false);
    api.updateSettings();
    setError(false);
    api.error.on(() => setError(true));
    try {
      const score = part === 'all' ? parseParts(song.parts, song.duration, song.title)
        : parseScore(draft, song.track, song.duration, song.title);
      api.renderScore(score, score.tracks.map(t => t.index));
    } catch { setError(true); }
    return () => api.destroy();
  }, [song, draft, part, zoom]);
  return <>
    {error && <p role="alert">No se pudo mostrar esta tablatura.</p>}
    <div className="score-scroll" aria-label="Tablatura"><div ref={box} style={{ minWidth: 860 * zoom }} /></div>
  </>;
}

function Library({ songs }: { songs: Song[] }) {
  const [index, setIndex] = useState(0);
  return <>
    <header className="site-header"><div className="header-inner">
      <div className="brand"><Guitar size={25} weight="fill" />Riffly<span>.</span></div>
      <small>Solo lectura</small>
    </div></header>
    <main className="score-page">
      <label className="library">Mis tablaturas
        <select value={index} onChange={e => setIndex(Number(e.target.value))}>
          {songs.map((s, i) => <option key={i} value={i}>{s.title} · {s.score.notes.length} notas</option>)}
        </select>
      </label>
      <Sheet key={index} song={songs[index]} />
    </main>
  </>;
}

const root = createRoot(document.getElementById('root')!);
root.render(<main>Abriendo tablaturas…</main>);
fetch('/scores.json').then(r => r.json()).then((songs: Song[]) => {
  if (!songs.length) throw Error();
  root.render(<Library songs={songs} />);
}).catch(() => root.render(<main role="alert">No se pudo abrir la biblioteca. Recarga la página.</main>));
