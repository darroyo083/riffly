import { useState, type FormEvent } from 'react';
import { defaultFingering, request, tuningPresets, type Draft, type FingeringSettings, type Instrument, type Job, type Mode } from './model';

const modes: Record<Mode, string> = {
  auto: 'Auto', beginner: 'Beginner', authentic: 'Authentic', solo: 'Solo', rhythm: 'Rhythm',
};

export function FingeringPanel({ job, draft, busy, onBusy, onResult }: {
  job: Job;
  draft: Draft;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onResult: (score: Draft) => void;
}) {
  const initial = draft.fingering ?? defaultFingering(job.track);
  const presets = tuningPresets[job.track === 'bass' ? 'bass' : 'guitar'];
  const [mode, setMode] = useState(initial.mode);
  const [instrument, setInstrument] = useState(initial.instrument);
  const [tuning, setTuning] = useState(initial.tuning.join(','));
  const [preset, setPreset] = useState(() => {
    const index = presets.findIndex(item => item.pitches.join(',') === tuning);
    return index === -1 ? 'custom' : String(index);
  });
  const [source, setSource] = useState<'draft' | 'original'>('draft');
  const [error, setError] = useState('');

  const regenerate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const values = tuning.split(',').map(pitch => pitch.trim());
    const pitches = values.map(Number);
    if (values.some(pitch => !/^\d+$/.test(pitch)) ||
        (instrument === 'bass' ? pitches.length < 4 || pitches.length > 6 : pitches.length !== 6) ||
        pitches.some(pitch => pitch < (instrument === 'bass' ? 16 : 24) || pitch > 76)) {
      setError('Introduce las alturas MIDI de las cuerdas, de la más aguda a la más grave.');
      return;
    }
    setError('');
    onBusy(true);
    try {
      const settings: FingeringSettings = { mode, instrument, tuning: pitches };
      onResult(await request<Draft>(`/jobs/${job.id}/fingering`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision: job.revision, settings, source, draft }),
      }));
    } catch (reason) { setError((reason as Error).message); }
    finally { onBusy(false); }
  };

  return <form className="note-form fingering-form" onSubmit={regenerate} aria-label="Regenerar digitación">
    <label>Modo<select aria-label="Modo de digitación" value={mode} onChange={event => setMode(event.target.value as Mode)}>
      {Object.entries(modes).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
    </select></label>
    <label>Instrumento<select value={instrument} onChange={event => setInstrument(event.target.value as Instrument)}>
      {job.track === 'bass' ? <option value="bass">Bajo</option> : <>
        <option value="electric">Guitarra eléctrica</option><option value="acoustic">Guitarra acústica</option>
      </>}
    </select></label>
    <label>Afinación<select aria-label="Afinación" value={preset} onChange={event => {
      const value = event.target.value;
      setPreset(value);
      if (value !== 'custom') setTuning(presets[Number(value)].pitches.join(','));
    }}>
      {presets.map((item, index) => <option key={item.name} value={index}>{item.name}</option>)}
      <option value="custom">Personalizada</option>
    </select></label>
    {preset === 'custom' && <label>Cuerdas en MIDI (aguda a grave)
      <input type="text" value={tuning} onChange={event => setTuning(event.target.value)} />
    </label>}
    {job.has_detections && <label>Notas de partida<select value={source} onChange={event => setSource(
      event.target.value as 'draft' | 'original'
    )}>
      <option value="draft">Borrador actual</option><option value="original">Detección original</option>
    </select></label>}
    <button className="button secondary" disabled={busy}>{busy ? 'Calculando…' : 'Regenerar digitación'}</button>
    {source === 'original' && <small className="fingering-help">La vista previa sustituirá las ediciones de notas.</small>}
    {error && <p className="notice error fingering-help" role="alert">{error}</p>}
  </form>;
}
