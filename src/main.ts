import { invoke } from '@tauri-apps/api/core';
import { getCurrentWindow } from '@tauri-apps/api/window';
import './style.css';

type Analysis = { bestmove: string; san: string; score: string; depth: number; pv: string[]; from: string; to: string; message: string };
type BoardState = { found: boolean; ready?: boolean; x?: number; y?: number; size?: number; flipped?: boolean; userColor?: string; fen?: string; yourTurn?: boolean; message: string };
let side: 'white' | 'black' | 'unknown' = 'unknown';
let engine = 'Stockfish';
let maiaModel = '5M';
let elo = 1200;
let paused = false;
let settingsOpen = false;
let status = 'L\u00f6vh\u0259 axtar\u0131l\u0131r\u2026';
let result: Analysis | null = null;
let board: BoardState | null = null;
let trackedFen = '';
let detectedFlipped: boolean | undefined;
let lastAnalyzedFen = '';
let detecting = false;
let dragging = false;
let lastPaintKey = '';
let popupPlaced = false;

const icons = {
  knight: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 20h13M8 20c.4-2.3 1.5-3.6 3.3-4.8 1.8-1.3 2.4-2.6 1.8-4.2-.5-1.2-1.5-2.2-2.8-2.8l-1.8 2.1-2.7-2.1 2.5-3.4c2.8.3 5 1.6 6.3 3.8 1 1.7 1.1 3.4.4 5.2-.5 1.2-.1 2.1 1.3 2.7H19"/></svg>',
  settings: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8.2a3.8 3.8 0 1 0 0 7.6 3.8 3.8 0 0 0 0-7.6Zm8 3.8-2-.7a6.6 6.6 0 0 0-.6-1.5l.9-1.9-1.7-1.7-1.9.9a6.6 6.6 0 0 0-1.5-.6l-.7-2h-2.4l-.7 2c-.5.2-1 .3-1.5.6l-1.9-.9L4.3 8l.9 1.9c-.3.5-.5 1-.6 1.5l-2 .7v2.4l2 .7c.2.5.3 1 .6 1.5l-.9 1.9 1.7 1.7 1.9-.9c.5.3 1 .5 1.5.6l.7 2h2.4l.7-2c.5-.2 1-.3 1.5-.6l1.9.9 1.7-1.7-.9-1.9c.3-.5.5-1 .6-1.5l2-.7v-2.4Z"/></svg>',
  minimize: '<svg viewBox="0 0 24 24"><path d="M5 12h14"/></svg>', close: '<svg viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="m8 5 11 7-11 7V5Z"/></svg>', pause: '<svg viewBox="0 0 24 24"><path d="M8 6v12M16 6v12"/></svg>'
};
const app = document.querySelector<HTMLDivElement>('#app')!;

function render() {
  const sideText = side === 'unknown' ? 'avtomatik g\u00f6zl\u0259nilir' : side === 'white' ? 'A\u011f \u00b7 avtomatik' : 'Qara \u00b7 avtomatik';
  app.innerHTML = `<main>
    <header data-tauri-drag-region><div class="brand"><span class="knight">${icons.knight}</span><strong>TCHESS</strong></div><div class="window-actions"><button id="settings" title="Ayarlar">${icons.settings}</button><button id="minimize" title="Ki\u00e7ilt">${icons.minimize}</button><button id="close" title="Ba\u011fla">${icons.close}</button></div></header>
    <section class="body"><div class="status"><span class="dot ${!board?.found ? '' : 'ok'}"></span><span>${status}</span></div>
      <div class="row"><span>Oyun\u00e7u t\u0259r\u0259fi</span><span class="auto-side">${sideText}</span></div>
      <div class="row engine-row"><span>M\u00fch\u0259rrik</span><select id="engine"><option ${engine === 'Stockfish' ? 'selected' : ''}>Stockfish</option><option ${engine === 'Maia-3' ? 'selected' : ''}>Maia-3</option></select></div>
      ${engine === 'Maia-3' ? `<div class="maia"><div><button id="m5" class="pill ${maiaModel === '5M' ? 'on' : ''}">5M</button><button id="m23" class="pill ${maiaModel === '23M' ? 'on' : ''}">23M</button></div><label>Elo <input id="elo" type="number" value="${elo}" min="400" max="3000" step="50"></label></div>` : ''}
      ${result ? `<div class="suggestion">${result.message}</div>` : ''}
      ${settingsOpen ? `<div class="settings-panel"><div class="settings-title">Ayarlar <button id="close-settings">\u00d7</button></div><div class="setting-line"><span>Popup h\u0259mi\u015f\u0259 \u00fcstd\u0259</span><span class="toggle on"></span></div><div class="setting-line"><span>Avtomatik yenil\u0259</span><span class="toggle on"></span></div></div>` : ''}
    </section><footer><button id="pause" class="action">${paused ? icons.play + ' Davam et' : icons.pause + ' Dayand\u0131r'}</button></footer>
  </main>`;
  bind();
}

function paintIfChanged() {
  const key = [status, side, engine, maiaModel, elo, paused, settingsOpen, result?.bestmove ?? '', trackedFen].join('|');
  if (key !== lastPaintKey) { lastPaintKey = key; render(); }
}

function bind() {
  document.querySelector('#engine')?.addEventListener('change', e => { engine = (e.target as HTMLSelectElement).value; result = null; lastAnalyzedFen = ''; render(); });
  document.querySelector('#m5')?.addEventListener('click', () => { maiaModel = '5M'; lastAnalyzedFen = ''; render(); });
  document.querySelector('#m23')?.addEventListener('click', () => { maiaModel = '23M'; lastAnalyzedFen = ''; render(); });
  document.querySelector('#elo')?.addEventListener('change', e => { elo = Math.max(400, Math.min(3000, Number((e.target as HTMLInputElement).value) || 1200)); lastAnalyzedFen = ''; });
  document.querySelector('#pause')?.addEventListener('click', () => { paused = !paused; invoke('set_paused', { paused }).catch(() => undefined); if (paused) invoke('hide_overlay').catch(() => undefined); render(); });
  document.querySelector('#settings')?.addEventListener('click', () => { settingsOpen = !settingsOpen; render(); });
  document.querySelector('#close-settings')?.addEventListener('click', () => { settingsOpen = false; render(); });
  document.querySelector('#minimize')?.addEventListener('click', () => invoke('minimize_window').catch(() => undefined));
  document.querySelector('#close')?.addEventListener('click', () => getCurrentWindow().close());
  document.querySelector('header')?.addEventListener('pointerdown', async e => { if (!(e.target as HTMLElement).closest('button')) { dragging = true; e.preventDefault(); try { await getCurrentWindow().startDragging(); } catch {} } });
  window.onpointerup = () => { dragging = false; };
}

async function analyzePosition(fen: string) {
  if (paused || !board?.yourTurn || lastAnalyzedFen === fen) return;
  lastAnalyzedFen = fen;
  try {
    result = await invoke<Analysis>('analyze', { fen, depth: 16, multipv: 3, engine, maiaModel, selfElo: elo });
    status = 'L\u00f6vh\u0259 tap\u0131ld\u0131 \u00b7 analiz haz\u0131rd\u0131r';
    if (board?.x !== undefined && board.y !== undefined && board.size !== undefined) await invoke('show_overlay', { from: result.from, to: result.to, x: board.x, y: board.y, size: board.size, flipped: !!board.flipped });
    paintIfChanged();
  } catch (error) { result = null; status = `Analiz x\u0259tas\u0131: ${String(error).slice(0, 45)}`; paintIfChanged(); }
}

async function detectLoop() {
  if (detecting || paused || dragging) return;
  detecting = true;
  try {
    const next = await invoke<BoardState>('detect_board', { fen: trackedFen || null, flipped: detectedFlipped ?? null });
    board = next; status = next.found ? next.message : 'L\u00f6vh\u0259 axtar\u0131l\u0131r\u2026';
    if (!next.found) { side = 'unknown'; trackedFen = ''; detectedFlipped = undefined; result = null; popupPlaced = false; await invoke('hide_overlay').catch(() => undefined); }
    else if (next.ready && next.fen) {
      const changed = trackedFen !== next.fen; trackedFen = next.fen; detectedFlipped = next.flipped; side = next.userColor === 'black' ? 'black' : 'white';
      if (!popupPlaced && next.x !== undefined && next.y !== undefined && next.size !== undefined) {
        await invoke('place_popup', { boardX: next.x, boardY: next.y, boardSize: next.size }).catch(() => undefined);
        popupPlaced = true;
      }
      if (changed) { result = null; await invoke('hide_overlay').catch(() => undefined); }
      await analyzePosition(next.fen);
      if (result && next.x !== undefined && next.y !== undefined && next.size !== undefined) {
        await invoke('reposition_overlay', { x: next.x, y: next.y, size: next.size }).catch(() => undefined);
      }
    }
    paintIfChanged();
  } catch { status = 'L\u00f6vh\u0259 axtar\u0131l\u0131r\u2026'; paintIfChanged(); }
  detecting = false;
}

async function boot() { try { status = await invoke<string>('start_monitor'); } catch {} render(); await detectLoop(); window.setInterval(detectLoop, 1000); }
boot();
