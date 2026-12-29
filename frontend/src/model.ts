export type Track = 'guitar' | 'lead' | 'rhythm' | 'bass';
export type Mode = 'auto' | 'beginner' | 'authentic' | 'solo' | 'rhythm';
export type Instrument = 'electric' | 'acoustic' | 'bass';
export type Technique = 'slide' | 'legato_slide' | 'vibrato' | 'hammer_on' | 'pull_off' | 'palm_mute';
export type Stage = 'queued' | 'importing' | 'decoding' | 'separating' | 'detecting' | 'arranging' | 'ready' | 'failed';

export interface Note {
  start: number;
  end: number;
  string: number;
  fret: number;
  bend: number;
  confidence: number;
  techniques?: Technique[];
}

export interface FingeringSettings {
  mode: Mode;
  instrument: Instrument;
  tuning: number[];
}

export interface Draft {
  bpm: number;
  notes: Note[];
  fingering?: FingeringSettings | null;
  unplaced_notes?: number;
  unplaced_techniques?: number;
  out_of_range_notes?: number | null;
  low_register_pitch?: number | null;
}

export interface Job {
  id: string;
  name: string;
  track: Track;
  separate: boolean;
  bpm: number;
  created: number;
  status: Stage;
  progress: number;
  duration: number | null;
  score: Draft | null;
  parts?: Draft[];
  profile?: string;
  error: string | null;
  warning: string | null;
  detail: string | null;
  elapsed: number | null;
  eta?: number | null;
  has_isolated: boolean;
  isolated_by: string | null;
  transcribed_by?: string | null;
  revision: number;
  has_detections?: boolean;
  origin?: { video_id: string; start: number; end: number; credit?: string; license_url?: string } | null;
  reused?: boolean;
}

export const tuningPresets = {
  guitar: [
    { name: 'Estándar', pitches: [64, 59, 55, 50, 45, 40] },
    { name: 'Drop D', pitches: [64, 59, 55, 50, 45, 38] },
    { name: 'Drop C#', pitches: [63, 58, 54, 49, 44, 37] },
    { name: 'Drop C', pitches: [62, 57, 53, 48, 43, 36] },
    { name: 'Drop B', pitches: [61, 56, 52, 47, 42, 35] },
    { name: 'Drop A#', pitches: [60, 55, 51, 46, 41, 34] },
    { name: 'Drop A', pitches: [59, 54, 50, 45, 40, 33] },
    { name: 'Mi bemol', pitches: [63, 58, 54, 49, 44, 39] },
    { name: 'Re estándar', pitches: [62, 57, 53, 48, 43, 38] },
    { name: 'Do# estándar', pitches: [61, 56, 52, 47, 42, 37] },
    { name: 'Do estándar', pitches: [60, 55, 51, 46, 41, 36] },
    { name: 'Si estándar', pitches: [59, 54, 50, 45, 40, 35] },
    { name: 'DADGAD', pitches: [62, 57, 55, 50, 45, 38] },
    { name: 'Sol abierto', pitches: [62, 59, 55, 50, 43, 38] },
  ],
  bass: [
    { name: 'Estándar', pitches: [43, 38, 33, 28] },
    { name: 'Drop D', pitches: [43, 38, 33, 26] },
    { name: 'Cinco cuerdas', pitches: [43, 38, 33, 28, 23] },
  ],
};

export function defaultFingering(track: Track): FingeringSettings {
  const family = track === 'bass' ? 'bass' : 'guitar';
  return {
    instrument: family === 'bass' ? 'bass' : 'electric',
    mode: track === 'lead' ? 'solo' : track === 'rhythm' ? 'rhythm' : 'auto',
    tuning: tuningPresets[family][0].pitches,
  };
}

export const techniqueNames: Record<Technique, string> = {
  slide: 'Slide',
  legato_slide: 'Slide ligado',
  vibrato: 'Vibrato',
  hammer_on: 'Hammer-on',
  pull_off: 'Pull-off',
  palm_mute: 'Palm muting',
};

export const links: Technique[] = ['slide', 'legato_slide', 'hammer_on', 'pull_off'];

export const trackNames: Record<Track, string> = {
  guitar: 'Guitarra completa',
  lead: 'Guitarra principal',
  rhythm: 'Guitarra rítmica',
  bass: 'Bajo',
};

export const stageNames: Record<Stage, string> = {
  queued: 'En cola',
  importing: 'Descargando el audio de YouTube',
  decoding: 'Leyendo el audio',
  separating: 'Separando el instrumento',
  detecting: 'Detectando notas',
  arranging: 'Asignando cuerdas y trastes',
  ready: 'Tablatura lista',
  failed: 'Hubo un problema',
};

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'El servidor no pudo completar la operación.');
  }
  return response.status === 204 ? undefined as T : response.json();
}

export function timecode(value: number) {
  return `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}`;
}

export function titleFor(name: string) {
  return name.replace(/\.[^.]+$/, '');
}
