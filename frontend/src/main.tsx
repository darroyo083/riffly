import { ArrowDownRight, ArrowUpRight, FileAudio, Guitar, Plus, Trash, UploadSimple, Waveform } from '@phosphor-icons/react';
import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { request, stageNames, timecode, titleFor, trackNames, type Job, type Track } from './model';
import { YouTubeInput, type Segment } from './YouTubeInput';
import { IsolationPanel, type IsolationModel } from './IsolationPanel';
import './styles.css';

const Editor = lazy(() => import('./Editor').then(module => ({ default: module.Editor })));

interface Capabilities {
  transcriber: string;
  separator: string | null;
  original_transcriber: string | null;
  isolated_stems: ('guitar' | 'bass')[];
  local_models: IsolationModel[];
  precision_ready?: boolean;
  muscriptor_sizes?: string[];
  local_transcriber?: string | null;
}

function Upload({ onJob }: { onJob: (job: Job) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<'file' | 'youtube'>('file');
  const [video, setVideo] = useState<{ url: string; segment: Segment } | null>(null);
  const [track, setTrack] = useState<Track>('guitar');
  const [separate, setSeparate] = useState(false);
  const [precision, setPrecision] = useState(false);
  const [review, setReview] = useState('');
  const [multi, setMulti] = useState(false);
  const [pickedModel, setPickedModel] = useState<string | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [sending, setSending] = useState(false);
  const [hovering, setHovering] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const canSeparate = capabilities?.isolated_stems.includes(track === 'bass' ? 'bass' : 'guitar') ?? false;
  const models = (capabilities?.local_models ?? []).filter(model =>
    model.stems.includes(track === 'bass' ? 'bass' : 'guitar') && (model.id !== 'demucs-6s' || model.device === 'cpu'));
  const defaultModel = models[0]?.id ?? '';
  const isolation = pickedModel === '' || models.some(model => model.id === pickedModel) ? pickedModel ?? '' : defaultModel;
  const experimental = isolation && track !== 'bass' && capabilities?.local_transcriber;
  const mode = !experimental ? 'stable' : precision ? (multi ? 'both' : 'precision') : multi ? 'multi' : 'stable';
  const profile = experimental && precision && review ? mode + '-' + review : mode;
  const remoteIsolation = !isolation && canSeparate && separate;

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
    form.set('profile', profile);
    form.set('separate', String(remoteIsolation));
    if (isolation) form.set('isolation_model', isolation);
    if (!form.get('bpm')) form.delete('bpm');
    setSending(true);
    setError('');
    try {
      if (source === 'youtube' && video) {
        const imported = await request<Job>('/youtube/jobs', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: video.url, ...video.segment, track, profile,
            separate: remoteIsolation, isolation_model: isolation || null,
            bpm: form.get('bpm') ? Number(form.get('bpm')) : null }),
        });
        onJob(imported.reused && imported.status === 'ready'
          ? { ...await request<Job>(`/jobs/${imported.id}`), reused: true } : imported);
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
          onClick={() => { setSource('file'); setPickedModel(null); setError(''); }}>Archivo de audio</button>
        <button className="toolbar-button" type="button" aria-pressed={source === 'youtube'}
          onClick={() => { if (source !== 'youtube') { setVideo(null); setPickedModel(null); } setSource('youtube'); setError(''); }}>YouTube</button>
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
      {(track === 'lead' || track === 'rhythm') && <p className="role-help">{isolation
        ? 'Se conserva la guitarra completa y se aplica la digitación del estilo elegido.'
        : 'El resultado es una estimación a partir de la pista de guitarra.'}</p>}
      {models.length > 0 && <label>Aislamiento de instrumentos<select value={isolation}
        onChange={event => setPickedModel(event.target.value)}>
        {models.map(model => <option key={model.id} value={model.id}>{model.label} · {model.device === 'cuda' ? 'GPU' : 'CPU'}</option>)}
        <option value="">Sin aislamiento local</option>
      </select></label>}
      {!isolation && canSeparate && <label className="check"><input type="checkbox" checked={separate}
        onChange={event => setSeparate(event.target.checked)} /> Aislar el instrumento de la mezcla</label>}
      {experimental && <fieldset className="experiments">
        <legend>Precisión local</legend>
        <label className="check"><input type="checkbox" checked={precision} disabled={!capabilities?.precision_ready}
          onChange={event => setPrecision(event.target.checked)} />Máxima precisión · Experimental</label>
        <small>{capabilities?.precision_ready ? 'Dettato + YourMT3+ + TabCNN. Puede tardar varios minutos y perder ataques rápidos.' : 'Faltan los modelos locales de YourMT3+ o TabCNN.'}</small>
        {precision && <label>Verificación de ataques
          <select value={review} onChange={event => setReview(event.target.value)}>
            <option value="">Conservar todos los ataques</option>
            <option value="strict">Consenso estricto · sin modelo adicional</option>
            {capabilities?.muscriptor_sizes?.map(size =>
              <option key={size} value={size}>Consenso con MuScriptor {size === 'medium' ? 'Medium' : 'Large'} · GPU local</option>)}
          </select>
        </label>}
        {precision && review && <small>Exige una segunda detección. Puede omitir notas reales. La mezcla original se puede recuperar al regenerar la digitación.</small>}
        <label className="check"><input type="checkbox" checked={multi}
          onChange={event => setMulti(event.target.checked)} />Separación multipista de guitarras · Experimental</label>
        <small>Busca dos posiciones estéreo persistentes. Si son ambiguas, conserva la mezcla.</small>
      </fieldset>}
      {capabilities && isolation && capabilities.local_transcriber &&
        <p className="provider-help">La pista se aislará y transcribirá en este equipo con {experimental && precision ? "Dettato, YourMT3+ y TabCNN" : capabilities.local_transcriber}{profile === "stable" ? " · Estable" : ""}.</p>}
      {capabilities && !(isolation && capabilities.local_transcriber) && <p className="provider-help">{isolation ? 'La pista aislada' : 'El audio'} se enviará a {capabilities.transcriber}
        {remoteIsolation ? ` y a los separadores que hagan falta (${capabilities.separator}).` : '.'}
        {remoteIsolation && capabilities.original_transcriber &&
          ` Si falla el aislamiento, el audio original se enviará a ${capabilities.original_transcriber}.`}
        {' Usa grabaciones que puedas compartir.'}</p>}
      {error && <p className="notice error" role="alert">{error}</p>}
      {source === 'youtube' && error && <button className="text-button" type="button"
        onClick={() => { setSource('file'); setError(''); }}>Usar archivo de audio</button>}
      <button className="button primary submit" disabled={!(source === 'file' ? file : video) || sending || !capabilities}>
        {sending ? (source === 'file' ? 'Subiendo audio…' : 'Solicitando importación…') : 'Crear tablatura'}<ArrowUpRight size={18} />
      </button>
    </form>
  </section>;
}

function App() {
  const [isolationModels, setIsolationModels] = useState<IsolationModel[]>([]);
  const [isolating, setIsolating] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [current, setCurrent] = useState<Job | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [changing, setChanging] = useState<string | null>(null);
  const navigation = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    request<Job[]>('/jobs', { signal: controller.signal }).then(setJobs).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const stop = new AbortController();
    request<IsolationModel[]>('/isolation/models', { signal: stop.signal }).then(setIsolationModels).catch(() => undefined);
    return () => stop.abort();
  }, []);

  const receive = (job: Job) => {
    setCurrent(job);
    setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)].sort((a, b) => b.created - a.created));
  };
  const id = current?.id;
  const running = current && current.status !== 'ready' && current.status !== 'failed';
  useEffect(() => {
    if (!id || !running) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const poll = async () => {
      try {
        const job = await request<Job>(`/jobs/${id}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        receive(job);
        setError('');
        if (job.status === 'ready' || job.status === 'failed') return;
      } catch {
        if (controller.signal.aborted) return;
        setError('Se perdió la conexión. Volveremos a consultar el progreso.');
      }
      timer = window.setTimeout(() => void poll(), 900);
    };
    timer = window.setTimeout(() => void poll(), 400);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, running]);

  const open = async (job: Job) => {
    const token = ++navigation.current;
    setLoading(true);
    setError('');
    try {
      const selected = await request<Job>(`/jobs/${job.id}`);
      if (token === navigation.current) {
        setIsolating(false);
        receive(selected);
        window.scrollTo(0, 0);
      }
    } catch (reason) {
      if (token === navigation.current) setError((reason as Error).message);
    } finally { if (token === navigation.current) setLoading(false); }
  };
  const reset = () => {
    navigation.current += 1;
    setIsolating(false);
    setLoading(false);
    setCurrent(null);
    setError('');
  };

  const retry = async (job: Job) => {
    const token = ++navigation.current;
    setChanging(job.id);
    setError('');
    try {
      const queued = await request<Job>(`/jobs/${job.id}/retry`, { method: 'POST' });
      if (token === navigation.current) receive(queued);
    } catch (reason) { setError((reason as Error).message); }
    finally { setChanging(null); }
  };

  const remove = async (job: Job) => {
    if (!window.confirm(`¿Eliminar «${titleFor(job.name)}», su audio y su tablatura?`)) return;
    setChanging(job.id);
    setError('');
    try {
      await request<void>(`/jobs/${job.id}`, { method: 'DELETE' });
      setJobs(previous => previous.filter(item => item.id !== job.id));
      setCurrent(previous => previous?.id === job.id ? null : previous);
    } catch (reason) { setError((reason as Error).message); }
    finally { setChanging(null); }
  };

  return <>
    <header className="site-header"><div className="header-inner">
      <button className="brand" onClick={reset} aria-label="Riffly, inicio"><Guitar size={25} weight="fill" /> Riffly<span>.</span></button>
      {isolationModels.length > 0 && <button className="button new-button" onClick={() => setIsolating(value => !value)}>
        {isolating ? 'Volver al estudio' : 'Aislamiento local'}
      </button>}
      <button className="button new-button" onClick={reset}><Plus size={19} /> Nueva transcripción</button>
    </div></header>
    <main className={current?.status === 'ready' && current.score ? 'score-page' : undefined}>
      {error && <p className="notice error" role="alert">{error}</p>}
      {isolating ? <IsolationPanel models={isolationModels} source={current?.status === 'ready' ? current : null}
        onTranscription={job => { setIsolating(false); receive(job); }} />
        : loading ? <p role="status" className="notice">Abriendo la transcripción…</p>
        : !current ? <Upload onJob={receive} />
        : current.status === 'ready' && current.score ? <Suspense fallback={<p role="status" className="notice">Cargando la tablatura…</p>}>
          <Editor key={current.id} job={{ ...current, score: current.score }} onSave={receive} />
        </Suspense>
        : <section className="progress-view">
          <p className="eyebrow">{trackNames[current.track]}</p>
          <h1>{titleFor(current.name)}</h1>
          {(current.elapsed !== null || running) &&
            <p className="workspace-meta">Tiempo transcurrido · <time>{timecode(current.elapsed ?? 0)}</time></p>}
          <div className="progress-status" role="status"><h2>{stageNames[current.status]}</h2>
            {current.detail && <p>{current.detail}</p>}
            {current.warning && <p>{current.warning}</p>}
            {current.error ? <p>{current.error}</p> : <>
              <progress max={100} value={current.progress} aria-label="Progreso de transcripción" />
              {current.eta != null && <p>Tiempo restante aproximado · <time>{timecode(Math.ceil(current.eta))}</time></p>}
              <p>El trabajo se ejecuta en segundo plano. Puedes volver a abrirlo desde el historial.</p>
            </>}
          </div>
          <div className="job-actions">
            {current.status === 'failed' && <button className="button primary"
              onClick={() => void retry(current)} disabled={changing !== null}>
              {changing === current.id ? 'Reintentando…' : 'Reintentar transcripción'}
            </button>}
            <button className="button secondary" onClick={reset}>
              {current.origin && current.status === 'failed' ? 'Subir audio manualmente' : 'Volver al estudio'}
            </button>
          </div>
        </section>}
      {jobs.length > 0 && <section className="history" aria-label="Historial">
        <h2>Historial de transcripciones</h2>
        <ul>{jobs.map(job => <li key={job.id}><button className="history-entry" onClick={() => void open(job)}
          aria-current={job.id === id ? 'true' : undefined}>
          <FileAudio size={22} />
          <span className="history-details"><strong>{titleFor(job.name)}</strong>
            <small>
              <time dateTime={new Date(job.created * 1000).toISOString()}>
                {new Date(job.created * 1000).toLocaleDateString('es-ES', { dateStyle: 'medium' })}
              </time>
              {job.duration !== null && <> · {timecode(Math.round(job.duration))}</>}
              {' · '}{trackNames[job.track]}
            </small>
            {job.status === 'ready' && <small>
              {job.isolated_by ?? 'Sin aislamiento'} · {job.transcribed_by ?? 'Transcriptor sin registrar'}
            </small>}
          </span>
          <span className="history-stage">{stageNames[job.status]}</span><ArrowUpRight size={18} />
        </button>{(job.status === 'failed' || job.status === 'ready') && <button className="history-delete"
          type="button" aria-label={`Eliminar ${titleFor(job.name)}`} onClick={() => void remove(job)} disabled={changing !== null}>
          <Trash size={20} />
        </button>}</li>)}</ul>
      </section>}
    </main>
    <footer><span>Riffly</span><a href="/privacidad.html">Privacidad y condiciones</a></footer>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
