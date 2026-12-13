import React, { useEffect, useRef, useState } from 'react';
import { Activity, Eye, LineChart, MessageSquare, ShieldCheck, ShieldOff, Volume2, VolumeX } from 'lucide-react';
import { askRadio, patchVoiceConfig } from './api/client';
import { ChatMsg, DebriefChat } from './components/DebriefChat';
import { LivePitWall } from './components/LivePitWall';
import { TraceAnalysis } from './components/TraceAnalysis';
import { VisionCoachPanel } from './components/VisionCoachPanel';
import { useRaceEngineerStream } from './hooks/useRaceEngineerStream';

function speakInBrowser(text: string) {
  if (typeof window === 'undefined' || !('speechSynthesis' in window) || !text) return;
  try {
    const utter = new SpeechSynthesisUtterance(text);
    const voices = window.speechSynthesis.getVoices();
    const preferred =
      voices.find((v) => v.lang.startsWith('en') && /natural|online|aria|guy|ryan|daniel|samantha/i.test(v.name)) ||
      voices.find((v) => v.lang.startsWith('en'));
    if (preferred) utter.voice = preferred;
    utter.rate = 1.04;
    utter.pitch = 1.0;
    window.speechSynthesis.speak(utter);
  } catch {
    // ignore speechSynthesis errors
  }
}

export function App() {
  const [tab, setTab] = useState<'live' | 'traces' | 'vision' | 'debrief'>('live');
  const [browserVoice, setBrowserVoice] = useState(true);
  const lastSpokenIdRef = useRef<string | null>(null);
  const {
    snapshot,
    radioFeed,
    visionStatus,
    setVisionStatus,
    visionHistory,
    addVisionEvaluation,
    wsConnected,
  } = useRaceEngineerStream();

  useEffect(() => {
    if (!browserVoice || radioFeed.length === 0) return;
    const latest = radioFeed[radioFeed.length - 1];
    if (latest.speaker === 'engineer' && latest.id !== lastSpokenIdRef.current) {
      lastSpokenIdRef.current = latest.id;
      speakInBrowser(latest.text);
    }
  }, [radioFeed, browserVoice]);

  const toggleBrowserVoice = () => {
    const next = !browserVoice;
    setBrowserVoice(next);
    patchVoiceConfig({ pitwall_readout: next }).catch(() => {});
    if (!next && typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  };

  const [debriefMessages, setDebriefMessages] = useState<ChatMsg[]>([
    {
      role: 'assistant',
      content:
        'Ready for your post-stint debrief. Ask where you lost time, how tire temps evolved, rival gaps, or driving-line observations.',
    },
  ]);

  const handleAskRadio = async (question: string) => {
    await askRadio(question);
  };

  const guardAllowed = Boolean(visionStatus?.capture_allowed);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <div style={{ fontWeight: 800, fontSize: 16, letterSpacing: '0.02em' }}>
            AI RACE ENGINEER <span style={{ color: '#38bdf8' }}>// RACEROOM</span>
          </div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            {snapshot.frame ? `${snapshot.frame.track_name} · ${snapshot.frame.car_name}` : 'Waiting for RaceRoom session'}
          </div>
        </div>

        <nav className="nav-tabs">
          <button className={`tab-btn ${tab === 'live' ? 'active' : ''}`} onClick={() => setTab('live')}>
            <Activity size={15} /> Live Pit Wall
          </button>
          <button className={`tab-btn ${tab === 'traces' ? 'active' : ''}`} onClick={() => setTab('traces')}>
            <LineChart size={15} /> Lap Traces
          </button>
          <button className={`tab-btn ${tab === 'vision' ? 'active' : ''}`} onClick={() => setTab('vision')}>
            <Eye size={15} /> AI Vision
          </button>
          <button className={`tab-btn ${tab === 'debrief' ? 'active' : ''}`} onClick={() => setTab('debrief')}>
            <MessageSquare size={15} /> Stint Debrief
          </button>
        </nav>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            className={`btn ${browserVoice ? 'btn-primary' : ''}`}
            style={{ fontSize: 11, padding: '5px 10px', display: 'inline-flex', alignItems: 'center', gap: 5 }}
            onClick={toggleBrowserVoice}
            title="Toggle Pit-Wall out-loud voice readout"
          >
            {browserVoice ? <Volume2 size={13} /> : <VolumeX size={13} />}
            {browserVoice ? 'READOUT: ON' : 'READOUT: OFF'}
          </button>
          <span
            className="badge"
            style={{
              background: guardAllowed ? '#052e16' : '#1e293b',
              color: guardAllowed ? '#86efac' : '#94a3b8',
            }}
            title={visionStatus?.guard_reason || 'RaceRoom-only Vision Guard'}
          >
            {guardAllowed ? <ShieldCheck size={12} /> : <ShieldOff size={12} />}
            {visionStatus ? `VISION: ${visionStatus.guard_state}` : 'VISION: OFF'}
          </span>
          <span
            className="badge"
            style={{
              background: wsConnected ? '#052e16' : '#450a0a',
              color: wsConnected ? '#86efac' : '#fca5a5',
            }}
          >
            {wsConnected ? 'LIVE STREAM' : 'DISCONNECTED'}
          </span>
        </div>
      </header>

      <main className="main-content">
        {tab === 'live' && (
          <LivePitWall
            snapshot={snapshot}
            radioFeed={radioFeed}
            visionStatus={visionStatus}
            visionHistory={visionHistory}
            onAskRadio={handleAskRadio}
            onVisionStatusChange={setVisionStatus}
            onNewVisionEvaluation={addVisionEvaluation}
          />
        )}
        {tab === 'traces' && (
          <TraceAnalysis
            sessionId={snapshot.session_id}
            laps={snapshot.completed_laps}
            liveTrace={snapshot.live_trace}
            refTrace={snapshot.ref_trace}
            trackLength={snapshot.frame?.track_length}
          />
        )}
        {tab === 'vision' && (
          <VisionCoachPanel
            status={visionStatus}
            history={visionHistory}
            onStatusChange={setVisionStatus}
            onNewEvaluation={addVisionEvaluation}
          />
        )}
        {tab === 'debrief' && (
          <DebriefChat
            sessionId={snapshot.session_id}
            laps={snapshot.completed_laps}
            messages={debriefMessages}
            setMessages={setDebriefMessages}
          />
        )}
      </main>
    </div>
  );
}

export default App;
