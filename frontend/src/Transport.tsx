import { ArrowCounterClockwise, Pause, Play, Repeat } from '@phosphor-icons/react';
import { useEffect, useRef, useState, type RefObject } from 'react';
import { timecode, type Job } from './model';

export function Transport({ job, audio, onError }: {
  job: Job;
  audio: RefObject<HTMLAudioElement | null>;
  onError: (message: string) => void;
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

  const playPause = () => {
    const media = audio.current;
    if (!media) return;
    if (!media.paused) {
      media.pause();
      return;
    }
    if (loop && (media.currentTime < start || media.currentTime >= end)) media.currentTime = start;
    void media.play().catch(() => onError('No se pudo reproducir el archivo.'));
  };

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
      <span className="time tabular">{timecode(time)} <small>/ {timecode(duration)}</small></span>
      <input className="scrubber" type="range" min="0" max={duration} step="0.01"
        aria-label="Posición de reproducción" value={Math.min(duration, time)}
        onChange={event => { if (audio.current) audio.current.currentTime = Number(event.target.value); }} />
      <label className="compact">Velocidad
        <select aria-label="Velocidad" value={speed} onChange={event => setSpeed(Number(event.target.value))}>
          {[0.25, 0.5, 0.75, 1, 1.25, 1.5].map(value => <option key={value} value={value}>{value}×</option>)}
        </select>
      </label>
      {(job.has_isolated ?? job.separate) && <label className="compact">Audio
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
