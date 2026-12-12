import { useState } from 'react';
import { ArrowDown, ArrowUp, CaretLeft, CaretRight, Clock, Guitar, Heart, LockSimple,
  MagnifyingGlass, MusicNotes, Play, Plus, SlidersHorizontal, Trash, Waveform } from '@phosphor-icons/react';
import { stageNames, timecode, trackNames, type Stage, type Track } from './model';
import './studio.css';

export type RecordItem = {
  key: string; title: string; track: Track; duration: number | null; bpm: number;
  status: Stage; open: () => void; remove?: () => void; disabled?: boolean;
};

export function describe(raw: string) {
  const clean = raw.replace(/\s*[([［]official (music )?video[)\]］]/ig, '').trim();
  const quoted = clean.match(/^(.+?):\s*["“](.+)["”]$/);
  const split = clean.split(/\s+[-–—]\s+/);
  if (quoted) return { artist: quoted[1], title: quoted[2] };
  if (split.length < 2) return { artist: '', title: clean };
  // Preserve the library's title-first convention unless a known artist is first.
  return /^(Kevin MacLeod|Josh Woodward)$/i.test(split[0])
    ? { artist: split[0], title: split.slice(1).join(' - ') }
    : { title: split[0], artist: split.slice(1).join(' - ') };
}

export function Cover({name}: {name: string}) {
  const title = describe(name).title;
  const index = ['Fuerza Oculta', 'Follow the Road', 'Renacer', 'Clear Air'].indexOf(title);
  const hash = [...title].reduce((a,c) => (31*a+c.charCodeAt(0))>>>0, 0);
  return <span aria-hidden="true" className={'cover art'+(index < 0 ? hash%4 : index)}
    style={index < 0 ? {filter:'hue-rotate('+(hash%360)+'deg)'} : undefined}/>;
}

type HeaderProps = {
  active: 'library' | 'favorites' | 'isolate' | 'new' | 'song';
  home: () => void; favorites: () => void; isolate?: () => void; create?: () => void;
};

export function Header({active, home, favorites, isolate, create}: HeaderProps) {
  return <header className="site-header"><div className="header-inner">
    <button className="brand" onClick={home} aria-label="Riffly, inicio">
      <svg viewBox="0 0 42 36" width="39" height="34" fill="currentColor" aria-hidden="true">
        <path d="M1 22 9 6h6L3 30H1zm6 9L22 1h7L12 35H5zM17 35 33 3h7L24 35zm12-3 10-20h3l-5 15z"/>
      </svg>Riffly
    </button>
    <nav aria-label="Principal">
      <button onClick={home} aria-current={active==='library'?'page':undefined}><MusicNotes/>Biblioteca</button>
      <button onClick={favorites} aria-current={active==='favorites'?'page':undefined}><Heart/>Favoritas</button>
      {isolate && <button aria-label="Aislamiento local" onClick={isolate} aria-current={active==='isolate'?'page':undefined}><SlidersHorizontal/>Aislamiento</button>}
    </nav>
    {create ? <button className="button primary new" onClick={create} aria-label="Nueva transcripción">
      <Plus weight="bold"/>Nueva transcripción</button> : <span className="private"><LockSimple/>Solo lectura</span>}
  </div></header>;
}

const normalize = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
export function Library({items, favorites=false, create}: {items: RecordItem[]; favorites?: boolean; create?: () => void}) {
  const [saved,setSaved] = useState<string[]>(() => {
    try {
      const keys = JSON.parse(localStorage.getItem('riffly.favorites') ?? '[]');
      return Array.isArray(keys) ? keys : [];
    } catch { return []; }
  });
  const [warning,setWarning] = useState(false);
  const [search, setSearch] = useState('');
  const [order,setOrder] = useState('recent');
  const [index,setIndex] = useState(0);
  const list = items.filter(item => !favorites || saved.includes(item.key));
  const ready = list.filter(item => item.status==='ready');
  const at = index % (ready.length || 1);
  const selected = ready[at];
  const info = selected && describe(selected.title);
  const rows = list.filter(item=>normalize(item.title).includes(normalize(search.trim())));
  if (order==='name') rows.sort((a,b)=>describe(a.title).title.localeCompare(describe(b.title).title,'es'));
  if (order==='time') rows.sort((a,b)=>(a.duration??0)-(b.duration??0));
  const favorite = (item: RecordItem) => {
    const active = saved.includes(item.key);
    const label = (active?'Quitar de favoritas ':'Añadir a favoritas ')+describe(item.title).title;
    return <button className="save-track" title={label} aria-label={label} aria-pressed={active} onClick={()=>{
      const next = active ? saved.filter(k=>k!==item.key) : [...saved,item.key];
      setSaved(next);
      try { localStorage.setItem('riffly.favorites',JSON.stringify(next)); } catch { setWarning(true); }
    }}><Heart weight={active?'fill':'regular'}/></button>;
  };
  return <div className="collection">
    {selected && <section className="stage" aria-label="Selección de la biblioteca">
      <div className="stage-copy">
        <p className="stage-label"><Waveform weight="bold"/> {favorites?'Favoritas':'En tu biblioteca'}</p>
        <h1 className={info.title.length>24?'long':''} title={info.title}>{info.title}</h1>
        <p className="artist">{info.artist || trackNames[selected.track]}</p>
        <div className="stage-actions"><button onClick={selected.open}><Play weight="fill"/>Abrir tablatura</button>
          {favorite(selected)}</div>
      </div>
      {ready.length>1 && <div className="slides">
        <button aria-label="Canción anterior" onClick={()=>setIndex((at+ready.length-1)%ready.length)}><CaretLeft weight="bold"/></button>
        <span>{at+1} / {ready.length}</span>
        <button aria-label="Canción siguiente" onClick={()=>setIndex((at+1)%ready.length)}><CaretRight weight="bold"/></button>
      </div>}
    </section>}
    <section className="catalog" aria-label="Historial">
      <div className="catalog-top">
        <h2>{favorites?'Favoritas':'Mis tablaturas'} <span>{list.length}</span></h2>
        <label className="finder"><MagnifyingGlass/><input type="search" aria-label="Buscar en la biblioteca" placeholder="Buscar canción o artista" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        <label className="sorter">{order==='recent'?<ArrowDown/>:<ArrowUp/>}<select aria-label="Ordenar por" value={order} onChange={e=>setOrder(e.target.value)}>
          <option value="recent">Recientes</option><option value="name">Título</option><option value="time">Duración</option>
        </select></label>
      </div>
      {warning && <p role="status">Las favoritas solo estarán disponibles durante esta sesión.</p>}
      {rows.length ? <>
        <div className="catalog-labels" aria-hidden="true"><span>#</span><span>Canción</span><span>Instrumento</span><span>Tempo</span><Clock/><span/></div>
        <ol>{rows.map((item,i)=>{
          const {artist,title}=describe(item.title);
          return <li key={item.key}>
            <button type="button" className="track" onClick={item.open} title={item.title}>
              <span className="track-num">{String(i+1).padStart(2,'0')}</span>
              <span className="song"><Cover name={item.title}/><span><strong>{title}</strong>
                <small>{item.status==='ready' ? artist || trackNames[item.track] : stageNames[item.status]}</small></span></span>
              <span className="instrument"><Guitar/>{trackNames[item.track]}</span>
              <span className="tempo">{item.bpm>0 ? item.bpm+' BPM' : '—'}</span>
              <span className="duration">{item.duration ? timecode(Math.round(item.duration)) : '—'}</span>
            </button>
            <div className="track-actions">{item.status==='ready' && favorite(item)}
              {item.remove && <button className="delete-track" onClick={item.remove} disabled={item.disabled} aria-label={'Eliminar '+item.title} title="Eliminar transcripción"><Trash/></button>}
            </div>
          </li>;
        })}</ol>
      </> : <div className="nothing">{search ? <><p>No se encontraron canciones.</p><button className="text-button" onClick={()=>setSearch('')}>Limpiar búsqueda</button></>
        : favorites ? 'Pulsa el corazón de una canción para guardarla aquí.' :
          create ? <button className="button primary" onClick={create}>Crear mi primera tablatura</button> : 'Aún no hay tablaturas.'}</div>}
    </section>
  </div>;
}
