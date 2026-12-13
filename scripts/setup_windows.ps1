$ErrorActionPreference = "Stop"

Write-Host "=== AI Race Engineer (RaceRoom) Windows Setup ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[voice,parquet,vision]"

if (-not (Test-Path "config.toml")) {
    Copy-Item "config.example.toml" "config.toml"
    Write-Host "Created config.toml from config.example.toml" -ForegroundColor Green
}

New-Item -ItemType Directory -Force -Path "models" | Out-Null
$piperModel = "models\en_US-lessac-medium.onnx"
$piperJson = "models\en_US-lessac-medium.onnx.json"
if (-not (Test-Path $piperModel)) {
    Write-Host "Downloading Piper TTS English voice model..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx" -OutFile $piperModel
    Invoke-WebRequest -Uri "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json" -OutFile $piperJson
}

if (Get-Command npm -ErrorAction SilentlyContinue) {
    Push-Location frontend
    npm install
    npm run build
    Pop-Location
} else {
    Write-Host "Node.js/npm not found; install Node.js LTS to rebuild frontend/dist if needed." -ForegroundColor Yellow
}

if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Write-Host "Pulling default local Ollama model (qwen2.5:7b)..." -ForegroundColor Yellow
    ollama pull qwen2.5:7b
    Write-Host "Pulling local Ollama Vision model (qwen2.5vl:7b) for RaceRoom-only driving line coaching..." -ForegroundColor Yellow
    ollama pull qwen2.5vl:7b
} else {
    Write-Host "Ollama not detected. Install from https://ollama.com/download and run: ollama pull qwen2.5:7b" -ForegroundColor Yellow
}

Write-Host "Setup complete! Launch RaceRoom and run scripts\start_engineer.bat" -ForegroundColor Green
