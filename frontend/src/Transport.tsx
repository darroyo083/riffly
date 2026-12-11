import { ArrowCounterClockwise, Pause, Play, Repeat } from '@phosphor-icons/react';
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { timecode, type Job } from './model';

const speeds = [0.25, 0.5, 0.75, 1, 1.25, 1.5];

export function Transport({ job, audio, onError, onFullscreen, onExitFullscreen }: {
  job: Job;
  audio: RefObject<HTMLAudioElement | null>;
  onError: (message: string) => void;
  onFullscreen: () => void;
  onExitFullscreen: () => void;
}) {
  const duration = job.duration ?? 0;
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [source, setSource] = useState('original');
  const [loop, setLoop] = useState(false);
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(duration);
  const resume = useRef<{ time: number; playing: boolean } | null>(null);

  useEffect(() => {
    const media = audio.current;
    if (media) media.playbackRate = speed;
  }, [audio, speed]);

  useEffect(() => {
    if (!playing || !loop || end <= start) return;
    const timer = window.setInterval(() => {
      const media = audio.current;
      if (media && media.currentTime >= end) media.currentTime = start;
    }, 30);
    return () => window.clearInterval(timer);
  }, [audio, end, loop, playing, start]);

  const playPause = useCallback(() => {
    const media = audio.current;
    if (!media) return;
    if (!media.paused) {
      media.pause();
      return;
    }
    if (loop && (media.currentTime < start || media.currentTime >= end)) media.currentTime = start;
    void media.play().catch(() => onError('No se pudo reproducir el archivo.'));
  }, [audio, end, loop, onError, start]);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onExitFullscreen();
        return;
      }
      if (event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey || event.metaKey ||
          (event.target instanceof HTMLElement &&
            (event.target.isContentEditable || event.target.closest('input, textarea, select')))) return;
      const media = audio.current;
      if (!media) return;
      switch (event.key.toLowerCase()) {
        case ' ':
          if (event.repeat || (event.target instanceof HTMLElement && event.target.closest('button, summary, a'))) return;
          playPause();
          break;
        case 'arrowleft':
        case 'arrowright':
          media.currentTime = Math.max(0, Math.min(duration, media.currentTime + (event.key === 'ArrowLeft' ? -5 : 5)));
          break;
        case 'arrowup':
        case 'arrowdown':
          setSpeed(value => speeds[Math.min(speeds.length - 1, Math.max(0,
            speeds.indexOf(value) + (event.key === 'ArrowUp' ? 1 : -1)))]);
          break;
        case 'l':
          if (!event.repeat && duration >= 0.2) setLoop(value => !value);
          break;
        case 'f':
          if (!event.repeat) onFullscreen();
          break;
        default: return;
      }
      event.preventDefault();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [audio, duration, onExitFullscreen, onFullscreen, playPause]);

  return <section className="transport" aria-label="Reproducción">
    <audio
      ref={audio}
      src={`/api/jobs/${job.id}/audio/${source}`}
      preload="metadata"
      onTimeUpdate={event => setTime(event.currentTarget.currentTime)}
      onPlay={() => setPlaying(true)}
      onPause={() => setPlaying(false)}
      onEnded={event => {
        setPlaying(false);
        if (loop) {
          event.currentTarget.currentTime = start;
          void event.currentTarget.play().catch(() => onError('No se pudo repetir el fragmento.'));
        }
      }}
      onError={() => onError('No se pudo cargar el audio de esta pista.')}
      onLoadedMetadata={event => {
        const media = event.currentTarget;
        media.playbackRate = speed;
        if (!resume.current) return;
        const previous = resume.current;
        resume.current = null;
        media.currentTime = Math.min(media.duration, previous.time);
        if (previous.playing) void media.play().catch(() => onError('No se pudo continuar la reproducción.'));
      }}
    />
    <div className="transport-main">
      <button className="play" aria-label={playing ? 'Pausar' : 'Reproducir'} onClick={playPause}>
        {playing ? <Pause weight="fill" /> : <Play weight="fill" />}
      </button>
      <span className="time tabular">{timecode(time)} <small>/ {timecode(Math.round(duration))}</small></span>
      <input className="scrubber" type="range" min="0" max={duration} step="0.01"
        aria-label="Posición de reproducción" value={Math.min(duration, time)}
        onChange={event => { if (audio.current) audio.current.currentTime = Number(event.target.value); }} />
      <label className="compact">Velocidad
        <select aria-label="Velocidad" value={speed} onChange={event => setSpeed(Number(event.target.value))}>
          {speeds.map(value => <option key={value} value={value}>{value}×</option>)}
        </select>
      </label>
      {job.has_isolated && <label className="compact">Audio
        <select aria-label="Pista de audio" value={source} onChange={event => {
          const media = audio.current;
          if (media) resume.current = { time: media.currentTime, playing: !media.paused };
          setSource(event.target.value);
        }}>
          <option value="original">Original</option><option value="isolated">Instrumento aislado</option>
        </select>
      </label>}
      <button className="toolbar-button" aria-pressed={loop} disabled={duration < 0.2} onClick={() => setLoop(!loop)}>
        <Repeat size={19} /> Repetir
      </button>
    </div>
    {loop && <div className="loop-controls">
      <label>Desde (s)<input type="number" min={0} max={Math.max(0, end - 0.1)} step="0.1"
        value={start} onChange={event => setStart(Math.max(0, Math.min(end - 0.1, Number(event.target.value))))} /></label>
      <label>Hasta (s)<input type="number" min={start + 0.1} max={duration} step="0.1"
        value={end} onChange={event => setEnd(Math.min(duration, Math.max(start + 0.1, Number(event.target.value))))} /></label>
      <button className="toolbar-button" onClick={() => { if (audio.current) audio.current.currentTime = start; }}>
        <ArrowCounterClockwise size={17} /> Ir al inicio del bucle
      </button>
    </div>}
  </section>;
}
