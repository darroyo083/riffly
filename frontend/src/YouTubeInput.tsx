import { useRef, useState } from 'react';
import { request, timecode } from './model';

export interface Video {
  video_id: string;
  title: string;
  thumbnail: string;
  duration: number | null;
  duration_source: 'video' | 'audio' | null;
  audio_duration: number | null;
  importable: boolean;
  credit: string | null;
  license_url: string | null;
}

export type Segment = { start?: number; end?: number };

function seconds(text: string): number | undefined {
  const value = text.trim();
  if (!value) return undefined;
  if (!/^(?:\d+:){0,2}\d+(?:\.\d+)?$/.test(value)) return NaN;
  const units = value.split(':').map(Number);
  if (units.slice(1).some(part => part >= 60)) return NaN;
  return units.reduce((time, part) => time * 60 + part, 0);
}

export function YouTubeInput({ onSelection, onManual }: {
  onSelection: (link: { url: string; segment: Segment } | null) => void;
  onManual: () => void;
}) {
  const [url, setUrl] = useState('');
  const [video, setVideo] = useState<Video | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [range, setRange] = useState('full');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const query = useRef(0);

  const select = (media: Video, mode: string, from: string, to: string) => {
    setError('');
    if (!media.importable) {
      onSelection(null);
      return;
    }
    const limit = Math.min(media.duration ?? Infinity, media.audio_duration ?? Infinity);
    const left = mode === 'full' ? 0 : seconds(from);
    const right = mode === 'full' ? limit : seconds(to);
    if (left === undefined || right === undefined) {
      onSelection(null);
      return;
    }
    if (!Number.isFinite(left) || !Number.isFinite(right) || left < 0 || right > limit + 0.001 ||
        right - left < 0.25 || right - left > 600) {
      setError('Elige un fragmento válido de entre 0,25 segundos y 10 minutos.');
      onSelection(null);
      return;
    }
    onSelection({ url: `https://www.youtube.com/watch?v=${media.video_id}`, segment: { start: left, end: right } });
  };

  const lookup = async () => {
    const current = ++query.current;
    setLoading(true);
    setError('');
    setVideo(null);
    onSelection(null);
    try {
      const result = await request<Video>('/youtube/resolve', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url }),
      });
      if (current !== query.current) return;
      setVideo(result);
      setRange('full');
      setStart('');
      setEnd('');
      select(result, 'full', '', '');
    } catch (reason) {
      if (current === query.current) setError((reason as Error).message);
    } finally { if (current === query.current) setLoading(false); }
  };

  return <section className="youtube-input" aria-label="Enlace de YouTube">
    <div className="setup-options youtube-row">
      <label>URL de YouTube<input type="url" aria-label="URL de YouTube" placeholder="https://youtu.be/…"
        value={url} onChange={event => {
          query.current += 1;
          setLoading(false);
          setUrl(event.target.value);
          setVideo(null);
          setError('');
          onSelection(null);
        }} /></label>
      <button className="button secondary" type="button" disabled={!url.trim() || loading} onClick={() => void lookup()}
        aria-describedby="youtube-terms">
        {loading ? 'Consultando…' : 'Ver vídeo'}
      </button>
    </div>
    <p className="provider-help" id="youtube-terms">Al pulsar «Ver vídeo», aceptas las{' '}
      <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">condiciones de YouTube</a>{' '}
      y la <a href="/privacidad.html" target="_blank" rel="noreferrer">política de privacidad</a>.</p>
    {video && <div className="youtube-preview">
      <img src={video.thumbnail} alt="" width="120" height="90" referrerPolicy="no-referrer" />
      <div><strong>{video.title}</strong>
        <p>YouTube{video.duration ? ` · ${timecode(video.duration)}` : ''}</p>
        {video.duration_source === 'audio' && <p>Duración de la copia original</p>}
        {video.credit && <a href={video.license_url ?? undefined} target="_blank" rel="noreferrer">{video.credit}</a>}
      </div>
    </div>}
    {video?.importable && <div className="setup-options">
      <label>Parte a transcribir<select aria-label="Parte a transcribir" value={range} onChange={event => {
        setRange(event.target.value);
        select(video, event.target.value, start, end);
      }}>
        <option value="full">Canción completa</option><option value="clip">Fragmento</option>
      </select></label>
      {range === 'clip' && <div className="setup-options">
        <label>Inicio<input type="text" placeholder="2:30" value={start} onChange={event => {
          setStart(event.target.value); select(video, range, event.target.value, end);
        }} /></label>
        <label>Final<input type="text" placeholder="3:15" value={end} onChange={event => {
          setEnd(event.target.value); select(video, range, start, event.target.value);
        }} /></label>
      </div>}
    </div>}
    {video && !video.importable && <p className="role-help">Este vídeo carece de una copia autorizada en Riffly.</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {(!video || !video.importable) &&
      <button type="button" className="text-button" onClick={onManual}>Subir el audio manualmente</button>}
  </section>;
}
