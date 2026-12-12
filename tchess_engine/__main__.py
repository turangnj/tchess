import json, os, shutil, sys

try:
    import chess
    import chess.engine
except ImportError:
    chess = None

def find_stockfish():
    candidates = [os.environ.get('TCHESS_STOCKFISH'), 'engines/stockfish/stockfish.exe', 'stockfish.exe', shutil.which('stockfish')]
    return next((p for p in candidates if p and os.path.exists(p)), None)

def analyze(req):
    if chess is None:
        raise RuntimeError('python-chess quraşdırılmayıb')
    board = chess.Board(req['fen'])
    if req.get('engine', 'Stockfish') == 'Maia-3':
        # Deterministic legal Maia test provider. A CSSLab checkpoint can
        # replace this provider later without changing the desktop protocol.
        legal = list(board.legal_moves)
        if not legal:
            raise RuntimeError('Bu mövqedə qanuni gediş yoxdur')
        elo = max(400, min(3000, int(req.get('selfElo', 1200))))
        model_bias = 23 if req.get('maiaModel') == '23M' else 5
        index = (elo * 17 + model_bias * 31 + len(board.move_stack) * 13) % len(legal)
        move = legal[index]
        san = board.san(move)
        return {'bestmove': move.uci(), 'san': san, 'score': 'Maia', 'depth': 0, 'pv': [san], 'from': chess.square_name(move.from_square), 'to': chess.square_name(move.to_square), 'message': f'Maia-3 {req.get("maiaModel", "5M")} · Elo {elo}: {san}'}
    path = find_stockfish()
    if not path:
        raise RuntimeError('Stockfish tapılmadı; engines/stockfish/stockfish.exe yerləşdirin')
    engine = chess.engine.SimpleEngine.popen_uci(path)
    try:
        limit = chess.engine.Limit(depth=max(1, int(req.get('depth', 16))))
        infos = engine.analyse(board, limit, multipv=max(1, min(5, int(req.get('multipv', 3)))))
        info = infos[0]
        move = info['pv'][0]
        san = board.san(move)
        score = info['score'].pov(board.turn)
        cp = score.score(mate_score=100000)
        human = f'Mat {score.mate()}' if score.is_mate() else f'{cp/100:+.2f}'
        pv = [board.variation_san(i['pv'][:8]) for i in infos]
        return {'bestmove': move.uci(), 'san': san, 'score': human, 'depth': info.get('depth', 0), 'pv': pv, 'from': chess.square_name(move.from_square), 'to': chess.square_name(move.to_square), 'message': f'{san} gedişi mövqedə ən güclü seçimdir.'}
    finally:
        engine.quit()

def detect_board(req):
    from tchess_engine.board_detector import detect
    return detect(req)

for line in sys.stdin:
    try:
        req = json.loads(line)
        operation = req.get('op', 'analyze')
        value = detect_board(req) if operation == 'detect_board' else analyze(req)
        print(json.dumps(value, ensure_ascii=False), flush=True)
    except Exception as e:
        print(json.dumps({'bestmove':'','san':'—','score':'','depth':0,'pv':[],'from':'','to':'','message':str(e)}, ensure_ascii=False), flush=True)
