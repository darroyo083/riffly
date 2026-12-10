export type Track = 'guitar' | 'lead' | 'rhythm' | 'bass';
export type Stage = 'queued' | 'decoding' | 'separating' | 'detecting' | 'arranging' | 'ready' | 'failed';

export interface Note {
  start: number;
  end: number;
  string: number;
  fret: number;
  bend: number;
  confidence: number;
}

export interface Draft {
  bpm: number;
  notes: Note[];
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
  error: string | null;
  warning: string | null;
  revision: number;
}

export const trackNames: Record<Track, string> = {
  guitar: 'Guitarra completa',
  lead: 'Guitarra principal',
  rhythm: 'Guitarra rítmica',
  bass: 'Bajo',
};

export const stageNames: Record<Stage, string> = {
  queued: 'En cola',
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
  return response.json();
}

export function timecode(value: number) {
  return `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}`;
}

export function titleFor(name: string) {
  return name.replace(/\.[^.]+$/, '');
}
