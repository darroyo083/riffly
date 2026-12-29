import { DownloadSimple, FloppyDisk, Plus, Trash } from '@phosphor-icons/react';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { defaultFingering, links, request, techniqueNames, timecode, titleFor, trackNames, type Draft, type Job, type Note, type Technique } from './model';
import { FingeringPanel } from './FingeringPanel';
import { AttackReview } from './AttackReview';
import { exportScore, parseParts, parseScore, type NotationMode } from './notation';
import { ScoreView } from './ScoreView';
import { Transport } from './Transport';
import { Cover, describe } from './Library';
import { soloPass } from './soloPass';

import { positions, withoutNote } from './corrections';

type Frame = { score: Draft; regenerated?: Draft };
const pageSize = 25;

export function Editor({ job, onSave }: { job: Job & { score: Draft }; onSave: (job: Job) => void }) {
  const [frame, setFrame] = useState<Frame>({score: job.score});
  const combined = frame.score;
  const [past, setPast] = useState<Frame[]>([]);
  const [future, setFuture] = useState<Frame[]>([]);
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<Note | null>(null);
  const savedScore = useRef(job.score);
  const dirty = savedScore.current !== combined;
  const [view, setView] = useState('combined');
  const [review, setReview] = useState<{ source: Draft; score: Draft } | null>(null);
  const [classic,setClassic] = useState<{ source: Draft; score: Draft } | null>(null);
  const practice = view === 'review' || view === 'lower' || view === 'upper';
  const preview = useMemo(() => {
    if (view === 'classic' && classic?.source === combined) return classic.score;
    if (!practice || !review || review.source !== combined) return null;
    return view === 'review' ? review.score : soloPass(review.score, view === 'upper' ? 'upper' : 'lower').draft;
  }, [practice, review, classic, combined, view]);
  const draft = preview ?? job.parts?.[Number(view)] ?? combined;
  const all = view === 'all' && job.parts;
  const readOnly = view !== 'combined';
  const [saving, setSaving] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [page, setPage] = useState(0);
  const [edit, setEdit] = useState<{ index: number; note: Note } | null>(null);
  const [zoom, setZoom] = useState(1.05);
  const [notation, setNotation] = useState<NotationMode>('practice');
  const [follow, setFollow] = useState(true);
  const [showEditor, setShowEditor] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const workspace = useRef<HTMLElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const title = titleFor(job.name);
  const duration = job.duration ?? 0;
  const strings = (draft.fingering ?? defaultFingering(job.track)).tuning.length;
  const busy = saving || regenerating;
  const switchView = async (next: string) => {
    if (next === 'classic' ? classic?.source !== combined :
        ['review', 'lower', 'upper'].includes(next) && review?.source !== combined) {
      setRegenerating(true);
      setError('');
      try {
        const score = await request<Draft>(`/jobs/${job.id}/practice${next === 'classic' ? '?timbre=false' : ''}`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(combined),
        });
        if (next === 'classic') setClassic({source: combined, score});
        else setReview({ source: combined, score });
      } catch (reason) { setError((reason as Error).message); return; }
      finally { setRegenerating(false); }
    }
    setEdit(null);
    setPicked(null);
    setPicking(false);
    setView(next);
  };
  const hasTone = job.has_isolated && (combined.fingering ?? defaultFingering(job.track)).instrument === 'electric';
  const canReview = job.track !== 'bass' && ['auto', 'solo'].includes((combined.fingering ?? defaultFingering(job.track)).mode);
  const parsed = useMemo(() => {
    try { return { score: all ? parseParts(all, duration, title) : parseScore(draft, job.track, duration, title, notation), failed: false }; }
    catch { return { score: null, failed: true }; }
  }, [draft, duration, job.track, title, notation, all]);

  useEffect(() => {
    const changed = () => setFullscreen(document.fullscreenElement === workspace.current);
    document.addEventListener('fullscreenchange', changed);
    return () => document.removeEventListener('fullscreenchange', changed);
  }, []);

  const exitFullscreen = useCallback(() => {
    if (document.fullscreenElement === workspace.current && document.fullscreenElement) {
      void document.exitFullscreen().catch(() => undefined);
    }
    setExpanded(false);
  }, []);

  const toggleFullscreen = useCallback(() => {
    if (fullscreen || expanded) {
      exitFullscreen();
      return;
    }
    const element = workspace.current;
    if (!element) return;
    if (element.requestFullscreen) void element.requestFullscreen().catch(() => setExpanded(true));
    else setExpanded(true);
  }, [expanded, exitFullscreen, fullscreen]);

  useEffect(() => {
    if (!expanded) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previous; };
  }, [expanded]);
  function restore(next: Frame) {
    setFrame(next);
    setPicked(null);
    setEdit(null);
    setNotice('');
    setError('');
    setPage(p => Math.max(0, Math.min(p, Math.ceil(next.score.notes.length / pageSize) - 1)));
  }
  function update(score: Draft, regenerated = frame.regenerated) {
    setPast([...past.slice(-49), frame]);
    setFuture([]);
    restore({score, regenerated});
  }
  function travel(redo: boolean) {
    const stack = redo ? future : past;
    if (!stack.length || busy || readOnly || edit) return;
    (redo ? setFuture : setPast)(stack.slice(0, -1));
    (redo ? setPast : setFuture)(items => [...items, frame]);
    restore(stack[stack.length - 1]);
  }
  function remove(note: Note) {
    update({...draft, notes: withoutNote(draft.notes, note)});
  }
  function move(string: number) {
    if (!picked) return;
    const target = alternatives.find(p => p.string === string);
    if (!target) return;
    const moved = {...picked, ...target};
    const notes = draft.notes.map(n => n === picked ? moved : n)
      .sort((a,b) => a.start - b.start || a.string - b.string);
    update({...draft, notes});
    setPicked(moved);
  }
  const alternatives = picked ? positions(combined.notes, picked,
    (combined.fingering ?? defaultFingering(job.track)).tuning) : [];
  useEffect(() => {
    function key(event: KeyboardEvent) {
      if (busy || readOnly || edit || event.defaultPrevented ||
        (event.target as HTMLElement)?.closest?.('input,textarea,select,[contenteditable=true]')) return;
      const k = event.key.toLowerCase();
      if ((event.ctrlKey || event.metaKey) && (k === 'z' || k === 'y')) {
        event.preventDefault();
        travel(event.shiftKey || k === 'y');
      } else if (picked && k === 'delete' && !event.repeat) {
        event.preventDefault();
        remove(picked);
      }
    }
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });

  const updateEditedNote = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!edit) return;
    const { note, index } = edit;
    if (note.end <= note.start) {
      setError('El final de la nota debe estar después del inicio.');
      return;
    }
    if (draft.notes.some((item, position) => position !== index &&
      item.string === note.string && item.start < note.end && note.start < item.end)) {
      setError('Ya hay una nota en esa cuerda durante ese intervalo.');
      return;
    }
    const notes = [...draft.notes];
    if (index < 0) notes.push(note);
    else notes[index] = note;
    notes.sort((a, b) => a.start - b.start || a.string - b.string);
    update({ ...draft, notes });
    setPage(Math.floor(notes.indexOf(note) / pageSize));
    setEdit(null);
    setError('');
  };

  const save = async () => {
    setError('');
    setSaving(true);
    try {
      const saved = await request<Job>(`/jobs/${job.id}/score`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...draft, revision: job.revision, regenerated: frame.regenerated }),
      });
      onSave({ ...saved, parts: job.parts });
      savedScore.current = combined;
      setFrame({score: combined});
      setPast(items => items.map(({score}) => ({score})));
      setFuture(items => items.map(({score}) => ({score})));
      setNotice('Cambios guardados.');
    } catch (reason) { setError((reason as Error).message); }
    finally { setSaving(false); }
  };

  const download = (format: 'gp' | 'mid') => {
    if (!parsed.score) return;
    try {
      const score = all || notation === 'precise' ? parsed.score : parseScore(draft, job.track, duration, title);
      const bytes = Uint8Array.from(exportScore(score, format));
      const url = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }));
      const link = document.createElement('a');
      link.href = url;
      const suffix = view === 'lower' ? ' · Línea grave' : view === 'upper' ? ' · Línea aguda' :
        view === 'review' ? ' · Revisada' : view === 'classic' ? ' · Clásica' : '';
      link.download = `${title}${suffix}.${format}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { setError('No se pudo exportar la tablatura.'); }
  };

  return <section ref={workspace} className={expanded ? 'practice-workspace expanded' : 'practice-workspace'}
    aria-label="Estudio de tablatura">
    <header className="workspace-heading">
      <Cover name={title}/><div><p className="eyebrow">{describe(title).artist || trackNames[job.track]}</p><h1>{describe(title).title}</h1>
        <p className="workspace-meta">{all ? all.reduce((n, part) => n + part.notes.length, 0) : draft.notes.length} notas · {timecode(Math.round(duration))} · {draft.bpm} BPM
          {job.elapsed !== null && <> · Procesada en {timecode(job.elapsed)}</>}</p>
        <p className="workspace-meta engine-meta">
          {[job.isolated_by, job.transcribed_by || 'Transcriptor sin registro'].filter(Boolean).join(' · ')}
        </p></div>
      <div className="export-actions">
        <button className="button secondary" onClick={() => download('mid')} disabled={!parsed.score || (!all && !draft.notes.length)}><DownloadSimple /> MIDI</button>
        <button className="button primary" onClick={() => download('gp')} disabled={!parsed.score || (!all && !draft.notes.length)}><DownloadSimple /> Guitar Pro</button>
      </div>
    </header>
    {job.origin && <p className="workspace-meta">
      <a href={`https://www.youtube.com/watch?v=${job.origin.video_id}&t=${Math.floor(job.origin.start)}s`}
        target="_blank" rel="noreferrer">Ver en YouTube</a>
      {' · '}{timecode(job.origin.start)}–{timecode(job.origin.end)}
      {job.origin.credit && job.origin.license_url && <> · <a href={job.origin.license_url}
        target="_blank" rel="noreferrer">{job.origin.credit}</a></>}
    </p>}
    {job.reused && <p className="notice" role="status">Se ha recuperado una transcripción anterior de este fragmento.</p>}
    {(job.parts || canReview) && <label className="compact">Tablatura
        <select value={view} disabled={busy || Boolean(edit)} onChange={event => void switchView(event.target.value)} aria-label="Pista de tablatura">
          <option value="combined">Mezcla editable</option>
          {canReview && <>
            <option value="review">{hasTone ? 'Revisada por timbre' : 'Digitación revisada'}</option>
            {hasTone && <option value="classic">Revisión clásica</option>}
            <option value="lower">Línea grave</option>
            <option value="upper">Línea aguda</option>
          </>}
          {job.parts && <option value="all">Todas las guitarras</option>}
          {job.parts?.map((_, i) => <option key={i} value={i}>Guitarra {i+1}</option>)}
        </select>
    </label>}
    <div className="practice-toolbar" ref={toolbar}>
      <Transport view={practice ? 'combined' : view} job={job} audio={audio} onError={setError}
        onFullscreen={toggleFullscreen} onExitFullscreen={exitFullscreen} />
      <div className="score-tools" aria-label="Vista de tablatura">
        <label className="compact">Notación<select value={notation} aria-label="Notación"
          onChange={event => setNotation(event.target.value as NotationMode)}>
          <option value="practice">Práctica</option><option value="precise">Precisa</option>
        </select></label>
        <label className="compact">Zoom<select value={zoom} aria-label="Zoom" onChange={event => setZoom(Number(event.target.value))}>
          {[0.75, 0.9, 1.05, 1.2, 1.4, 1.65].map(value => <option key={value} value={value}>{Math.round(value * 100)} %</option>)}
        </select></label>
        <label className="check"><input type="checkbox" checked={follow} onChange={event => setFollow(event.target.checked)} />
          Seguir cursor</label>
        <div className="view-actions">
          <button type="button" className="toolbar-button" onClick={toggleFullscreen} aria-pressed={fullscreen || expanded}>
            {fullscreen || expanded ? 'Salir de pantalla completa' : 'Pantalla completa'}
          </button>
          <button type="button" className="toolbar-button" disabled={readOnly} onClick={() => setShowEditor(value => !value)}
            aria-controls="note-editor" aria-expanded={showEditor}>{showEditor ? 'Ocultar editor' : 'Mostrar editor'}</button>
          <details className="shortcut-help"><summary>Atajos</summary>
            <dl>
              <div><dt><kbd>Supr</kbd></dt><dd>Eliminar nota seleccionada</dd></div>
              <div><dt><kbd>Ctrl / ⌘ Z</kbd></dt><dd>Deshacer · con Mayús para rehacer</dd></div>
              <div><dt><kbd>Espacio</kbd></dt><dd>Reproducir o pausar</dd></div>
              <div><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>Saltar 5 s</dd></div>
              <div><dt><kbd>↑</kbd> <kbd>↓</kbd></dt><dd>Ajustar velocidad</dd></div>
              <div><dt><kbd>L</kbd></dt><dd>Repetir</dd></div>
              <div><dt><kbd>F</kbd> <kbd>Esc</kbd></dt><dd>Pantalla completa</dd></div>
            </dl>
          </details>
        </div>
      </div>
      {!readOnly && <div className="note-tools">
        <button className="toolbar-button" disabled={busy || !!edit} aria-pressed={picking}
          onClick={() => { audio.current?.pause(); setPicking(!picking); setPicked(null); }}>
          {picking ? 'Salir de edición' : 'Editar en tab'}
        </button>
        {picking && (picked ? <>
          <span aria-live="polite">{picked.start.toFixed(2)} s · C{picked.string} · T{picked.fret}</span>
          <select aria-label="Mover sin cambiar la altura" disabled={busy || !!edit || !alternatives.length}
            value="" onChange={event => move(Number(event.target.value))}>
            <option value="" disabled>{alternatives.length ? 'Misma nota en…' : 'Sin otra posición libre'}</option>
            {alternatives.map(p => <option key={p.string} value={p.string}>Cuerda {p.string} · traste {p.fret}</option>)}
          </select>
          <button className="toolbar-button" disabled={busy || !!edit} onClick={() => remove(picked)}>Eliminar nota</button>
        </> : <span>Toca un traste para corregirlo</span>)}
        <button className="toolbar-button" disabled={busy || !!edit || !past.length} onClick={() => travel(false)}>Deshacer</button>
        <button className="toolbar-button" disabled={busy || !!edit || !future.length} onClick={() => travel(true)}>Rehacer</button>
        {dirty && <button className="button primary" disabled={busy || !!edit} onClick={() => void save()}>Guardar cambios</button>}
      </div>}
    </div>
    {job.warning && <p className="notice" role="status">{job.warning}</p>}
    {preview && <p className="notice" role="status">
      {view === 'review' || view === 'classic' ? 'Se conservan todas las notas y sus tiempos.' :
        `Arreglo de práctica con ${combined.notes.length - preview.notes.length} notas omitidas. Puede combinar guitarras.`}
      {' '}La exportación usa esta vista. El audio y la mezcla editable se conservan.
    </p>}
    {Boolean(draft.unplaced_notes) && <p className="notice" role="status">
      {draft.unplaced_notes} notas quedaron fuera de esta digitación.
      {draft.out_of_range_notes == null
        ? job.has_detections && ' Regenera desde la detección original para ver el desglose.'
        : ` ${draft.out_of_range_notes} fuera del registro de la afinación y ${(draft.unplaced_notes ?? 0) - draft.out_of_range_notes} por conflicto entre notas simultáneas.`}
    </p>}
    {Boolean(draft.unplaced_techniques) && <p className="notice" role="status">
      {draft.unplaced_techniques} técnicas de enlace quedaron sin una cuerda común compatible.
    </p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {parsed.failed && <p className="notice error" role="alert">La notación no pudo construirse a partir del borrador.</p>}
    {!draft.notes.length && <p className="notice">No se detectaron notas para esta pista. Puedes añadirlas o probar otra configuración.</p>}
    {parsed.score && <ScoreView score={parsed.score} audio={audio} workspace={workspace} toolbar={toolbar}
      zoom={zoom} follow={follow} onError={setError}
      onPick={picking && !readOnly ? note => {
        if (!busy && !edit && combined.notes.includes(note)) { setPicked(note); setError(''); }
      } : undefined} />}
    <section id="note-editor" hidden={readOnly || !showEditor} className="editor" aria-label="Edición de tablatura">
      <div className="editor-heading">
        <div><h2>Editar tablatura</h2><p>Las correcciones guardadas se conservan como referencia local. No se usan para entrenar modelos.</p></div>
        <div className="editor-actions">
          <label className="compact">BPM <input type="number" aria-label="Tempo en BPM" min="40" max="240"
            key={draft.bpm} disabled={busy} defaultValue={draft.bpm} onBlur={event => {
              const next = Number(event.currentTarget.value);
              if (Number.isInteger(next) && next >= 40 && next <= 240) update({ ...draft, bpm: next });
              else event.currentTarget.value = String(draft.bpm);
            }} /></label>
          <button className="button secondary" disabled={busy} onClick={() => {
            const start = Math.min(Math.max(0, duration - 0.1), audio.current?.currentTime ?? 0);
            setEdit({ index: -1, note: { start, end: Math.min(start + 0.25, duration), string: 1, fret: 0, bend: 0, confidence: 1 } });
          }}><Plus /> Añadir nota</button>
          <button className="button primary" disabled={!dirty || busy || !!edit} onClick={() => void save()}><FloppyDisk /> Guardar</button>
        </div>
      </div>
      <FingeringPanel job={job} draft={draft} busy={busy} onBusy={setRegenerating} onResult={score => {
        update(score, score);
        setEdit(null);
        setPage(0);
        setError('');
        setNotice('Digitación regenerada. Guarda los cambios para conservarla.');
      }} />
      {job.has_detections && <AttackReview job={job} draft={draft} audio={audio} busy={busy || Boolean(edit)} />}
      {notice && <p className="notice" role="status">{notice}</p>}
      {edit && <form className="note-form" onSubmit={updateEditedNote}>
        {([
          ['start', 'Inicio (s)', 0, duration, 'any'],
          ['end', 'Final (s)', 0, duration, 'any'],
          ['string', 'Cuerda', 1, strings, 1],
          ['fret', 'Traste', 0, 24, 1],
          ['bend', 'Bend (semitonos)', 0, 4, 1],
        ] as const).map(([field, label, min, max, step]) => <label key={field}>{label}
          <input required type="number" min={min} max={max} step={step} defaultValue={edit.note[field]}
            key={`${edit.index}-${field}`} onChange={event => {
              const value = Number(event.target.value);
              setEdit(current => current && ({ ...current, note: { ...current.note, [field]: value } }));
            }} />
        </label>)}
        <label>Técnica hacia la siguiente nota
          <select value={edit.note.techniques?.find(tech => links.includes(tech)) ?? ''} onChange={event => {
            const technique = event.target.value as Technique | '';
            setEdit(current => current && ({ ...current, note: { ...current.note, techniques: [
              ...(current.note.techniques ?? []).filter(tech => !links.includes(tech)),
              ...(technique ? [technique] : []),
            ] } }));
          }}>
            <option value="">Ninguna</option>
            {links.map(tech => <option key={tech} value={tech}>{techniqueNames[tech]}</option>)}
          </select>
        </label>
        {(['vibrato', 'palm_mute'] as const).map(tech => <label className="check" key={tech}>
          <input type="checkbox" checked={edit.note.techniques?.includes(tech) ?? false}
            onChange={event => {
              const add = event.target.checked;
              setEdit(current => current && ({ ...current, note: { ...current.note, techniques: [
                ...(current.note.techniques ?? []).filter(effect => effect !== tech), ...(add ? [tech] : []),
              ] } }));
            }} />{techniqueNames[tech]}
        </label>)}
        <button className="button primary" type="submit" disabled={busy}>Aplicar nota</button>
        <button className="button secondary" type="button" onClick={() => setEdit(null)}>Cancelar</button>
      </form>}
      {draft.notes.length > 0 && <div className="note-list">
        <table><thead><tr><th>Inicio</th><th>Duración</th><th>Cuerda</th><th>Traste</th><th>Bend</th><th>Técnicas</th><th>Acciones</th></tr></thead>
          <tbody>{draft.notes.slice(page * pageSize, (page + 1) * pageSize).map((note, row) => {
            const index = page * pageSize + row;
            return <tr key={index}><td><button className="text-button tabular" aria-label={`Ir a ${note.start.toFixed(2)} segundos`}
              onClick={() => { if (audio.current) audio.current.currentTime = note.start; }}>{note.start.toFixed(2)} s</button></td>
              <td className="tabular">{(note.end - note.start).toFixed(2)} s</td><td>{note.string}</td><td>{note.fret}</td><td>{note.bend || '—'}</td>
              <td>{note.techniques?.map(tech => techniqueNames[tech]).join(', ') || '—'}</td>
              <td><button className="text-button" disabled={busy} onClick={() => setEdit({ index, note })}>Editar</button>
                <button className="icon-button" disabled={busy} aria-label={`Eliminar nota ${index + 1}`} onClick={() => {
                  remove(note);
                }}><Trash size={16} /></button></td></tr>;
          })}</tbody></table>
        {draft.notes.length > pageSize && <nav className="pagination" aria-label="Páginas de notas">
          <button className="button secondary" disabled={!page} onClick={() => setPage(page - 1)}>Anterior</button>
          <span>{page + 1} / {Math.ceil(draft.notes.length / pageSize)}</span>
          <button className="button secondary" disabled={(page + 1) * pageSize >= draft.notes.length}
            onClick={() => setPage(page + 1)}>Siguiente</button>
        </nav>}
      </div>}
    </section>
  </section>;
}
