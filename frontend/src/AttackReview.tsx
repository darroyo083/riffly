import { useState, type RefObject } from 'react';
import { request, type Draft, type Job } from './model';

type Kind = 'added' | 'omitted' | 'shifted';
type Change = { kind: Kind; pitch: number; start: number; end: number; original_start?: number; delta_ms?: number };
type Report = { original_count: number; current_count: number; matched: number; added: number; omitted: number; shifted: number; changes: Change[] };
const labels: Record<Kind, string> = { added: 'Añadida', omitted: 'Omitida', shifted: 'Desplazada' };
const pitches = ['Do','Do#','Re','Re#','Mi','Fa','Fa#','Sol','Sol#','La','La#','Si'];
const pitchName = (n: number) => pitches[n % 12] + (Math.floor(n/12)-1);
const pageSize = 20;

export function AttackReview({job,draft,audio,busy}: {job:Job; draft:Draft; audio:RefObject<HTMLAudioElement|null>; busy:boolean}) {
  const [report,setReport]=useState<{draft:Draft;revision:number;data:Report}|null>(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState('');
  const [filter,setFilter]=useState<'all'|Kind>('all');
  const [page,setPage]=useState(0);
  const current=report?.draft===draft && report.revision===job.revision ? report.data : null;
  const changes=current?.changes.filter(n=>filter==='all'||n.kind===filter)??[];
  async function compare() {
    setLoading(true);setError('');setPage(0);
    try {
      const data=await request<Report>(`/jobs/${job.id}/attack-review`,{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:job.revision,draft})
      });
      setReport({draft,revision:job.revision,data});
    } catch (reason) {setError((reason as Error).message);}
    finally {setLoading(false);}
  }
  return <section className="attack-review" aria-label="Comparar ataques">
    <div className="attack-review-header"><div><h3>Revisar cambios de notas</h3>
      <p>Compara este borrador con la detección original por altura y tiempo, no por cuerda. No modifica la tablatura.</p></div>
      <button type="button" className="button secondary" disabled={busy||loading} onClick={()=>void compare()}>
        {loading?'Comparando…':current?'Volver a comparar':'Comparar con la detección original'}</button>
    </div>
    {error&&<p className="notice error" role="alert">{error}</p>}
    {report&&!current&&<p className="notice">El borrador ha cambiado. Vuelve a comparar para actualizar la lista.</p>}
    {current&&<>
      <p className="attack-review-summary" role="status">{current.matched} coincidencias · {current.added} añadidas · {current.omitted} omitidas · {current.shifted} desplazadas (15–50 ms)</p>
      <p>Las diferencias no son errores confirmados: pueden deberse al modelo, la digitación o tus ediciones.</p>
      <label className="compact">Mostrar<select aria-label="Filtrar cambios de notas" value={filter} onChange={event=>{setFilter(event.target.value as typeof filter);setPage(0);}}>
        <option value="all">Todos</option><option value="added">Añadidas</option><option value="omitted">Omitidas</option><option value="shifted">Desplazadas</option>
      </select></label>
      {changes.length===0 ? <p>No hay diferencias en esta categoría.</p> : <div className="note-list"><table><thead><tr><th>Tipo</th><th>Altura</th><th>Inicio</th><th>Escuchar</th></tr></thead>
        <tbody>{changes.slice(page*pageSize,(page+1)*pageSize).map((n,i)=><tr key={page*pageSize+i}>
          <td>{labels[n.kind]}{n.kind==='shifted'&&` (${n.delta_ms!>0?'+':''}${n.delta_ms} ms)`}</td><td>{pitchName(n.pitch)}</td><td className="tabular">{n.start.toFixed(2)} s</td>
          <td><button className="text-button" onClick={()=>{if(audio.current){audio.current.pause();audio.current.currentTime=Math.max(0,n.start-.15);}}}>Ir al audio</button></td>
        </tr>)}</tbody></table>
        {changes.length>pageSize&&<nav className="pagination" aria-label="Páginas de cambios"><button className="button secondary" disabled={!page} onClick={()=>setPage(page-1)}>Anterior</button><span>{page+1} / {Math.ceil(changes.length/pageSize)}</span><button className="button secondary" disabled={(page+1)*pageSize>=changes.length} onClick={()=>setPage(page+1)}>Siguiente</button></nav>}
      </div>}
    </>}
  </section>;
}
