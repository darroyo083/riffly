import { useEffect, useRef } from 'react';
import Dither from 'canvas-dither';

// A static two-ink print. The title seeds the phases, independently of list order.
export function Print({ title, banner = false }: {title: string; banner?: boolean}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const w = canvas.width, h = canvas.height;
    const field = ctx.createImageData(w, h);
    const seed = Array.from(title).reduce((a,c) => (Math.imul(a,31)+c.charCodeAt(0))>>>0, 0);
    const phase = (seed % 628) / 100;
    const cycles = 5 + (seed % 9) / 3;
    for (let x=0; x<w; x++) {
      const u = x/w;
      const t = u*cycles + phase;
      const height = .52 + .23*Math.cos(t) + .09*Math.sin(t*2.15);
      const spread = .16 + .14*Math.sin(t*.83 + 1.2);
      for (let y=0; y<h; y++) {
        const v = y/h;
        const z = (v-height) / (.21+spread);
        const bands = .5+.5*Math.cos(12*z+2*Math.sin(t+v*5));
        const wave = Math.exp(-1.6*z*z)*(.35+.76*bands);
        const level = Math.min(1, wave + .35*Math.exp(-16*(v-.5+.38*Math.sin(t))**2));
        const i = (y*w+x)*4;
        field.data.fill(255*level, i, i+3);
        field.data[i+3] = 255;
      }
    }
    const ink = Dither.bayer(field,128);
    const color = banner ? [255,53,28] : [[255,67,39],[255,186,55],[114,158,255],[63,221,167],[222,142,255]][(seed>>>21)%5];
    for (let i=0; i<ink.data.length; i+=4) {
      if (ink.data[i]) ink.data.set(color,i);
      else ink.data[i+3] = 0;
    }
    ctx.putImageData(ink,0,0);
  },[title,banner]);
  return <canvas aria-hidden="true" ref={ref} className={banner?'stage-print':'cover'}
    width={banner?420:40} height={banner?144:40}/>;
}
