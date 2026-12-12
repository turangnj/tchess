import { listen } from '@tauri-apps/api/event';
import './overlay.css';

type Arrow = { from: string; to: string; flipped: boolean };
const line = document.querySelector<SVGLineElement>('#move-line')!;
const marker = document.querySelector<SVGMarkerElement>('#head')!;

function center(square: string, flipped: boolean): [number, number] | null {
  if (!/^[a-h][1-8]$/.test(square)) return null;
  let file = square.charCodeAt(0) - 97;
  let rank = Number(square[1]) - 1;
  let col = flipped ? 7 - file : file;
  let row = flipped ? rank : 7 - rank;
  return [(col + 0.5) * 12.5, (row + 0.5) * 12.5];
}

listen<Arrow>('arrow', ({ payload }) => {
  const from = center(payload.from, payload.flipped);
  const to = center(payload.to, payload.flipped);
  if (!from || !to) return;
  line.setAttribute('x1', String(from[0]));
  line.setAttribute('y1', String(from[1]));
  line.setAttribute('x2', String(to[0]));
  line.setAttribute('y2', String(to[1]));
  marker.setAttribute('orient', 'auto');
});
