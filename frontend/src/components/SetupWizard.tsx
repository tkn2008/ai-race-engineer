import React, { useEffect, useState } from 'react';
import { CheckCircle2, Sliders, Volume2, X, AlertCircle } from 'lucide-react';
import { fetchHealth, fetchSetup, saveSetup, speakText } from '../api/client';

interface Props {
  open: boolean;
  onClose: () => void;
  onBrowserVoiceChange?: (enabled: boolean) => void;
}

export const SetupWizard: React.FC<Props> = ({ open, onClose, onBrowserVoiceChange }) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [health, setHealth] = useState<any>(null);
  const [pollHz, setPollHz] = useState(30);
  const [streamHz, setStreamHz] = useState(10);
  const [aiModel, setAiModel] = useState('qwen2.5:7b');
  const [pttKey, setPttKey] = useState('v');
  const [gamepadBtn, setGamepadBtn] = useState('');
  const [pitwallReadout, setPitwallReadout] = useState(true);
  const [straightsOnly, setStraightsOnly] = useState(true);
  const [visionEnabled, setVisionEnabled] = useState(false);
  const [passiveVision, setPassiveVision] = useState(false);
  const [visionModel, setVisionModel] = useState('qwen2.5vl:7b');
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setStatusMsg(null);
    Promise.all([fetchHealth().catch(() => null), fetchSetup().catch(() => null)]).then(([h, s]) => {
      if (h) setHealth(h);
      if (s) {
        setPollHz(s.telemetry?.poll_hz ?? 30);
        setStreamHz(s.telemetry?.stream_hz ?? 10);
        setAiModel(s.ai?.model ?? 'qwen2.5:7b');
        setPttKey(s.ptt?.keyboard_key ?? 'v');
        setGamepadBtn(s.ptt?.gamepad_button ?? '');
        setPitwallReadout(Boolean(s.voice?.pitwall_readout ?? true));
        setStraightsOnly(Boolean(s.voice?.speak_on_straights_only ?? true));
        setVisionEnabled(Boolean(s.vision?.enabled ?? false));
        setPassiveVision(Boolean(s.vision?.passive_enabled ?? false));
        setVisionModel(s.vision?.model ?? 'qwen2.5vl:7b');
      }
    });
  }, [open]);

  if (!open) return null;

  const handleTestVoice = async () => {
    const sample = 'Radio check. Pit wall telemetry connected, tires are in the window.';
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      const utter = new SpeechSynthesisUtterance(sample);
      const voices = window.speechSynthesis.getVoices();
      const preferred =
        voices.find((v) => v.lang.startsWith('en') && /natural|online|aria|guy|ryan|daniel/i.test(v.name)) ||
        voices.find((v) => v.lang.startsWith('en'));
      if (preferred) utter.voice = preferred;
      window.speechSynthesis.speak(utter);
    }
    try {
      await speakText(sample);
    } catch {
      // browser speech already played
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setStatusMsg(null);
    try {
      await saveSetup({
        telemetry: { poll_hz: pollHz, stream_hz: streamHz },
        ai: { model: aiModel },
        voice: { pitwall_readout: pitwallReadout, speak_on_straights_only: straightsOnly },
        ptt: { keyboard_key: pttKey, gamepad_button: gamepadBtn },
        vision: { enabled: visionEnabled, passive_enabled: passiveVision, model: visionModel },
      });
      onBrowserVoiceChange?.(pitwallReadout);
      setStatusMsg('Saved to config.toml');
      setTimeout(onClose, 600);
    } catch {
      setStatusMsg('Failed to save configuration');
    } finally {
      setSaving(false);
    }
  };

  const StatusDot = ({ ok, label }: { ok: boolean; label: string }) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
      {ok ? <CheckCircle2 size={14} color="#22c55e" /> : <AlertCircle size={14} color="#f59e0b" />}
      <span>{label}</span>
    </div>
  );

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700, fontSize: 15 }}>
            <Sliders size={16} color="#38bdf8" /> Pit-Wall Setup Wizard
          </div>
          <button className="btn" style={{ padding: '4px 8px' }} onClick={onClose}>
            <X size={14} />
          </button>
        </div>

        {/* Stepper */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
          {[
            { id: 1 as const, label: '1. Sim & Performance' },
            { id: 2 as const, label: '2. Voice & AI Radio' },
            { id: 3 as const, label: '3. RaceRoom Vision' },
          ].map((s) => (
            <button
              key={s.id}
              className={`btn ${step === s.id ? 'btn-primary' : ''}`}
              style={{ flex: 1, fontSize: 12 }}
              onClick={() => setStep(s.id)}
            >
              {s.label}
            </button>
          ))}
        </div>

        {step === 1 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ background: '#080c12', padding: 10, borderRadius: 6, border: '1px solid #1b2432', display: 'grid', gap: 6 }}>
              <StatusDot
                ok={Boolean(health?.telemetry?.connected)}
                label={`Telemetry Source: ${health?.telemetry?.source || 'checking...'} (${health?.telemetry?.connected ? 'Connected' : 'Waiting for RaceRoom'})`}
              />
              <StatusDot
                ok={Boolean(health?.ollama?.online)}
                label={`Ollama Local AI: ${health?.ollama?.online ? `Online (${health.ollama.model})` : 'Offline — start Ollama app on Windows'}`}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <label style={{ fontSize: 12 }}>
                <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Telemetry Poll Rate (Hz)</div>
                <input
                  type="number"
                  className="input"
                  style={{ width: '100%' }}
                  value={pollHz}
                  min={15}
                  max={60}
                  onChange={(e) => setPollHz(Number(e.target.value))}
                />
              </label>
              <label style={{ fontSize: 12 }}>
                <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Dashboard Stream Rate (Hz)</div>
                <input
                  type="number"
                  className="input"
                  style={{ width: '100%' }}
                  value={streamHz}
                  min={5}
                  max={20}
                  onChange={(e) => setStreamHz(Number(e.target.value))}
                />
              </label>
            </div>
            <div style={{ fontSize: 11, color: '#7d8da6' }}>
              Recommended: 30 Hz poll / 10 Hz stream keeps CPU overhead ultra-low so RaceRoom never stutters.
            </div>
          </div>
        )}

        {step === 2 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <label style={{ fontSize: 12 }}>
                <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Push-to-Talk Keyboard Key</div>
                <input className="input" style={{ width: '100%' }} value={pttKey} onChange={(e) => setPttKey(e.target.value)} />
              </label>
              <label style={{ fontSize: 12 }}>
                <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Wheel / Gamepad Button (Optional)</div>
                <input
                  className="input"
                  style={{ width: '100%' }}
                  value={gamepadBtn}
                  placeholder="e.g. BTN_TR"
                  onChange={(e) => setGamepadBtn(e.target.value)}
                />
              </label>
            </div>

            <label style={{ fontSize: 12 }}>
              <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Ollama Radio & Debrief Model</div>
              <input className="input" style={{ width: '100%' }} value={aiModel} onChange={(e) => setAiModel(e.target.value)} />
            </label>

            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
                <input type="checkbox" checked={pitwallReadout} onChange={(e) => setPitwallReadout(e.target.checked)} />
                Pit-Wall Auto-Readout (Lap times, strategy, rivals)
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
                <input type="checkbox" checked={straightsOnly} onChange={(e) => setStraightsOnly(e.target.checked)} />
                Speak non-critical tips on straights only
              </label>
            </div>

            <div>
              <button className="btn" onClick={handleTestVoice} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <Volume2 size={13} /> Test Human Voice Readout
              </button>
            </div>
          </div>
        )}

        {step === 3 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ fontSize: 12, color: '#94a3b8', background: '#080c12', padding: 10, borderRadius: 6, border: '1px solid #1b2432' }}>
              RaceRoom must be in <strong>Borderless Windowed</strong> mode for <code>PrintWindow</code> capture. Only <code>RRRE64.exe</code> / <code>RRRE.exe</code> is ever captured; other windows are strictly blocked.
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
              <input type="checkbox" checked={visionEnabled} onChange={(e) => setVisionEnabled(e.target.checked)} />
              Enable RaceRoom-Only Screen Vision
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, cursor: 'pointer' }}>
              <input
                type="checkbox"
                disabled={!visionEnabled}
                checked={passiveVision}
                onChange={(e) => setPassiveVision(e.target.checked)}
              />
              Enable Passive Background Line Coaching (while driving on-track)
            </label>
            <label style={{ fontSize: 12 }}>
              <div style={{ color: '#8b9bb4', marginBottom: 4 }}>Ollama Vision Model</div>
              <input className="input" style={{ width: '100%' }} value={visionModel} onChange={(e) => setVisionModel(e.target.value)} />
            </label>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 18, paddingTop: 12, borderTop: '1px solid #1b2432' }}>
          <div style={{ fontSize: 12, color: '#4ade80' }}>{statusMsg || ''}</div>
          <div style={{ display: 'flex', gap: 8 }}>
            {step > 1 && (
              <button className="btn" onClick={() => setStep((step - 1) as 1 | 2)}>
                Back
              </button>
            )}
            {step < 3 ? (
              <button className="btn btn-primary" onClick={() => setStep((step + 1) as 2 | 3)}>
                Next
              </button>
            ) : (
              <button className="btn btn-primary" disabled={saving} onClick={handleSave}>
                {saving ? 'Saving...' : 'Save & Apply'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
