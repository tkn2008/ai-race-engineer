import React, { useEffect, useState } from 'react';
import { Activity, LineChart, MessageSquare } from 'lucide-react';
import { LivePitWall } from './components/LivePitWall';
import { TraceAnalysis } from './components/TraceAnalysis';
import { DebriefChat } from './components/DebriefChat';
import { LiveSnapshot, RadioEvent } from './types';

const INITIAL_SNAPSHOT: LiveSnapshot = {
  session_id: null,
  frame: null,
  strategy: {
    mode: 'MANAGE',
    headline: 'Connecting to telemetry stream...',
    reasons: [],
    fuel_left_l: 0,
    fuel_per_lap_l: 0,
    laps_remaining_on_fuel: 0,
    fuel_save_target_l_per_lap: 0,
    tire_wear_pct: { fl: 100, fr: 100, rl: 100, rr: 100 },
    tire_deg_pct_per_lap: { fl: 0, fr: 0, rl: 0, rr: 0 },
    tire_temp_status: {},
    gap_front_s: null,
    gap_front_trend_s_per_lap: null,
    gap_behind_s: null,
    gap_behind_trend_s_per_lap: null,
  },
  latest_corners: [],
  completed_laps: [],
  track_path: [],
  ptt_active: false,
};

export function App() {
  const [tab, setTab] = useState<'live' | 'traces' | 'debrief'>('live');
  const [snapshot, setSnapshot] = useState<LiveSnapshot>(INITIAL_SNAPSHOT);
  const [radioFeed, setRadioFeed] = useState<RadioEvent[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    fetch('/api/state')
      .then((r) => r.json())
      .then((data) => {
        setSnapshot(data);
        if (data.radio_events) setRadioFeed(data.radio_events);
      })
      .catch(() => {});

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/live`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'telemetry') {
          setSnapshot(msg);
          if (msg.radio_events) setRadioFeed(msg.radio_events);
        } else if (msg.type === 'radio' && msg.event) {
          setRadioFeed((prev) => [...prev.slice(-59), msg.event]);
        } else if (msg.type === 'ptt') {
          setSnapshot((prev) => ({ ...prev, ptt_active: Boolean(msg.active) }));
        }
      } catch {
        // ignore malformed packets
      }
    };
    return () => ws.close();
  }, []);

  const handleAskRadio = async (question: string) => {
    await fetch('/api/radio/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });
  };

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
          <button className={`tab-btn ${tab === 'debrief' ? 'active' : ''}`} onClick={() => setTab('debrief')}>
            <MessageSquare size={15} /> Stint Debrief
          </button>
        </nav>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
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
        {tab === 'live' && <LivePitWall snapshot={snapshot} radioFeed={radioFeed} onAskRadio={handleAskRadio} />}
        {tab === 'traces' && <TraceAnalysis sessionId={snapshot.session_id} laps={snapshot.completed_laps} />}
        {tab === 'debrief' && <DebriefChat sessionId={snapshot.session_id} laps={snapshot.completed_laps} />}
      </main>
    </div>
  );
}

export default App;
