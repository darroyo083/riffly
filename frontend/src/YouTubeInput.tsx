import { useRef, useState } from 'react';
import { request, timecode } from './model';

export interface Video {
  video_id: string;
  title: string;
  thumbnail: string;
  duration: number;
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
    const limit = media.duration;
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

  const lookup = async (link: string) => {
    const current = ++query.current;
    setLoading(true);
    setError('');
    setVideo(null);
    onSelection(null);
    try {
      const result = await request<Video>('/youtube/resolve', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: link.trim() }),
      });
      if (current !== query.current) return;
      setVideo(result);
      const initialRange = result.duration > 600 ? 'clip' : 'full';
      setRange(initialRange);
      setStart('');
      setEnd('');
      select(result, initialRange, '', '');
    } catch (reason) {
      if (current === query.current) setError((reason as Error).message);
    } finally { if (current === query.current) setLoading(false); }
  };

  return <section className="youtube-input" aria-label="Enlace de YouTube">
    <div className="setup-options youtube-row">
      <label>URL de YouTube<input type="url" aria-label="URL de YouTube" placeholder="https://youtu.be/…"
        value={url} onPaste={event => {
          const pasted = event.clipboardData.getData('text').trim();
          if (!pasted.startsWith('https://')) return;
          event.preventDefault();
          setUrl(pasted);
          void lookup(pasted);
        }} onKeyDown={event => {
          if (event.key === 'Enter' && url.trim() && !loading && !video) {
            event.preventDefault();
            void lookup(url);
          }
        }} onChange={event => {
          query.current += 1;
          setLoading(false);
          setUrl(event.target.value);
          setVideo(null);
          setError('');
          onSelection(null);
        }} /></label>
      <button className="button secondary" type="button" disabled={!url.trim() || loading} onClick={() => void lookup(url)}
        aria-describedby="youtube-terms">
        {loading ? 'Consultando…' : 'Ver vídeo'}
      </button>
    </div>
    <p className="provider-help" id="youtube-terms">Usa vídeos que puedas descargar.{' '}
      <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">Condiciones de YouTube</a>.</p>
    {video && <div className="youtube-preview">
      <img src={video.thumbnail} alt="" width="120" height="90" referrerPolicy="no-referrer" />
      <div><strong>{video.title}</strong>
        <p>YouTube · {timecode(video.duration)}</p>
      </div>
    </div>}
    {video && <div className="setup-options">
      <label>Parte a transcribir<select aria-label="Parte a transcribir" value={range} onChange={event => {
        setRange(event.target.value);
        select(video, event.target.value, start, end);
      }}>
        <option value="full" disabled={video.duration > 600}>Canción completa</option><option value="clip">Fragmento</option>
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
    {video && video.duration > 600 && <p className="role-help">Elige un fragmento de hasta 10 minutos.</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    <button type="button" className="text-button" onClick={onManual}>Subir el audio manualmente</button>
  </section>;
}
