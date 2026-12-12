$ErrorActionPreference = 'Stop'
Write-Host 'TCHESS Windows x64 build'
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Node.js/npm tapılmadı' }
if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { throw 'Rust/Cargo tapılmadı. https://rustup.rs/ qurun.' }
npm ci
python -m pip install -r requirements.txt
npm run tauri build -- --target x86_64-pc-windows-msvc
Write-Host 'Installer: src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/'
