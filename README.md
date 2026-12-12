# TCHESS

TCHESS is an Azerbaijani-language Windows prototype for chess analysis. A Tauri window sends position data to a Python worker using newline-delimited JSON. The worker calls Stockfish through UCI and returns a suggested move in standard algebraic notation.

## Run on Windows

Install Node.js, Python 3.12, Rust with the MSVC toolchain and the Tauri Windows prerequisites.

```powershell
npm ci
python -m pip install -r requirements.txt
npm run tauri dev
```

Place your Stockfish executable at `engines/stockfish/stockfish.exe`, put it on `PATH`, or provide its path through `TCHESS_STOCKFISH`. Keep the project’s Python environment active when running the app from source.

```powershell
npm test
```

The board detector is experimental. The current Maia option uses a deterministic test provider. Engine binaries are installed separately.
