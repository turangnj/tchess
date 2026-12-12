"""Small, dependency-light Windows chessboard detector.

It deliberately detects the board from pixels rather than using fixed colours or
coordinates.  The first position is bootstrapped when it looks like a normal
starting position; afterwards legal chess moves are used to follow the board.
"""
import ctypes
from ctypes import wintypes
import math
import numpy as np
import cv2
import chess

# GetWindowRect and the GDI capture must use the same coordinate space.  Without
# this, Windows DPI virtualization can shift the browser rectangle by 20--25%,
# making a perfectly visible board look like it is not there.
try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass


def _screen():
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    left, top = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    width, height = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    hdc = u.GetDC(0)
    mem = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, width, height)
    old = g.SelectObject(mem, bmp)
    g.BitBlt(mem, 0, 0, width, height, hdc, left, top, 0x00CC0020 | 0x40000000)
    class BI(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('width', wintypes.LONG), ('height', wintypes.LONG),
                    ('planes', wintypes.WORD), ('bits', wintypes.WORD), ('compression', wintypes.DWORD),
                    ('size_image', wintypes.DWORD), ('xppm', wintypes.LONG), ('yppm', wintypes.LONG),
                    ('clr_used', wintypes.DWORD), ('clr_important', wintypes.DWORD)]
    bi = BI(ctypes.sizeof(BI), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    raw = ctypes.create_string_buffer(width * height * 4)
    g.GetDIBits(mem, bmp, 0, height, raw, ctypes.byref(bi), 0)
    g.SelectObject(mem, old); g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(0, hdc)
    return np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))[:, :, :3], left, top


def _browser_windows():
    u = ctypes.windll.user32
    windows = []
    foreground = u.GetForegroundWindow()
    cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, buf, 255)
        title = buf.value.lower()
        if not any(x in title for x in ('chrome', 'edge', 'firefox', 'lichess', 'chess.com')):
            return True
        r = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left > 500 and r.bottom - r.top > 350:
            windows.append((0 if hwnd == foreground else 1, hwnd, r.left, r.top, r.right, r.bottom))
        return True
    u.EnumWindows(cb_type(cb), 0)
    windows.sort(key=lambda item: item[0])
    # The foreground browser is overwhelmingly the likely target. Avoid
    # burning CPU scanning every hidden/secondary browser window.
    return windows[:1]


def _browser_rects():
    return [(l, t, r, b) for _, _, l, t, r, b in _browser_windows()]


def _capture_window(hwnd):
    """Capture a browser window even when another window is above it."""
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    rect = wintypes.RECT()
    if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    left, top = rect.left, rect.top
    width, height = rect.right - left, rect.bottom - top
    if width <= 0 or height <= 0:
        return None
    hdc = u.GetWindowDC(hwnd)
    if not hdc:
        return None
    mem = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, width, height)
    old = g.SelectObject(mem, bmp)
    ok = bool(u.PrintWindow(hwnd, mem, 2))  # PW_RENDERFULLCONTENT
    if not ok:
        ok = bool(g.BitBlt(mem, 0, 0, width, height, hdc, 0, 0, 0x00CC0020))
    class BI(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('width', wintypes.LONG), ('height', wintypes.LONG),
                    ('planes', wintypes.WORD), ('bits', wintypes.WORD), ('compression', wintypes.DWORD),
                    ('size_image', wintypes.DWORD), ('xppm', wintypes.LONG), ('yppm', wintypes.LONG),
                    ('clr_used', wintypes.DWORD), ('clr_important', wintypes.DWORD)]
    raw = ctypes.create_string_buffer(width * height * 4)
    bi = BI(ctypes.sizeof(BI), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    got = g.GetDIBits(mem, bmp, 0, height, raw, ctypes.byref(bi), 0)
    g.SelectObject(mem, old); g.DeleteObject(bmp); g.DeleteDC(mem); u.ReleaseDC(hwnd, hdc)
    if not ok or not got:
        return None
    image = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))[:, :, :3]
    if float(image.mean()) < 3.0:
        return None
    return image, left, top


def _board_score(gray, x, y, size):
    crop = gray[y:y + size, x:x + size]
    if crop.shape[0] != size or crop.shape[1] != size:
        return -1.0
    cells = cv2.resize(crop, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
    checker = np.fromfunction(lambda r, c: 1.0 - 2.0 * ((r + c) % 2), (8, 8), dtype=int)
    centered = cells - cells.mean()
    denom = float(np.linalg.norm(centered) * np.linalg.norm(checker))
    if denom == 0:
        return -1.0
    corr = abs(float((centered * checker).sum()) / denom)
    # A board has visible alternating colours and square-like edges.
    return corr


def _find_board(image, rects):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Browser captures are physical-pixel images on a scaled Windows desktop
    # (often ~2x the logical size).  Searching the full-resolution image at
    # every coarse position made a large board take tens of seconds.  The
    # checkerboard signal survives a 4x reduction, so use it only for locating
    # the board and reserve full-resolution work for a very small final band.
    scale = 4
    small = cv2.resize(gray, (max(1, gray.shape[1] // scale), max(1, gray.shape[0] // scale)), interpolation=cv2.INTER_AREA)
    best = None
    ranked = []
    for l, t, r, b in rects:
        l, t, r, b = max(0, l // scale), max(0, t // scale), min(small.shape[1], r // scale), min(small.shape[0], b // scale)
        max_size = min(r - l, b - t, 240)
        # Chess.com/Lichess boards occupy a handful of predictable fractions
        # of the browser viewport.  Searching these scales avoids the old
        # thousands-of-crops scan while still covering zoomed and small boards.
        ratios = (0.32, 0.44, 0.56, 0.68, 0.76, 0.84, 0.92)
        sizes = sorted({max(45, min(max_size, int(max_size * ratio))) for ratio in ratios})
        x_limit = min(r - 1, l + int((r - l) * 0.72))
        y_limit = min(b - 1, t + int((b - t) * 0.75))
        for size in sizes:
            for y in range(t, min(b - size, y_limit) + 1, 12):
                for x in range(l, min(r - size, x_limit) + 1, 12):
                    score = _board_score(small, x, y, size)
                    candidate = (score, x * scale, y * scale, size * scale)
                    ranked.append(candidate)
                    if best is None or score > best[0]:
                        best = candidate
    # Checkerboard-like desktop content can score well too. Prefer a candidate
    # whose cells actually look like a chess starting position when available.
    ranked.sort(key=lambda item: item[0], reverse=True)
    selected = None
    selected_evidence = -1.0
    for score, x, y, size in ranked[:12]:
        cells = _cells(image, x, y, size)
        bootstrap, _ = _bootstrap(cells)
        evidence = score + (0.30 if bootstrap is not None else 0.0) + min(0.15, sum(bool(v) for v in cells) / 32.0 * 0.15)
        if evidence > selected_evidence:
            selected_evidence = evidence
            selected = (score, x, y, size)
    if selected is not None:
        best = selected
    if best:
        # Refine only around the strongest coarse candidate. This keeps a full
        # desktop scan fast while still returning pixel-accurate overlay bounds.
        _, bx, by, bs = best
        refined = best
        # The coarse image is accurate to roughly one scale block.  A narrow
        # full-resolution refinement is enough to align the overlay without
        # reintroducing the old quadratic scan.
        for size in range(max(180, bs - 24), min(900, bs + 24) + 1, 4):
            for y in range(max(0, by - 16), by + 17, 4):
                for x in range(max(0, bx - 16), bx + 17, 4):
                    score = _board_score(gray, x, y, size)
                    if score > refined[0]:
                        refined = (score, x, y, size)
        best = refined
    return best if best and best[0] >= 0.25 else None


def _cells(image, x, y, size):
    gray = cv2.cvtColor(image[y:y + size, x:x + size], cv2.COLOR_BGR2GRAY)
    out = []
    for row in range(8):
        for col in range(8):
            cell = gray[row * size // 8:(row + 1) * size // 8, col * size // 8:(col + 1) * size // 8]
            n = max(3, cell.shape[0] // 5)
            border = np.concatenate((cell[:n, :].ravel(), cell[-n:, :].ravel(), cell[:, :n].ravel(), cell[:, -n:].ravel()))
            inner = cell[n:-n, n:-n]
            bg = float(np.median(border))
            delta = inner.astype(np.float32) - bg
            mask = np.abs(delta) > 12
            coverage = float(mask.mean()) if mask.size else 0
            components, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
            largest = int(stats[1:, cv2.CC_STAT_AREA].max()) if components > 1 else 0
            # Board textures and coordinate labels create a few isolated
            # pixels.  A real piece has one sizeable connected silhouette.
            # On compact browser boards the themed square texture can span a
            # large part of an empty cell.  A real piece still occupies much
            # more of the cell than that texture.  Keep the original relaxed
            # threshold for large captures and use a compact-board threshold
            # for the 180-400 px boards common at normal browser zoom.
            coverage_limit = 0.30 if size < 400 else 0.035
            if coverage < coverage_limit or largest < max(24, int(inner.size * 0.08)):
                out.append(0)
            else:
                # Piece outlines are dark for both sets. White pieces also have
                # a large bright fill, while black pieces are almost entirely
                # darker than the local square. Coverage is more stable than a
                # raw mean across different square colours and piece themes.
                bright = float((delta > 12).mean())
                dark = float((delta < -12).mean())
                saturation = 0.0
                # Saturated themed pieces (green/blue/black sets) are usually
                # the dark side.  For monochrome sets, the bright-vs-dark
                # signal remains the fallback.
                if image.ndim == 3:
                    hsv = cv2.cvtColor(image[y + row * size // 8:(y + (row + 1) * size // 8),
                                             x + col * size // 8:x + (col + 1) * size // 8], cv2.COLOR_BGR2HSV)
                    hsv_inner = hsv[n:-n, n:-n]
                    saturation = float(hsv_inner[:, :, 1][mask].mean()) if mask.any() else 0.0
                mean_delta = float(delta.mean())
                dark_piece = (bg < 150 and dark > 0.25 and mean_delta < -25) or (bright < 0.12 and mean_delta < -80)
                out.append(2 if saturation > 60 or dark_piece else 1)
    return out


def _screen_square_to_square(index, flipped):
    row, col = divmod(index, 8)
    if not flipped:
        file_, rank = col, 7 - row
    else:
        file_, rank = 7 - col, row
    return chess.square(file_, rank)


def _observed_board(cells, flipped):
    result = {}
    for i, value in enumerate(cells):
        if value:
            result[_screen_square_to_square(i, flipped)] = value
    return result


def _expected_board(board, flipped):
    result = {}
    for sq, piece in board.piece_map().items():
        for i in range(64):
            if _screen_square_to_square(i, flipped) == sq:
                result[i] = 1 if piece.color == chess.WHITE else 2
                break
    return result


def _match(board, cells, flipped):
    expected = _expected_board(board, flipped)
    mismatch = 0
    for i, observed in enumerate(cells):
        wanted = expected.get(i, 0)
        # Occupancy is stable across Chess.com/Lichess piece themes and at
        # small capture sizes.  Colour classification is intentionally not a
        # hard requirement here: legal-move matching still distinguishes the
        # source/destination squares and handles captures, castling, en
        # passant, and promotions without desynchronising on anti-aliased
        # piece colours.
        if bool(observed) != bool(wanted):
            mismatch += 1
    return mismatch


def _bootstrap(cells):
    if sum(bool(x) for x in cells) != 32:
        return None, None
    best = None
    for flipped in (False, True):
        board = chess.Board()
        mismatch = _match(board, cells, flipped)
        if best is None or mismatch < best[0]:
            best = (mismatch, board, flipped)
    if best and best[0] <= 5:
        return best[1], best[2]
    return None, None


def _advance(fen, cells, flipped):
    try:
        board = chess.Board(fen)
    except Exception:
        return None
    current = _match(board, cells, flipped)
    if current <= 3:
        return board
    candidates = []
    for move in board.legal_moves:
        next_board = board.copy(stack=False)
        next_board.push(move)
        mismatch = _match(next_board, cells, flipped)
        candidates.append((mismatch, next_board))
    if not candidates:
        return None
    mismatch, next_board = min(candidates, key=lambda x: x[0])
    return next_board if mismatch <= 4 else None


def detect(req):
    image, vx, vy = _screen()
    found = None
    # Prefer a direct browser capture. This is the reliable path when TCHESS,
    # a taskbar, or another window is above the browser on the desktop.
    for _, hwnd, left, top, right, bottom in _browser_windows():
        captured = _capture_window(hwnd)
        if captured is None:
            continue
        candidate_image, candidate_x, candidate_y = captured
        candidate = _find_board(candidate_image, [(0, 0, candidate_image.shape[1], candidate_image.shape[0])])
        if candidate is not None:
            image, vx, vy, found = candidate_image, candidate_x, candidate_y, candidate
            break
    if found is None:
        found = _find_board(image, _browser_rects())
    if not found:
        return {'found': False, 'message': 'Lövhə tapılmadı'}
    score, x, y, size = found
    cells = _cells(image, x, y, size)
    flipped = req.get('flipped')
    board = None
    if req.get('fen') and flipped is not None:
        board = _advance(req['fen'], cells, bool(flipped))
    if board is None:
        board, detected_flipped = _bootstrap(cells)
        if board is not None:
            flipped = detected_flipped
    if board is None:
        return {'found': True, 'ready': False, 'x': x + vx, 'y': y + vy, 'size': size, 'confidence': round(score, 3), 'message': 'Lövhə tanındı, mövqe sinxronlaşdırılır'}
    user_color = 'black' if flipped else 'white'
    return {'found': True, 'ready': True, 'x': x + vx, 'y': y + vy, 'size': size,
            'flipped': bool(flipped), 'userColor': user_color, 'fen': board.fen(),
            'yourTurn': board.turn == (chess.BLACK if flipped else chess.WHITE),
            'confidence': round(score, 3), 'message': 'Lövhə tapıldı'}
