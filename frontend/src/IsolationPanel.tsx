import { useEffect, useState, type FormEvent } from 'react';
import { request, timecode, titleFor, type Job } from './model';

export interface IsolationModel {
  id: string;
  label: string;
  device: 'cpu' | 'cuda';
  stems: string[];
}

interface IsolationJob {
  id: string;
  name: string;
  model: string;
  status: 'queued' | 'running' | 'ready' | 'failed';
  progress: number;
  elapsed: number | null;
  eta: number | null;
  error: string | null;
  stems: string[];
}

const stemNames: Record<string, string> = {
  guitar: 'Guitarra', bass: 'Bajo', drums: 'Batería', vocals: 'Voz', piano: 'Piano', other: 'Otros instrumentos',
};

const stages = { queued: 'En cola', running: 'Aislando instrumentos', ready: 'Listo', failed: 'Falló el aislamiento' };

export function IsolationPanel({ models, source, onTranscription }: {
  models: IsolationModel[];
  source: Job | null;
  onTranscription: (job: Job) => void;
}) {
  const [jobs, setJobs] = useState<IsolationJob[]>([]);
  const [model, setModel] = useState(models[0]?.id ?? '');
  const [file, setFile] = useState<File | null>(null);
  const [useSource, setUseSource] = useState(Boolean(source));
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const historySource = useSource ? source : null;
  const active = jobs.some(job => job.status === 'queued' || job.status === 'running');

  useEffect(() => {
    const stop = new AbortController();
    const refresh = () => request<IsolationJob[]>('/isolation/jobs', { signal: stop.signal })
      .then(setJobs).catch(reason => { if (!stop.signal.aborted) setError(reason.message); });
    void refresh();
    const tick = active ? window.setInterval(() => void refresh(), 1300) : undefined;
    return () => { stop.abort(); window.clearInterval(tick); };
  }, [active]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if ((!historySource && !file) || !model) return;
    setSending(true);
    setError('');
    try {
      let job: IsolationJob;
      if (historySource) {
        job = await request<IsolationJob>('/isolation/from-job', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ job_id: historySource.id, model }),
        });
      } else {
        const form = new FormData();
        form.append('audio', file!);
        form.append('model', model);
        job = await request<IsolationJob>('/isolation/jobs', { method: 'POST', body: form });
      }
      setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)]);
    } catch (reason) { setError((reason as Error).message); }
    finally { setSending(false); }
  };

  const transcribe = async (job: IsolationJob, stem: string) => {
    setSending(true);
    setError('');
    try {
      onTranscription(await request<Job>(`/isolation/jobs/${job.id}/transcribe`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ stem, track: stem }),
      }));
    } catch (reason) { setError((reason as Error).message); }
    finally { setSending(false); }
  };

  return <section className="isolation-panel">
    <h1>Aislamiento local</h1>
    <form className="setup" onSubmit={submit}>
      {source && <label>Origen<select value={useSource ? 'history' : 'upload'}
        onChange={event => setUseSource(event.target.value === 'history')}>
        <option value="history">{titleFor(source.name)}</option>
        <option value="upload">Subir otro archivo</option>
      </select></label>}
      {!historySource && <label>Archivo de audio<input type="file" accept=".wav,.mp3"
        onChange={event => setFile(event.target.files?.[0] ?? null)} /></label>}
      <label>Modelo<select value={model} onChange={event => setModel(event.target.value)}>
        {models.map(item => <option value={item.id} key={item.id}>{item.label} · {item.device === 'cuda' ? 'GPU' : 'CPU'}</option>)}
      </select></label>
      <button className="button primary" disabled={sending || (!historySource && !file) || !model}>Aislar instrumentos</button>
    </form>
    {error && <p className="notice error" role="alert">{error}</p>}
    {jobs.length > 0 && <h2>Pistas y comparaciones</h2>}
    {jobs.map(job => <article className="isolation-result" key={job.id}>
      <h3>{titleFor(job.name)}</h3>
      <p>{models.find(item => item.id === job.model)?.label ?? job.model} · {job.status === 'running' && !job.progress
        ? 'Cargando modelo' : stages[job.status]}
        {job.elapsed !== null && ` · ${timecode(job.elapsed)} transcurrido`}
        {job.status === 'running' && job.eta !== null && ` · ≈ ${timecode(job.eta)} restante`}
      </p>
      {job.status === 'running' && <progress max={1} value={job.progress} aria-label="Progreso de aislamiento" />}
      {job.error && <p role="alert">{job.error}</p>}
      {job.stems.map(stem => {
        const url = `/api/isolation/jobs/${job.id}/audio/${stem}`;
        return <details key={stem} open={stem === 'guitar' || undefined}>
          <summary>{stemNames[stem] ?? stem}</summary>
          <div className="isolation-track">
            <audio controls preload="none" src={url} aria-label={`Escuchar ${stemNames[stem] ?? stem}`} />
            <a className="button secondary" href={`${url}?download=true`}>Descargar WAV</a>
            {(stem === 'guitar' || stem === 'bass') && <button className="button secondary"
              title="Envía la pista aislada al transcriptor configurado"
              onClick={() => void transcribe(job, stem)} disabled={sending}>Generar tablatura de {stemNames[stem].toLowerCase()}</button>}
          </div>
        </details>;
      })}
    </article>)}
  </section>;
}
