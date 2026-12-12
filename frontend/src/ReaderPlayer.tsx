import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Pause, Play, SkipBack } from '@phosphor-icons/react';
import { defaultFingering, timecode, type Draft, type Track } from './model';

function events(drafts: Draft[], track: Track) {
  return drafts.flatMap(d => {
    const tuning = (d.fingering ?? defaultFingering(track)).tuning;
    return d.notes.map(n => ({ ...n, pitch: tuning[n.string - 1] + n.fret }));
  }).sort((a, b) => a.start - b.start);
}

type Attack = ReturnType<typeof events>[number];

// Schedule only the next fraction of a second. A new bus silences pending
// attacks immediately on seek, pause or a change of playback speed.
class Synth {
  ctx = new AudioContext();
  bus = this.ctx.createGain();
  wave = this.ctx.createPeriodicWave(new Float32Array(10),
    new Float32Array([0, 1, .56, .28, .18, .09, .11, .04, .03, .02]));
  start = 0;
  offset = 0;
  speed = 1;
  next = 0;
  notes: Attack[];
  constructor(drafts: Draft[], track: Track) { this.notes = events(drafts, track); }

  time() { return this.offset + (this.ctx.currentTime - this.start) * this.speed; }
  silence() { this.bus.disconnect(); }
  reset(time: number, speed: number) {
    this.silence();
    this.bus = this.ctx.createGain();
    this.bus.connect(this.ctx.destination);
    this.start = this.ctx.currentTime;
    this.speed = speed;
    this.offset = time;
    this.next = 0;
    while (this.next < this.notes.length && this.notes[this.next].start < time) {
      const n = this.notes[this.next++];
      if (n.end > time) this.play(n);
    }
    this.fill();
  }
  fill() {
    const horizon = this.time() + .2 * this.speed;
    while (this.next < this.notes.length && this.notes[this.next].start <= horizon)
      this.play(this.notes[this.next++]);
  }
  play(note: Attack) {
    const when = Math.max(this.ctx.currentTime, this.start + (note.start - this.offset) / this.speed);
    const end = this.start + (note.end - this.offset) / this.speed;
    if (end <= when) return;
    const oscillator = this.ctx.createOscillator();
    oscillator.setPeriodicWave(this.wave);
    oscillator.frequency.value = 440 * 2 ** ((note.pitch - 69) / 12);
    if (note.bend) oscillator.detune.setValueAtTime(0, when).linearRampToValueAtTime(note.bend * 100, end);
    const amp = this.ctx.createGain();
    const length = end - when;
    const peak = .115 * Math.exp(-Math.max(0, this.offset - note.start) * 2);
    amp.gain.setValueAtTime(0, when);
    amp.gain.linearRampToValueAtTime(peak, when + Math.min(.004, length / 3));
    amp.gain.exponentialRampToValueAtTime(Math.max(.0001, peak * Math.exp(-length * 2)), end);
    amp.gain.linearRampToValueAtTime(0, end + .018);
    oscillator.connect(amp).connect(this.bus);
    oscillator.start(when);
    oscillator.stop(end + .02);
  }
}

export function useReaderPlayer(drafts: Draft[], track: Track, duration: number,
                                initialTime = 0, initialSpeed = 1) {
  const synth = useRef<Synth | null>(null);
  const position = useRef(initialTime);
  const [time, setTime] = useState(initialTime);
  const [speed, setSpeed] = useState(initialSpeed);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState(false);
  const update = (value: number) => { position.current = value; setTime(value); };

  useEffect(() => () => { void synth.current?.ctx.close(); }, []);
  const previous = useRef(drafts);
  useEffect(() => {
    if (previous.current === drafts) return;
    previous.current = drafts;
    const audio = synth.current;
    if (!audio) return;
    audio.notes = events(drafts, track);
    if (playing) audio.reset(position.current, speed);
  }, [drafts, track, playing, speed]);
  useEffect(() => {
    if (!playing) return;
    const audio = synth.current!;
    const pause = () => { audio.silence(); setPlaying(false); };
    const hidden = () => { if (document.hidden) pause(); };
    document.addEventListener('visibilitychange', hidden);
    const timer = window.setInterval(() => {
      const now = audio.time();
      if (now >= duration) { pause(); update(duration); return; }
      audio.fill();
      update(now);
    }, 40);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', hidden); };
  }, [playing, duration]);

  const toggle = async () => {
    try {
      if (!synth.current) {
        const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession;
        if (session) {
          try { session.type = 'playback'; } catch { /* Optional on mobile browsers. */ }
        }
        synth.current = new Synth(drafts, track);
      }
      const audio = synth.current;
      if (playing) {
        audio.silence();
        update(Math.min(duration, audio.time()));
        setPlaying(false);
      } else {
        await audio.ctx.resume();
        if (position.current >= duration || position.current === 0)
          update(Math.max(0, (audio.notes[0]?.start ?? 0) - .1));
        audio.reset(position.current, speed);
        setError(false);
        setPlaying(true);
      }
    } catch { setError(true); }
  };
  const seek = (value: number) => {
    update(value);
    if (playing) synth.current!.reset(value, speed);
  };
  const controls = (extra: ReactNode) => <div className="reader-player">
    <button className="button primary" onClick={toggle} aria-label={playing ? 'Pausar' : 'Reproducir'}>
      {playing ? <Pause weight="fill" /> : <Play weight="fill" />}{playing ? 'Pausa' : 'Reproducir'}
    </button>
    <button className="icon-button" aria-label="Volver al inicio" onClick={() => seek(0)}><SkipBack weight="fill" /></button>
    <select aria-label="Velocidad" value={speed} onChange={e => {
      const value = Number(e.target.value);
      if (playing) synth.current!.reset(position.current, value);
      setSpeed(value);
    }}>{[.5,.75,1,1.25,1.5].map(v => <option key={v} value={v}>{v}×</option>)}</select>
    <small>Sonido sintetizado</small>
    <div><span>{timecode(time)}</span><input aria-label="Posición" type="range" min="0" max={duration} step=".01"
      value={time} onChange={e => seek(Number(e.target.value))} /><span>{timecode(Math.round(duration))}</span></div>
    {extra}
    {error && <p role="alert">No se pudo iniciar el sonido. Comprueba el volumen o prueba otro navegador.</p>}
  </div>;
  return { time, playing, seek, controls };
}
