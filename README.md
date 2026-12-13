# AI Race Engineer for RaceRoom Racing Experience

100% local, offline **AI Race Engineer** for **RaceRoom Racing Experience (R3E)** on Windows. Reads RaceRoom's `$R3E` shared memory (`v3.6`) directly at 60 Hz, tracks rivals and session/track conditions, optionally analyzes your **RaceRoom-only** window via local Ollama Vision, serves a second-monitor **React Pit-Wall Dashboard**, and provides **two-way Push-to-Talk voice radio** + **post-stint AI debriefing** via local **Ollama**, **faster-whisper**, and **Piper TTS**.

## Features

- **Direct `$R3E` v3.6 Shared Memory Ingestion (60 Hz):** Speed, throttle, brake, steering, gear, RPM, 3-zone tire temps/wear/grip/dirt/flatspots, brake temps, ABS/TC triggers, fuel level/burn, and full 128-car grid data.
- **Rival Intelligence Engine:** Overall & in-class standings, race & qualifying gap modes, per-rival closing rates (`s/lap`), estimated laps to catch, pitstop/compound/penalty tracking, blue-flag/traffic awareness, and battle alerts.
- **Weather, Surface & Session Conditions (Honest Provenance):** RaceRoom `$R3E` v3.6 has **no native weather sensors** (`telemetry_weather_available = false`), so the system never fabricates rain/air-temp numbers—instead combining genuine telemetry proxies (tire/brake thermal windows, surface material `tarmac`/`grass`/`dirt`/`gravel`, grip, dirt, flatspots, damage %, flags, pit window, start procedure) with optional tagged VLM visual lighting/visibility cues.
- **Fail-Closed RaceRoom-Only Screen Vision (`qwen2.5vl:7b`):**
  - Strictly verifies the foreground window is `RRRE64.exe` / `RRRE.exe` via Win32 `OpenProcess` + `QueryFullProcessImageNameW` + `PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)` + post-capture TOCTOU focus re-check, with **zero desktop fallback** and RAM-only JPEG encoding.
  - Supports **Passive** on-track periodic checks and **Active** manual/voice-triggered (*"How was my racing line and apex?"*) driving-line, curb, and track-limits coaching.
- **Two-Way Voice Radio & Pit-Wall Dashboard:** Straightaway-aware proactive callouts (with critical priority bypass), Push-to-Talk (`v` or wheel/gamepad button), and a 4-tab React/Vite dashboard (`Live Pit Wall`, `Lap Traces`, `AI Vision`, `Stint Debrief`).

## Windows Setup (NVIDIA CUDA)

1. Install **Python 3.11+**, **Node.js LTS**, and **[Ollama](https://ollama.com/download)**.
2. Clone and run setup:
   ```powershell
   git clone https://github.com/tkn2008/ai-race-engineer.git
   cd ai-race-engineer
   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
   ```
3. Launch RaceRoom Racing Experience (Borderless Windowed recommended if using AI Vision) and enter a session, then run:
   ```bat
   scripts\start_engineer.bat
   ```
   Open `http://127.0.0.1:8000` on your second monitor.

### Testing Without RaceRoom Running

```powershell
python -m backend.main --replay
```
