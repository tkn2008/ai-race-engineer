import React, { useEffect, useRef, useState } from 'react';
import { Activity, Eye, LineChart, MessageSquare, ShieldCheck, ShieldOff, Sliders, Volume2, VolumeX } from 'lucide-react';
import { askRadio, patchVoiceConfig } from './api/client';
import { ChatMsg, DebriefChat } from './components/DebriefChat';
import { InDepthAnalysis } from './components/InDepthAnalysis';
import { LivePitWall } from './components/LivePitWall';
import { SetupWizard } from './components/SetupWizard';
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
  const [tab, setTab] = useState<'live' | 'indepth' | 'vision' | 'debrief'>('live');
  const [setupOpen, setSetupOpen] = useState(false);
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
          <div style={{ fontWeight: 800, fontSize: 15, letterSpacing: '0.03em' }}>
            RACE ENGINEER <span style={{ color: '#38bdf8' }}>// R3E PIT WALL</span>
          </div>
          <div style={{ fontSize: 11, color: '#7d8da6' }}>
            {snapshot.frame ? `${snapshot.frame.track_name} · ${snapshot.frame.car_name}` : 'Waiting for RaceRoom session'}
          </div>
        </div>

        <nav className="nav-tabs">
          <button className={`tab-btn ${tab === 'live' ? 'active' : ''}`} onClick={() => setTab('live')}>
            <Activity size={14} /> Pit Wall
          </button>
          <button className={`tab-btn ${tab === 'indepth' ? 'active' : ''}`} onClick={() => setTab('indepth')}>
            <LineChart size={14} /> In-Depth
          </button>
          <button className={`tab-btn ${tab === 'vision' ? 'active' : ''}`} onClick={() => setTab('vision')}>
            <Eye size={14} /> AI Vision
          </button>
          <button className={`tab-btn ${tab === 'debrief' ? 'active' : ''}`} onClick={() => setTab('debrief')}>
            <MessageSquare size={14} /> Debrief
          </button>
        </nav>

        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <button
            className="btn"
            style={{ fontSize: 11, padding: '4px 9px', display: 'inline-flex', alignItems: 'center', gap: 5 }}
            onClick={() => setSetupOpen(true)}
            title="Open Setup Wizard"
          >
            <Sliders size={12} /> Setup
          </button>
          <button
            className={`btn ${browserVoice ? 'btn-primary' : ''}`}
            style={{ fontSize: 11, padding: '4px 9px', display: 'inline-flex', alignItems: 'center', gap: 5 }}
            onClick={toggleBrowserVoice}
            title="Toggle Pit-Wall out-loud voice readout"
          >
            {browserVoice ? <Volume2 size={12} /> : <VolumeX size={12} />}
            {browserVoice ? 'READOUT' : 'MUTED'}
          </button>
          <span
            className="badge"
            style={{
              background: guardAllowed ? '#052212' : '#131b27',
              color: guardAllowed ? '#86efac' : '#7d8da6',
            }}
            title={visionStatus?.guard_reason || 'RaceRoom-only Vision Guard'}
          >
            {guardAllowed ? <ShieldCheck size={11} /> : <ShieldOff size={11} />}
            {visionStatus ? visionStatus.guard_state : 'disabled'}
          </span>
          <span
            className="badge"
            style={{
              background: wsConnected ? '#052212' : '#2c0909',
              color: wsConnected ? '#86efac' : '#fca5a5',
            }}
          >
            {wsConnected ? 'LIVE' : 'OFFLINE'}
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
            onSpeakText={speakInBrowser}
            onVisionStatusChange={setVisionStatus}
            onNewVisionEvaluation={addVisionEvaluation}
          />
        )}
        {tab === 'indepth' && (
          <InDepthAnalysis
            sessionId={snapshot.session_id}
            laps={snapshot.completed_laps}
            frame={snapshot.frame}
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

      <SetupWizard
        open={setupOpen}
        onClose={() => setSetupOpen(false)}
        onBrowserVoiceChange={setBrowserVoice}
      />
    </div>
  );
}

export default App;
