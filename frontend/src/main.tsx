import { ArrowDownRight, ArrowUpRight, FileAudio, Guitar, Plus, UploadSimple, Waveform } from '@phosphor-icons/react';
import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { request, stageNames, timecode, titleFor, trackNames, type Job, type Track } from './model';
import { YouTubeInput, type Segment } from './YouTubeInput';
import './styles.css';

const Editor = lazy(() => import('./Editor').then(module => ({ default: module.Editor })));

interface Capabilities {
  transcriber: string;
  transcribers?: string[];
  separator: string | null;
  isolated_stems: ('guitar' | 'bass')[];
  separators?: Array<{ id: string; name: string; stems: string[] }>;
}

function Upload({ onJob }: { onJob: (job: Job) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<'file' | 'youtube'>('file');
  const [video, setVideo] = useState<{ url: string; segment: Segment } | null>(null);
  const [track, setTrack] = useState<Track>('guitar');
  const [separate, setSeparate] = useState(false);
  const [provider, setProvider] = useState('auto');
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [sending, setSending] = useState(false);
  const [hovering, setHovering] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const stem = track === 'bass' ? 'bass' : 'guitar';
  const canSeparate = capabilities?.isolated_stems.includes(stem) ?? false;
  const separators = capabilities?.separators?.filter(item => item.stems.includes(stem)) ?? [];
  const selectedProvider = canSeparate && separate && separators.some(item => item.id === provider) ? provider : 'auto';

  useEffect(() => {
    const controller = new AbortController();
    request<Capabilities>('/capabilities', { signal: controller.signal }).then(setCapabilities).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, []);

  const choose = (selected?: File) => {
    setError('');
    if (!selected) return;
    if (!/\.(mp3|wav)$/i.test(selected.name) || selected.size > 100 * 1024 * 1024 || !selected.size) {
      setError('Selecciona un MP3 o WAV válido de hasta 100 MB.');
      setFile(null);
      return;
    }
    setFile(selected);
  };

  const send = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if ((source === 'file' && !file) || (source === 'youtube' && !video)) return;
    const form = new FormData(event.currentTarget);
    form.set('separate', String(canSeparate && separate));
    if (selectedProvider !== 'auto') form.set('provider', selectedProvider);
    if (!form.get('bpm')) form.delete('bpm');
    setSending(true);
    setError('');
    try {
      if (source === 'youtube' && video) {
        onJob(await request<Job>('/youtube/jobs', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: video.url, ...video.segment, track,
            separate: canSeparate && separate, ...(selectedProvider !== 'auto' ? { provider: selectedProvider } : {}),
            bpm: form.get('bpm') ? Number(form.get('bpm')) : null }),
        }));
      } else if (file) {
        form.set('audio', file);
        onJob(await request<Job>('/jobs', { method: 'POST', body: form }));
      }
    }
    catch (reason) { setError((reason as Error).message); }
    finally { setSending(false); }
  };

  return <section className="upload-page">
    <div className="intro">
      <p className="eyebrow"><Waveform size={19} /> Estudio de transcripción</p>
      <h1>Del audio a la<br className="intro-break" /> tablatura.</h1>
      <p>Extrae la guitarra o el bajo de una grabación. Corrige el borrador y practícalo mientras escuchas el audio original.</p>
      <div className="intro-graphic" aria-hidden="true"><i /><i /><i /><i /><i /><i /></div>
    </div>
    <form className="setup" onSubmit={send} aria-label="Nueva transcripción">
      <div className="setup-header"><h2>Nueva transcripción</h2><ArrowDownRight size={20} /></div>
      <div className="source-options" aria-label="Origen del audio">
        <button className="toolbar-button" type="button" aria-pressed={source === 'file'}
          onClick={() => { setSource('file'); setError(''); }}>Archivo de audio</button>
        <button className="toolbar-button" type="button" aria-pressed={source === 'youtube'}
          onClick={() => { if (source !== 'youtube') setVideo(null); setSource('youtube'); setError(''); }}>YouTube</button>
      </div>
      {source === 'file' ? <>
      <input ref={input} type="file" id="audio-upload" className="visually-hidden" tabIndex={-1}
        accept=".mp3,.wav,audio/mpeg,audio/wav" aria-label="Archivo de audio"
        onChange={event => {
          choose(event.target.files?.[0]);
          event.target.value = '';
        }} />
      <button className={hovering ? 'drop hovering' : 'drop'} type="button" onClick={() => input.current?.click()}
        onDragOver={event => { event.preventDefault(); setHovering(true); }}
        onDragLeave={() => setHovering(false)}
        onDrop={event => { event.preventDefault(); setHovering(false); choose(event.dataTransfer.files[0]); }}>
        <span className="drop-icon">{file ? <FileAudio size={25} /> : <UploadSimple size={25} />}</span>
        <strong>{file ? file.name : 'Elige o arrastra un audio'}</strong>
        <small>{file ? `${(file.size / (1024 * 1024)).toFixed(2)} MB · Cambiar archivo` : 'MP3 o WAV · Hasta 100 MB y 10 min'}</small>
      </button>
      </> : <YouTubeInput onSelection={setVideo} onManual={() => { setSource('file'); setError(''); }} />}
      <div className="setup-options">
        <label>Instrumento<select name="track" value={track} onChange={event => setTrack(event.target.value as Track)}>
          {Object.entries(trackNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select></label>
        <label>Tempo de la tablatura<input name="bpm" type="number" min="40" max="240" placeholder="Automático" /></label>
      </div>
      {(track === 'lead' || track === 'rhythm') && <p className="role-help">El resultado es una estimación a partir de la pista de guitarra.</p>}
      {canSeparate && <label className="check"><input type="checkbox" checked={separate}
        onChange={event => setSeparate(event.target.checked)} /> Aislar el instrumento de la mezcla</label>}
      {canSeparate && separate && separators.length > 0 && <div className="setup-options">
        <label>Separador preferido<select value={selectedProvider} onChange={event => setProvider(event.target.value)}>
          <option value="auto">Automático</option>
          {separators.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>
      </div>}
      {capabilities && <p className="provider-help">El audio se enviará a {capabilities.transcriber} para detectar notas.
        {capabilities.transcribers?.filter(name => name !== capabilities.transcriber).length ? ` Alternativas para notas: ${capabilities.transcribers.filter(name => name !== capabilities.transcriber).join(', ')}.` : ''}
        {canSeparate && separate ? ` Separadores posibles: ${[...new Set(separators.map(item => item.name))].join(', ') || capabilities.separator}. Si falla uno, se puede probar otro o usar el original.` : ''} Usa grabaciones que puedas compartir.</p>}
      {error && <p className="notice error" role="alert">{error}</p>}
      {source === 'youtube' && error && <button className="text-button" type="button"
        onClick={() => { setSource('file'); setError(''); }}>Usar archivo de audio</button>}
      <button className="button primary submit" disabled={!(source === 'file' ? file : video) || sending || !capabilities}>
        {sending ? (source === 'file' ? 'Subiendo audio…' : 'Solicitando importación…') : 'Crear tablatura'}<ArrowUpRight size={18} />
      </button>
    </form>
  </section>;
}

const PAGE_SIZE = 12;
const active = (job: Job) => !['ready', 'failed', 'cancelled'].includes(job.status);
interface HistoryPage { items: Job[]; next_offset: number | null; total: number }

function JobDetails({ job }: { job: Job }) {
  const details = job.provider_event;
  return <p className="job-details">
    {typeof job.elapsed === 'number' && <>Tiempo: {timecode(job.elapsed)}{details?.provider && ' · '}</>}
    {details?.provider && <>Proveedor: {details.provider}</>}
    {Boolean(job.provider_retries) && <> · Reintentos del proveedor: {job.provider_retries}</>}
    {Boolean(job.retries) && <> · Reintentos del trabajo: {job.retries}</>}
    {job.separator_used && details?.stage !== 'separating' && <> · Separador: {job.separator_used}</>}
  </p>;
}

function App() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [current, setCurrent] = useState<Job | null>(null);
  const [loading, setLoading] = useState(false);
  const [action, setAction] = useState('');
  const [historyBusy, setHistoryBusy] = useState(false);
  const [page, setPage] = useState(0);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [error, setError] = useState('');
  const navigation = useRef(0);

  const fetchHistory = async (offset: number, signal?: AbortSignal) => {
    const data = await request<HistoryPage | Job[]>(`/jobs?limit=${PAGE_SIZE}&offset=${offset}`, { signal });
    if (signal?.aborted) return;
    if (Array.isArray(data)) {
      setJobs(data);
      setNextOffset(null);
    } else {
      setJobs(data.items);
      setNextOffset(data.next_offset);
    }
    setPage(offset);
  };
  useEffect(() => {
    const controller = new AbortController();
    fetchHistory(0, controller.signal).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, []);

  const receive = (job: Job) => {
    setCurrent(job);
    setJobs(previous => {
      if (previous.some(item => item.id === job.id)) return previous.map(item => item.id === job.id ? job : item);
      return previous;
    });
  };
  const id = current?.id;
  const running = current ? active(current) : false;
  useEffect(() => {
    if (!id || !running || loading || action) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const token = navigation.current;
    const poll = async () => {
      try {
        const job = await request<Job>(`/jobs/${id}`, { signal: controller.signal });
        if (controller.signal.aborted || token !== navigation.current) return;
        receive(job);
        setError('');
        if (!active(job)) return;
      } catch {
        if (controller.signal.aborted) return;
        setError('Se perdió la conexión. Volveremos a consultar el progreso.');
      }
      timer = window.setTimeout(() => void poll(), 900);
    };
    timer = window.setTimeout(() => void poll(), 400);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, running, loading, action]);

  const open = async (job: Job) => {
    const token = ++navigation.current;
    setLoading(true);
    setError('');
    try {
      const selected = await request<Job>(`/jobs/${job.id}`);
      if (token === navigation.current) receive(selected);
    } catch (reason) {
      if (token === navigation.current) setError((reason as Error).message);
    } finally { if (token === navigation.current) setLoading(false); }
  };
  const reset = () => {
    navigation.current += 1;
    setLoading(false);
    setCurrent(null);
    setError('');
  };

  const browseHistory = async (offset: number) => {
    setHistoryBusy(true);
    try { await fetchHistory(offset); }
    catch (reason) { setError((reason as Error).message); }
    finally { setHistoryBusy(false); }
  };
  const submitJob = (job: Job) => {
    navigation.current += 1;
    receive(job);
    setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)].slice(0, PAGE_SIZE));
    void browseHistory(0);
  };
  const changeJob = async (job: Job, desired: 'cancel' | 'retry' | 'delete') => {
    if (desired === 'delete' && !window.confirm(`¿Eliminar «${titleFor(job.name)}» y sus archivos?`)) return;
    const token = navigation.current;
    setAction(desired);
    setError('');
    try {
      if (desired === 'delete') {
        await request(`/jobs/${job.id}`, { method: 'DELETE' });
        if (token === navigation.current && id === job.id) reset();
        setJobs(previous => previous.filter(item => item.id !== job.id));
        await browseHistory(jobs.length === 1 ? Math.max(0, page - PAGE_SIZE) : page);
      } else {
        const updated = await request<Job>(`/jobs/${job.id}/${desired}`, { method: 'POST' });
        if (token === navigation.current) receive(updated);
      }
    } catch (reason) { if (token === navigation.current) setError((reason as Error).message); }
    finally { setAction(''); }
  };

  return <>
    <header className="site-header"><div className="header-inner">
      <button className="brand" onClick={reset} aria-label="Riffly, inicio"><Guitar size={25} weight="fill" /> Riffly<span>.</span></button>
      <button className="button new-button" onClick={reset}><Plus size={19} /> Nueva transcripción</button>
    </div></header>
    <main>
      {error && <p className="notice error" role="alert">{error}</p>}
      {loading ? <p role="status" className="notice">Abriendo la transcripción…</p>
        : !current ? <Upload onJob={submitJob} />
        : current.status === 'ready' && current.score ? <Suspense fallback={<p role="status" className="notice">Cargando la tablatura…</p>}>
          <JobDetails job={current} />
          <Editor key={current.id} job={{ ...current, score: current.score }} onSave={receive} />
        </Suspense>
        : <section className="progress-view">
          <p className="eyebrow">{trackNames[current.track]}</p>
          <h1>{titleFor(current.name)}</h1>
          <div className="progress-status" role="status"><h2>{stageNames[current.status]}</h2>
            {current.error && <p>{current.error}</p>}
            {running && <>
              <progress max={100} value={current.status === 'cancelling' ? undefined : current.progress} aria-label="Progreso de transcripción" />
              <p>{current.status === 'cancelling' ? 'Esperando que termine la operación en curso.' :
                'Puedes volver a abrir este trabajo desde el historial.'}</p>
            </>}
            <JobDetails job={current} />
          </div>
          <div className="job-actions">
            {running && current.status !== 'cancelling' && <button className="button secondary" disabled={!!action}
              onClick={() => void changeJob(current, 'cancel')}>Cancelar</button>}
            {!running && current.status !== 'ready' && <button className="button secondary" disabled={!!action}
              onClick={() => void changeJob(current, 'retry')}>Reintentar</button>}
          </div>
          <button className="button secondary" onClick={reset}>
            {current.origin && current.status === 'failed' ? 'Subir audio manualmente' : 'Volver al estudio'}
          </button>
        </section>}
      {jobs.length > 0 && <section className="history" aria-label="Historial">
        <h2>Transcripciones recientes</h2>
        <ul>{jobs.map(job => <li key={job.id}><button onClick={() => void open(job)} aria-current={job.id === id ? 'true' : undefined}>
          <FileAudio size={22} />
          <span><strong>{titleFor(job.name)}</strong><small>{trackNames[job.track]}</small></span>
          <span className="history-stage">{stageNames[job.status]}</span><ArrowUpRight size={18} />
        </button>{!active(job) && <button className="history-delete" type="button" disabled={!!action}
          aria-label={`Eliminar ${titleFor(job.name)}`} onClick={() => void changeJob(job, 'delete')}>Eliminar</button>}</li>)}</ul>
        {(page > 0 || nextOffset !== null) && <nav className="history-nav" aria-label="Páginas del historial">
          <button type="button" className="toolbar-button" disabled={page === 0 || historyBusy}
            onClick={() => void browseHistory(Math.max(0, page - PAGE_SIZE))}>Anterior</button>
          <span>Página {Math.floor(page / PAGE_SIZE) + 1}</span>
          <button type="button" className="toolbar-button" disabled={nextOffset === null || historyBusy}
            onClick={() => { if (nextOffset !== null) void browseHistory(nextOffset); }}>Siguiente</button>
        </nav>}
      </section>}
    </main>
    <footer><span>Riffly</span><a href="/privacidad.html">Privacidad y condiciones</a></footer>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
