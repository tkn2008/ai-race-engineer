import React, { useEffect, useRef, useState } from 'react';
import { Mic, Radio, Fuel, Gauge, AlertTriangle } from 'lucide-react';
import { LiveSnapshot, RadioEvent, StrategyMode, VisionEvaluation, VisionStatus } from '../types';
import { RivalsPanel } from './RivalsPanel';
import { TrackConditionsPanel } from './TrackConditionsPanel';
import { VisionCoachPanel } from './VisionCoachPanel';

interface Props {
  snapshot: LiveSnapshot;
  radioFeed: RadioEvent[];
  visionStatus: VisionStatus | null;
  visionHistory: VisionEvaluation[];
  onAskRadio: (question: string) => Promise<void>;
  onVisionStatusChange: (s: VisionStatus) => void;
  onNewVisionEvaluation: (ev: VisionEvaluation) => void;
}

const MODE_COLORS: Record<StrategyMode, { bg: string; border: string; text: string }> = {
  PUSH: { bg: '#052e16', border: '#22c55e', text: '#86efac' },
  MANAGE: { bg: '#0f172a', border: '#3b82f6', text: '#93c5fd' },
  CONSERVE: { bg: '#451a03', border: '#f59e0b', text: '#fcd34d' },
  BOX: { bg: '#450a0a', border: '#ef4444', text: '#fca5a5' },
};

function fmtLap(sec: number): string {
  if (!sec || sec < 0) return '--:--.---';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${s.toFixed(3).padStart(6, '0')}`;
}

export const LivePitWall: React.FC<Props> = ({
  snapshot,
  radioFeed,
  visionStatus,
  visionHistory,
  onAskRadio,
  onVisionStatusChange,
  onNewVisionEvaluation,
}) => {
  const [question, setQuestion] = useState('');
  const [sending, setSending] = useState(false);
  const radioScrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (radioScrollRef.current) {
      radioScrollRef.current.scrollTop = radioScrollRef.current.scrollHeight;
    }
  }, [radioFeed]);

  const frame = snapshot.frame;
  const strat = snapshot.strategy;
  const modeStyle = MODE_COLORS[strat.mode] ?? MODE_COLORS.MANAGE;

  const submitRadio = async (q: string) => {
    const trimmed = q.trim();
    if (!trimmed || sending) return;
    setSending(true);
    try {
      await onAskRadio(trimmed);
      setQuestion('');
    } catch {
      // keep question text so user can retry
    } finally {
      setSending(false);
    }
  };

  // Aspect-ratio-preserving Track Map SVG with rival dots
  const pts = snapshot.track_path;
  let trackSvg = null;
  if (pts.length > 5) {
    const xs = pts.map((p) => p.x);
    const zs = pts.map((p) => p.z);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    const pad = 18;
    const rawW = Math.max(10, maxX - minX);
    const rawH = Math.max(10, maxZ - minZ);
    const scale = Math.min((240 - 2 * pad) / rawW, (160 - 2 * pad) / rawH);
    const offX = (240 - rawW * scale) / 2;
    const offY = (160 - rawH * scale) / 2;
    const mapX = (x: number) => offX + (x - minX) * scale;
    const mapY = (z: number) => offY + (z - minZ) * scale;
    const dPath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${mapX(p.x).toFixed(1)} ${mapY(p.z).toFixed(1)}`).join(' ') + ' Z';
    const rivalDots = (snapshot.rivals?.standings || []).filter((r) => !r.is_player);

    trackSvg = (
      <svg viewBox="0 0 240 160" style={{ width: '100%', height: 160, background: '#0b111c', borderRadius: 8 }}>
        <path d={dPath} fill="none" stroke="#334155" strokeWidth="5" strokeLinejoin="round" />
        {rivalDots.map((r) => (
          <circle
            key={r.slot_id}
            cx={mapX(r.pos_x)}
            cy={mapY(r.pos_z)}
            r="3.5"
            fill={r.same_class ? '#f59e0b' : '#94a3b8'}
            opacity="0.9"
          />
        ))}
        {frame && <circle cx={mapX(frame.pos_x)} cy={mapY(frame.pos_z)} r="6" fill="#38bdf8" stroke="#ffffff" strokeWidth="2" />}
      </svg>
    );
  }

  const wheels: Array<{ key: 'fl' | 'fr' | 'rl' | 'rr'; label: string }> = [
    { key: 'fl', label: 'FL' },
    { key: 'fr', label: 'FR' },
    { key: 'rl', label: 'RL' },
    { key: 'rr', label: 'RR' },
  ];

  const tempBadgeColor = (status: string) => {
    if (status === 'hot') return '#ef4444';
    if (status === 'cold') return '#38bdf8';
    return '#22c55e';
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Strategy Banner */}
      <div
        className="panel"
        style={{
          background: modeStyle.bg,
          borderColor: modeStyle.border,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 16,
          flexWrap: 'wrap',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="badge mono" style={{ background: modeStyle.border, color: '#090d14', fontSize: 13 }}>
              {strat.mode}
            </span>
            <span style={{ fontSize: 17, fontWeight: 700, color: modeStyle.text }}>{strat.headline}</span>
          </div>
          {strat.reasons.length > 0 && <div style={{ marginTop: 6, fontSize: 13, color: '#cbd5e1' }}>{strat.reasons.join('  •  ')}</div>}
        </div>
        <div className="mono" style={{ display: 'flex', gap: 20, fontSize: 13 }}>
          <div>
            <div style={{ color: '#94a3b8', fontSize: 11 }}>GAP AHEAD</div>
            <div style={{ fontWeight: 700 }}>{strat.gap_front_s !== null ? `-${strat.gap_front_s.toFixed(2)}s` : '--'}</div>
          </div>
          <div>
            <div style={{ color: '#94a3b8', fontSize: 11 }}>GAP BEHIND</div>
            <div style={{ fontWeight: 700 }}>{strat.gap_behind_s !== null ? `+${strat.gap_behind_s.toFixed(2)}s` : '--'}</div>
          </div>
          <div>
            <div style={{ color: '#94a3b8', fontSize: 11 }}>POSITION</div>
            <div style={{ fontWeight: 700 }}>{frame ? `P${frame.position}/${frame.num_cars}` : '--'}</div>
          </div>
        </div>
      </div>

      {/* Primary Row: Car Inputs, Tires/Fuel/Map, Radio */}
      <div className="grid-3">
        <div className="panel">
          <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Gauge size={14} /> Live Timing & Inputs
          </div>
          {frame ? (
            <>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 12 }}>
                <div>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>LAP {frame.lap_number}</div>
                  <div className="mono" style={{ fontSize: 28, fontWeight: 800 }}>{fmtLap(frame.lap_time_current)}</div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>DELTA VS PB</div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 22,
                      fontWeight: 800,
                      color: frame.time_delta_best <= 0 ? '#4ade80' : '#f87171',
                    }}
                  >
                    {frame.time_delta_best >= 0 ? `+${frame.time_delta_best.toFixed(3)}` : frame.time_delta_best.toFixed(3)}s
                  </div>
                </div>
              </div>

              <div className="mono" style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 12, color: '#cbd5e1' }}>
                <span>PB: {fmtLap(frame.lap_time_best)}</span>
                <span>PREV: {fmtLap(frame.lap_time_previous)}</span>
              </div>

              <div style={{ display: 'flex', gap: 14, alignItems: 'center', marginBottom: 12 }}>
                <div style={{ background: '#0b111c', padding: '10px 16px', borderRadius: 8, textAlign: 'center', minWidth: 74 }}>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>GEAR</div>
                  <div className="mono" style={{ fontSize: 28, fontWeight: 800, color: '#38bdf8' }}>
                    {frame.gear <= -2 ? '--' : frame.gear === -1 ? 'R' : frame.gear === 0 ? 'N' : frame.gear}
                  </div>
                </div>
                <div style={{ flex: 1 }}>
                  <div className="mono" style={{ fontSize: 24, fontWeight: 800 }}>
                    {frame.car_speed_kph.toFixed(0)} <span style={{ fontSize: 13, color: '#94a3b8' }}>km/h</span>
                  </div>
                  <div className="mono" style={{ fontSize: 12, color: '#94a3b8' }}>
                    {frame.rpm.toFixed(0)} / {frame.max_rpm.toFixed(0)} RPM
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 2 }}>
                    <span>THROTTLE</span>
                    <span className="mono">{(frame.throttle * 100).toFixed(0)}%</span>
                  </div>
                  <div style={{ height: 8, background: '#0b111c', borderRadius: 4, overflow: 'hidden' }}>
                    <div style={{ width: `${frame.throttle * 100}%`, height: '100%', background: '#22c55e' }} />
                  </div>
                </div>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 2 }}>
                    <span>BRAKE {frame.abs_active && <strong style={{ color: '#facc15' }}>[ABS]</strong>}</span>
                    <span className="mono">{(frame.brake * 100).toFixed(0)}%</span>
                  </div>
                  <div style={{ height: 8, background: '#0b111c', borderRadius: 4, overflow: 'hidden' }}>
                    <div style={{ width: `${frame.brake * 100}%`, height: '100%', background: '#ef4444' }} />
                  </div>
                </div>
              </div>
            </>
          ) : (
            <div style={{ color: '#94a3b8', fontSize: 14, padding: '24px 0' }}>Waiting for RaceRoom telemetry frames...</div>
          )}
        </div>

        <div className="panel">
          <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Fuel size={14} /> Tires, Brakes & Fuel
          </div>
          <div className="wheel-grid" style={{ marginBottom: 12 }}>
            {wheels.map(({ key, label }) => {
              const temp = frame ? frame.tire_temp_center[key] : 0;
              const wear = strat.tire_wear_pct[key];
              const brk = frame ? frame.brake_temp[key] : 0;
              const status = strat.tire_temp_status[key] || 'optimal';
              return (
                <div key={key} className="wheel-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, fontWeight: 700, marginBottom: 4 }}>
                    <span>{label}</span>
                    <span style={{ color: tempBadgeColor(status), textTransform: 'uppercase', fontSize: 11 }}>{status}</span>
                  </div>
                  <div className="mono" style={{ fontSize: 19, fontWeight: 800 }}>{temp.toFixed(1)}°C</div>
                  <div className="mono" style={{ fontSize: 12, color: '#94a3b8', marginTop: 2 }}>
                    Life {wear.toFixed(1)}% · Brk {brk.toFixed(0)}°C
                  </div>
                </div>
              );
            })}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, background: '#0b111c', padding: 10, borderRadius: 8 }}>
            <div>
              <div style={{ fontSize: 11, color: '#94a3b8' }}>FUEL LEFT</div>
              <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>{strat.fuel_left_l.toFixed(1)} L</div>
            </div>
            <div>
              <div style={{ fontSize: 11, color: '#94a3b8' }}>BURN / LAP</div>
              <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>{strat.fuel_per_lap_l.toFixed(2)} L</div>
            </div>
            <div>
              <div style={{ fontSize: 11, color: '#94a3b8' }}>FUEL LAPS</div>
              <div className="mono" style={{ fontSize: 16, fontWeight: 700, color: strat.laps_remaining_on_fuel < 2.0 ? '#ef4444' : '#4ade80' }}>
                {strat.laps_remaining_on_fuel.toFixed(1)}
              </div>
            </div>
          </div>

          {trackSvg && <div style={{ marginTop: 12 }}>{trackSvg}</div>}
        </div>

        <div className="panel" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
          <div className="panel-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Radio size={14} /> Pit-Wall Voice Radio
            </span>
            <span
              className="badge"
              style={{
                background: snapshot.ptt_active ? '#dc2626' : '#1e293b',
                color: snapshot.ptt_active ? '#fff' : '#94a3b8',
              }}
            >
              <Mic size={12} /> {snapshot.ptt_active ? 'PTT TRANSMITTING' : 'PTT READY'}
            </span>
          </div>

          <div
            ref={radioScrollRef}
            style={{ flex: 1, minHeight: 200, maxHeight: 290, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 10 }}
          >
            {radioFeed.length === 0 ? (
              <div style={{ color: '#64748b', fontSize: 13 }}>Proactive alerts & PTT voice transcripts appear here.</div>
            ) : (
              radioFeed.map((ev) => (
                <div
                  key={ev.id}
                  style={{
                    padding: '8px 10px',
                    borderRadius: 8,
                    background: ev.speaker === 'driver' ? '#1e293b' : '#0b111c',
                    borderLeft: `3px solid ${ev.speaker === 'driver' ? '#38bdf8' : ev.priority === 'critical' ? '#ef4444' : '#22c55e'}`,
                  }}
                >
                  <div style={{ fontSize: 11, color: '#94a3b8', marginBottom: 2 }}>
                    {ev.speaker === 'driver' ? 'DRIVER' : 'RACE ENGINEER'} · LAP {ev.lap_number}
                    {ev.category ? ` · ${ev.category.toUpperCase()}` : ''}
                  </div>
                  <div style={{ fontSize: 13 }}>{ev.text}</div>
                </div>
              ))
            )}
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
            {['Fuel status?', 'Rivals?', 'Weather & flags?', 'How is my racing line?'].map((q) => (
              <button key={q} className="btn" style={{ fontSize: 11, padding: '4px 8px' }} onClick={() => submitRadio(q)}>
                {q}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitRadio(question);
            }}
            style={{ display: 'flex', gap: 8 }}
          >
            <input
              className="input"
              style={{ flex: 1 }}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask engineer over radio..."
            />
            <button className="btn btn-primary" type="submit" disabled={sending}>
              {sending ? '...' : 'Send'}
            </button>
          </form>
        </div>
      </div>

      {/* Secondary Row: Rivals + Track Conditions & Vision */}
      <div className="grid-2">
        <RivalsPanel rivals={snapshot.rivals} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <TrackConditionsPanel conditions={snapshot.conditions} />
          <VisionCoachPanel
            compact
            status={visionStatus}
            history={visionHistory}
            onStatusChange={onVisionStatusChange}
            onNewEvaluation={onNewVisionEvaluation}
          />
        </div>
      </div>

      {/* Latest Lap Corner Coaching Snapshot */}
      {snapshot.latest_corners.length > 0 && (
        <div className="panel">
          <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <AlertTriangle size={14} /> Latest Lap Corner Deltas
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>Corner</th>
                <th>Delta vs PB</th>
                <th>Brake Point Diff</th>
                <th>Min Speed</th>
                <th>Entry / Mid / Exit Δ</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody className="mono">
              {snapshot.latest_corners.map((c) => (
                <tr key={c.corner_id}>
                  <td style={{ fontWeight: 700 }}>{c.name}</td>
                  <td style={{ color: c.delta_vs_best_s > 0.05 ? '#f87171' : '#4ade80', fontWeight: 700 }}>
                    {c.delta_vs_best_s >= 0 ? `+${c.delta_vs_best_s.toFixed(3)}s` : `${c.delta_vs_best_s.toFixed(3)}s`}
                  </td>
                  <td>
                    {c.brake_point_diff_m !== null
                      ? `${c.brake_point_diff_m >= 0 ? '+' : ''}${c.brake_point_diff_m.toFixed(1)}m`
                      : '--'}
                  </td>
                  <td>
                    {c.min_speed_kph.toFixed(0)} km/h ({c.min_speed_diff_kph >= 0 ? '+' : ''}
                    {c.min_speed_diff_kph.toFixed(1)})
                  </td>
                  <td>
                    {c.entry_delta_s.toFixed(2)} / {c.mid_delta_s.toFixed(2)} / {c.exit_delta_s.toFixed(2)}s
                  </td>
                  <td>
                    {c.front_lockup && <span className="badge" style={{ background: '#7f1d1d', color: '#fecaca', marginRight: 4 }}>LOCKUP</span>}
                    {c.rear_wheelspin && <span className="badge" style={{ background: '#78350f', color: '#fde68a' }}>WHEELSPIN</span>}
                    {!c.front_lockup && !c.rear_wheelspin && <span style={{ color: '#64748b' }}>Clean</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
