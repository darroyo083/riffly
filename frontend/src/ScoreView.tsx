import { AlphaTabApi, NotationElement, PlayerMode, ScrollMode, TabRhythmMode, type model, type synth } from '@coderline/alphatab';
import { useEffect, useRef, type CSSProperties, type RefObject } from 'react';

import { sourceNotes } from './notation';
import type { Note } from './model';

interface Props {
  onPick?: (note: Note) => void;
  score: model.Score;
  audio: RefObject<HTMLAudioElement | null>;
  workspace: RefObject<HTMLElement | null>;
  toolbar: RefObject<HTMLDivElement | null>;
  zoom: number;
  follow: boolean;
  onError: (message: string) => void;
}

export function ScoreView({ score, audio, workspace, toolbar, zoom, follow, onError, onPick }: Props) {
  const picker = useRef(onPick);
  useEffect(() => {
    picker.current = onPick;
    const api = instance.current;
    if (api) api.settings.player.enableSeekToClick = !onPick;
  }, [onPick]);
  const mount = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const instance = useRef<AlphaTabApi | null>(null);
  const initialZoom = useRef(zoom);
  const following = useRef(follow);

  useEffect(() => { following.current = follow; }, [follow]);

  useEffect(() => {
    const element = mount.current;
    const media = audio.current;
    if (!element || !media) return;
    const api = new AlphaTabApi(element, {
      core: { fontDirectory: '/alphatab/font/', useWorkers: false, includeNoteBounds: true },
      player: {
        playerMode: PlayerMode.EnabledExternalMedia,
        enableCursor: true,
        enableSeekToClick: !picker.current,
        enablePlaybackRangeSelection: false,
        scrollMode: ScrollMode.Off,
      },
      notation: { rhythmMode: TabRhythmMode.ShowWithBars },
      display: { scale: initialZoom.current, systemPaddingTop: 22, systemPaddingBottom: 20, stretchForce: 1.16 },
    });
    api.settings.notation.elements.set(NotationElement.ScoreTitle, false);
    api.updateSettings();
    instance.current = api;
    const handler: synth.IExternalMediaHandler = {
      get backingTrackDuration() { return Number.isFinite(media.duration) ? media.duration * 1000 : 0; },
      get playbackRate() { return media.playbackRate; },
      set playbackRate(value) { media.playbackRate = value; },
      get masterVolume() { return media.volume; },
      set masterVolume(value) { media.volume = value; },
      seekTo(ms) {
        const time = ms * media.playbackRate / 1000;
        if (Number.isFinite(media.duration) && Math.abs(media.currentTime - time) > 0.05) {
          media.currentTime = Math.min(media.duration, time);
        }
      },
      play() {
        if (media.paused) void media.play().catch(() => onError('No se pudo iniciar el audio.'));
      },
      pause() { media.pause(); },
    };
    const output = () => api.player?.output as synth.IExternalMediaSynthOutput | undefined;
    const update = () => output()?.updatePosition(media.currentTime * 1000 / media.playbackRate);
    const connect = () => {
      const current = output();
      if (current) current.handler = handler;
      update();
    };
    let timer: number | undefined;
    const started = () => {
      api.play();
      window.clearInterval(timer);
      timer = window.setInterval(update, 45);
    };
    const stopped = () => {
      api.pause();
      window.clearInterval(timer);
      update();
    };
    const rate = () => {
      api.playbackSpeed = media.playbackRate;
      update();
    };
    api.playerReady.on(connect);
    api.renderFinished.on(connect);
    api.noteMouseUp.on(note => {
      if (!picker.current || !note) return;
      const source = sourceNotes.get(note);
      if (source) picker.current(source);
      else onError('No se pudo identificar la nota. Usa la lista del editor.');
    });
    api.beatMouseUp.on(beat => {
      if (picker.current) return;
      if (beat && media.paused) void media.play().catch(() => onError('No se pudo iniciar el audio.'));
    });
    api.playedBeatChanged.on(beat => {
      if (!following.current || media.paused) return;
      const currentBeat = api.boundsLookup?.findBeat(beat);
      if (!currentBeat) return;
      const bounds = currentBeat.barBounds.masterBarBounds.realBounds;
      const viewport = sheet.current;
      if (viewport && viewport.scrollWidth > viewport.clientWidth) {
        const view = viewport.getBoundingClientRect();
        const x = element.getBoundingClientRect().left + currentBeat.realBounds.x;
        if (x < view.left + 12 || x > view.right - 28) viewport.scrollBy({ left: x - view.left - 20 });
      }
      const area = workspace.current;
      const scroll = area && (document.fullscreenElement === area || area.classList.contains('expanded')) ? area : null;
      const visibleTop = (toolbar.current?.getBoundingClientRect().bottom ?? 0) + 10;
      const visibleBottom = scroll?.getBoundingClientRect().bottom ?? window.innerHeight;
      const top = element.getBoundingClientRect().top + bounds.y;
      if (top < visibleTop || (top + bounds.h > visibleBottom && top > visibleTop + 1)) {
        (scroll ?? window).scrollBy({ top: top - visibleTop });
      }
    });
    api.error.on(() => onError('No se pudo dibujar la tablatura.'));
    media.addEventListener('play', started);
    media.addEventListener('pause', stopped);
    media.addEventListener('ended', stopped);
    media.addEventListener('seeked', update);
    media.addEventListener('loadedmetadata', connect);
    media.addEventListener('ratechange', rate);
    return () => {
      window.clearInterval(timer);
      media.removeEventListener('play', started);
      media.removeEventListener('pause', stopped);
      media.removeEventListener('ended', stopped);
      media.removeEventListener('seeked', update);
      media.removeEventListener('loadedmetadata', connect);
      media.removeEventListener('ratechange', rate);
      instance.current = null;
      api.destroy();
    };
  }, [audio, onError, toolbar, workspace]);

  useEffect(() => { instance.current?.renderScore(score, score.tracks.map(track => track.index)); }, [score]);

  useEffect(() => {
    const api = instance.current;
    if (!api || api.settings.display.scale === zoom) return;
    api.settings.display.scale = zoom;
    api.updateSettings();
    api.render();
  }, [zoom]);

  const wide = zoom >= 1.4;
  const width = { '--zoomed-score-width': zoom >= 1.6 ? '50rem' : '40rem' } as CSSProperties;
  return <div ref={sheet} className={wide ? 'score-scroll wide-zoom' : 'score-scroll'} style={wide ? width : undefined}
    aria-label="Tablatura de guitarra"><div ref={mount} /></div>;
}
