# AI Race Engineer for RaceRoom Racing Experience

100% local, offline **AI Race Engineer** for **RaceRoom Racing Experience (R3E)** on Windows. Reads RaceRoom's `$R3E` shared memory directly at 60 Hz, runs deterministic physics & race-strategy analysis, serves a second-monitor **React Pit-Wall Dashboard**, and provides **two-way Push-to-Talk voice radio** + **post-stint AI debriefing** via local **Ollama**, **faster-whisper**, and **Piper TTS**.

## Features

- **Direct `$R3E` Shared Memory Ingestion (60 Hz):** Speed, throttle, brake, steering, gear, RPM, 4-wheel tire temps/wear/pressures, brake temps, ABS/TC triggers, fuel level/burn, opponent gaps, and flags.
- **Deterministic Coaching & Strategy Engine:**
  - Auto-segments tracks into corners (`T1`, `T2`, ...), computes braking points, trail-braking overlap, apex speeds, lockups/wheelspin, and `Δt` vs. your Personal Best.
  - Tracks rolling fuel burn, remaining fuel laps, tire thermal/wear degradation, and closing gap trends to emit real-time **PUSH / MANAGE / CONSERVE / BOX** calls.
- **Straightaway-Aware Two-Way Voice Radio:**
  - Proactive tactical/coaching callouts wait for straightaways so you aren't distracted mid-braking (critical fuel/flag alerts speak immediately).
  - Hold your Push-to-Talk key (`v` by default) or wheel/gamepad button to ask live questions (*"How are my rear tires?"*, *"Fuel remaining?"*).
- **Second-Monitor Pit-Wall UI & Post-Stint Debrief:** Live telemetry, track map, distance-aligned trace overlays, corner scorecards, and AI debrief chat.
- **Built-In Replay Simulator:** Test the full pipeline without RaceRoom open using `--replay`.

## Windows Setup (NVIDIA CUDA)

1. Install **Python 3.11+**, **Node.js LTS**, and **[Ollama](https://ollama.com/download)**.
2. Clone and run setup:
   ```powershell
   git clone https://github.com/tkn2008/ai-race-engineer.git
   cd ai-race-engineer
   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
   ```
3. Launch RaceRoom Racing Experience and enter a session, then run:
   ```bat
   scripts\start_engineer.bat
   ```
   Open `http://127.0.0.1:8000` on your second monitor.

### Testing Without RaceRoom Running

```powershell
python -m backend.main --replay
```
