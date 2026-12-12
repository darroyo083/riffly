import { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AlphaTabApi, NotationElement, TabRhythmMode } from '@coderline/alphatab';

import { type Draft, type Track, timecode, tuningPresets } from './model';
import { parseParts, parseScore } from './notation';
import './styles.css';
import './viewer.css';
import { Header, Library as Catalog, Cover, describe } from './Library';
import { Reading } from './Reading';
import { useReaderPlayer } from './ReaderPlayer';
import { soloPass } from './soloPass';

interface Song {
  title: string;
  track: Track;
  duration: number;
  score: Draft;
  parts: Draft[];
}

function tuningName(draft: Draft) {
  const settings = draft.fingering;
  if (!settings) return '';
  const presets = tuningPresets[settings.instrument === 'bass' ? 'bass' : 'guitar'];
  return presets.find(p => p.pitches.join() === settings.tuning.join())?.name ?? 'Personalizada';
}

// Keep practice links stable when the private library is reordered.
function songKey(song: Song) {
  let hash = 0;
  for (const c of song.title + '|' + song.score.notes.length)
    hash = (Math.imul(hash, 31) + c.charCodeAt(0)) >>> 0;
  return hash.toString(36);
}

function practiceLink(song: Song) {
  const params = new URLSearchParams(location.hash.slice(1));
  if (songKey(song) !== params.get('tab')) return { time: 0, speed: 1, voice: 'full' };
  const start = (Number(params.get('bar')) - 1) * 240 / song.score.bpm;
  const speed = Number(params.get('speed'));
  return {
    time: start > 0 && start < song.duration ? start : 0,
    speed: [.5, .75, 1, 1.25, 1.5].includes(speed) ? speed : 1,
    voice: params.get('voice') ?? 'full',
  };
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

function Practice({ song, draft: original, part, zoom, detail }: Selection & { detail: boolean }) {
  const link = useMemo(() => practiceLink(song), [song]);
  const lower = useMemo(() => soloPass(original), [original]);
  const upper = useMemo(() => lower.parallel ? soloPass(original, 'upper') : lower, [original, lower]);
  const [voice, setVoice] = useState(() => part === 'mix' && lower.phrases.length &&
    (link.voice === 'lower' || (lower.parallel && link.voice === 'upper')) ? link.voice : 'full');
  const pass = voice === 'upper' ? upper : lower;
  const draft = voice === 'full' ? original : pass.draft;
  const tracks = useMemo(() => part === 'all' ? song.parts! : [draft], [song, part, draft]);
  const firstAttack = useMemo(() => {
    if (!link.time) return 0;
    const first = draft.notes.find(n => n.start >= link.time);
    return first && first.start - link.time < 12 / draft.bpm ? first.start : link.time;
  }, [link.time, draft]);
  const { controls, ...player } = useReaderPlayer(tracks, song.track, song.duration, firstAttack, link.speed);
  const next = pass.phrases.find(p => p.start > player.time + .05) ?? pass.phrases[0];
  const current = pass.phrases.find(p => p.start <= player.time && player.time < p.end);
  return <>
    {controls(part !== 'all' && next && <div className="solo-tools">
      <select aria-label="Frases rápidas" value={voice} onChange={e => setVoice(e.target.value)}>
        <option value="full">Tab completa</option>
        <option value="lower">{lower.parallel ? 'Línea grave' : 'Una línea'}</option>
        {lower.parallel && <option value="upper">Línea aguda</option>}
      </select>
      {current && voice !== 'full' && current.omitted > 0 && <span>{current.omitted} omit.</span>}
      <button onClick={() => player.seek(next.start)} aria-label="Ir a la siguiente frase rápida">
        Frase {timecode(next.start)} ›
      </button>
    </div>)}
    {voice !== 'full' && <p className="solo-help">Versión de práctica · {original.notes.length - draft.notes.length} notas
      omitidas en pasajes rápidos. La selección de melodía es aproximada.</p>}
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
  const params = new URLSearchParams(location.hash.slice(1));
  const song = songs.find(s=>songKey(s)===params.get('tab'));
  const favorites = params.has('favorites');
  const home = () => { location.hash=''; window.scrollTo(0,0); };
  return <>
    <Header active={song?'song':favorites?'favorites':'library'} home={home}
      favorites={()=>{ location.hash='favorites'; window.scrollTo(0,0); }}/>
    {song ? <main className="score-page">
      <div className="viewer-track"><Cover name={song.title}/><div>
        <h1>{describe(song.title).title}</h1>
        <p>{[describe(song.title).artist,tuningName(song.score),song.score.notes.length+' notas'].filter(Boolean).join(' · ')}</p>
      </div></div>
      <Sheet song={song}/>
    </main> : <main><Catalog favorites={favorites} items={songs.map(s=>({
      key:songKey(s),title:s.title,track:s.track,duration:s.duration,bpm:s.score.bpm,status:'ready',
      open:()=>{location.hash='tab='+songKey(s); window.scrollTo(0,0);}
    }))}/></main>}
  </>;
}

const root = createRoot(document.getElementById('root')!);
root.render(<main>Abriendo tablaturas…</main>);
fetch('/scores.json').then(r => r.json()).then((songs: Song[]) => {
  if (!songs.length) throw Error();
  const render = () => root.render(<Library key={location.hash} songs={songs} />);
  window.addEventListener('hashchange', render);
  render();
}).catch(() => root.render(<main role="alert">No se pudo abrir la biblioteca. Recarga la página.</main>));
