import { useEffect, useRef, useState } from 'react';
import { fetchState } from '../api/client';
import { LiveSnapshot, RadioEvent, VisionEvaluation, VisionStatus } from '../types';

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

export function useRaceEngineerStream() {
  const [snapshot, setSnapshot] = useState<LiveSnapshot>(INITIAL_SNAPSHOT);
  const [radioFeed, setRadioFeed] = useState<RadioEvent[]>([]);
  const [visionStatus, setVisionStatus] = useState<VisionStatus | null>(null);
  const [visionHistory, setVisionHistory] = useState<VisionEvaluation[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const retryDelayRef = useRef(800);

  useEffect(() => {
    let cancelled = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;

    const loadInitial = () => {
      fetchState()
        .then((data) => {
          if (cancelled) return;
          setSnapshot(data);
          if (data.radio_events) setRadioFeed(data.radio_events);
          if (data.vision_status) setVisionStatus(data.vision_status);
          if (data.vision_history) setVisionHistory(data.vision_history);
        })
        .catch(() => {});
    };

    const connectWs = () => {
      if (cancelled) return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${window.location.host}/ws/live`);
      ws.onopen = () => {
        if (cancelled) return;
        setWsConnected(true);
        retryDelayRef.current = 800;
      };
      ws.onclose = () => {
        if (cancelled) return;
        setWsConnected(false);
        const delay = retryDelayRef.current;
        retryDelayRef.current = Math.min(8000, Math.round(delay * 1.6));
        reconnectTimer = window.setTimeout(connectWs, delay);
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'telemetry') {
            setSnapshot(msg);
            if (msg.radio_events) setRadioFeed(msg.radio_events);
            if (msg.vision_status) setVisionStatus(msg.vision_status);
            if (msg.vision_history) setVisionHistory(msg.vision_history);
          } else if (msg.type === 'radio' && msg.event) {
            setRadioFeed((prev) => [...prev.slice(-59), msg.event]);
          } else if (msg.type === 'ptt') {
            setSnapshot((prev) => ({ ...prev, ptt_active: Boolean(msg.active) }));
          } else if (msg.type === 'vision_status' && msg.status) {
            setVisionStatus(msg.status);
          } else if (msg.type === 'vision_result' && msg.evaluation) {
            setVisionHistory((prev) => [msg.evaluation, ...prev.filter((x) => x.id !== msg.evaluation.id)].slice(0, 30));
          }
        } catch {
          // ignore malformed frames
        }
      };
    };

    loadInitial();
    connectWs();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (ws) ws.close();
    };
  }, []);

  const addVisionEvaluation = (ev: VisionEvaluation) => {
    setVisionHistory((prev) => [ev, ...prev.filter((x) => x.id !== ev.id)].slice(0, 30));
  };

  return {
    snapshot,
    radioFeed,
    visionStatus,
    setVisionStatus,
    visionHistory,
    addVisionEvaluation,
    wsConnected,
  };
}
