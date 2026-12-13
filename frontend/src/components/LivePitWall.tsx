import React, { useEffect, useRef, useState } from 'react';
import { Mic, Radio, Fuel, Gauge, AlertTriangle, Volume2 } from 'lucide-react';
import { DistanceSample, LiveSnapshot, RadioEvent, StrategyMode, VisionEvaluation, VisionStatus } from '../types';
import { RivalsPanel } from './RivalsPanel';
import { TrackConditionsPanel } from './TrackConditionsPanel';
import { VisionCoachPanel } from './VisionCoachPanel';

interface Props {
  snapshot: LiveSnapshot;
  radioFeed: RadioEvent[];
  visionStatus: VisionStatus | null;
  visionHistory: VisionEvaluation[];
  onAskRadio: (question: string) => Promise<void>;
  onSpeakText?: (text: string) => void;
  onVisionStatusChange: (s: VisionStatus) => void;
  onNewVisionEvaluation: (ev: VisionEvaluation) => void;
}

const MODE_COLORS: Record<StrategyMode, { bg: string; border: string; text: string }> = {
  PUSH: { bg: '#052212', border: '#22c55e', text: '#86efac' },
  MANAGE: { bg: '#0c1320', border: '#3b82f6', text: '#93c5fd' },
  CONSERVE: { bg: '#2b1404', border: '#f59e0b', text: '#fcd34d' },
  BOX: { bg: '#2c0909', border: '#ef4444', text: '#fca5a5' },
};

function fmtLap(sec: number): string {
  if (!sec || sec < 0) return '--:--.---';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${s.toFixed(3).padStart(6, '0')}`;
}

function buildMiniPolyline(
  samples: DistanceSample[],
  maxDist: number,
  width: number,
  height: number,
  accessor: (s: DistanceSample) => number,
  minVal: number,
  maxVal: number
): string {
  if (!samples.length) return '';
  const span = Math.max(0.0001, maxVal - minVal);
  return samples
    .map((s) => {
      const x = (s.dist_m / Math.max(1, maxDist)) * width;
      const norm = Math.max(0, Math.min(1, (accessor(s) - minVal) / span));
      const y = height - norm * (height - 8) - 4;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
}

export const LivePitWall: React.FC<Props> = ({
  snapshot,
  radioFeed,
  visionStatus,
  visionHistory,
  onAskRadio,
  onSpeakText,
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

  // Fixed Track Map SVG: flips Z (North up), progressive open path on Lap 1, closed circuit after Lap 1
  const pts = snapshot.track_path;
  let trackSvg = null;
  if (pts.length > 2) {
    const xs = pts.map((p) => p.x);
    const zs = pts.map((p) => p.z);
    if (frame) {
      xs.push(frame.pos_x);
      zs.push(frame.pos_z);
    }
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    const pad = 16;
    const rawW = Math.max(10, maxX - minX);
    const rawH = Math.max(10, maxZ - minZ);
    const scale = Math.min((260 - 2 * pad) / rawW, (165 - 2 * pad) / rawH);
    const offX = (260 - rawW * scale) / 2;
    const offY = (165 - rawH * scale) / 2;
    const mapX = (x: number) => offX + (x - minX) * scale;
    const mapY = (z: number) => offY + (maxZ - z) * scale; // Flip Z so +Z points up
    const isClosed = snapshot.completed_laps.length > 0;
    const dPath =
      pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${mapX(p.x).toFixed(1)} ${mapY(p.z).toFixed(1)}`).join(' ') +
      (isClosed ? ' Z' : '');
    const rivalDots = (snapshot.rivals?.standings || []).filter((r) => !r.is_player);

    trackSvg = (
      <svg viewBox="0 0 260 165" style={{ width: '100%', height: 165, background: '#070a0f', borderRadius: 4, border: '1px solid #1b2432' }}>
        <path d={dPath} fill="none" stroke="#2d3b4e" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
        {/* Start/Finish Marker */}
        <circle cx={mapX(pts[0].x)} cy={mapY(pts[0].z)} r="3" fill="#ffffff" opacity="0.8" />
        {rivalDots.map((r) => (
          <circle
            key={r.slot_id}
            cx={mapX(r.pos_x)}
            cy={mapY(r.pos_z)}
            r="3.2"
            fill={r.same_class ? '#f59e0b' : '#94a3b8'}
            opacity="0.9"
          />
        ))}
        {frame && <circle cx={mapX(frame.pos_x)} cy={mapY(frame.pos_z)} r="5.5" fill="#38bdf8" stroke="#ffffff" strokeWidth="1.8" />}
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

  // Live trace data
  const liveSamples = snapshot.live_trace || [];
  const refSamples = snapshot.ref_trace || [];
  const maxTraceDist = Math.max(frame?.track_length || 4000, 100, ...liveSamples.map((s) => s.dist_m));
  const maxTraceSpd = Math.max(200, ...liveSamples.map((s) => s.speed_kph), ...refSamples.map((s) => s.speed_kph));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* Strategy Bar */}
      <div
        className="panel"
        style={{
          background: modeStyle.bg,
          borderColor: modeStyle.border,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 14,
          flexWrap: 'wrap',
          padding: '10px 14px',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="badge mono" style={{ background: modeStyle.border, color: '#070a0f', fontSize: 12 }}>
              {strat.mode}
            </span>
            <span style={{ fontSize: 15, fontWeight: 700, color: modeStyle.text }}>{strat.headline}</span>
          </div>
          {strat.reasons.length > 0 && <div style={{ marginTop: 4, fontSize: 12, color: '#cbd5e1' }}>{strat.reasons.join('  •  ')}</div>}
        </div>
        <div className="mono" style={{ display: 'flex', gap: 18, fontSize: 12, alignItems: 'center' }}>
          <div>
            <div style={{ color: '#7d8da6', fontSize: 10 }}>GAP AHEAD</div>
            <div style={{ fontWeight: 700 }}>{strat.gap_front_s !== null ? `-${strat.gap_front_s.toFixed(2)}s` : '--'}</div>
          </div>
          <div>
            <div style={{ color: '#7d8da6', fontSize: 10 }}>GAP BEHIND</div>
            <div style={{ fontWeight: 700 }}>{strat.gap_behind_s !== null ? `+${strat.gap_behind_s.toFixed(2)}s` : '--'}</div>
          </div>
          <div>
            <div style={{ color: '#7d8da6', fontSize: 10 }}>POSITION</div>
            <div style={{ fontWeight: 700 }}>{frame ? `P${frame.position}/${frame.num_cars}` : '--'}</div>
          </div>
          {onSpeakText && (
            <button
              className="btn"
              style={{ padding: '4px 8px', fontSize: 11, display: 'inline-flex', alignItems: 'center', gap: 4 }}
              onClick={() => onSpeakText(`${strat.mode}. ${strat.headline}`)}
              title="Read strategy call out loud"
            >
              <Volume2 size={12} /> Read
            </button>
          )}
        </div>
      </div>

      {/* Primary Row: Live Timing/Inputs + Merged Live Traces | Tires/Fuel/Map | Radio */}
      <div className="grid-3">
        <div className="panel">
          <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Gauge size={13} /> Live Timing, Inputs & Lap Traces
          </div>
          {frame ? (
            <>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 8 }}>
                <div>
                  <div style={{ fontSize: 10, color: '#7d8da6' }}>LAP {frame.lap_number}</div>
                  <div className="mono" style={{ fontSize: 24, fontWeight: 800 }}>{fmtLap(frame.lap_time_current)}</div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: 10, color: '#7d8da6' }}>DELTA VS PB</div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 20,
                      fontWeight: 800,
                      color: frame.time_delta_best <= 0 ? '#4ade80' : '#f87171',
                    }}
                  >
                    {frame.time_delta_best >= 0 ? `+${frame.time_delta_best.toFixed(3)}` : frame.time_delta_best.toFixed(3)}s
                  </div>
                </div>
              </div>

              <div className="mono" style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 10, color: '#94a3b8' }}>
                <span>PB: {fmtLap(frame.lap_time_best)}</span>
                <span>PREV: {fmtLap(frame.lap_time_previous)}</span>
              </div>

              <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 10 }}>
                <div style={{ background: '#070a0f', border: '1px solid #1b2432', padding: '6px 14px', borderRadius: 4, textAlign: 'center', minWidth: 62 }}>
                  <div style={{ fontSize: 10, color: '#7d8da6' }}>GEAR</div>
                  <div className="mono" style={{ fontSize: 24, fontWeight: 800, color: '#38bdf8' }}>
                    {frame.gear <= -2 ? '--' : frame.gear === -1 ? 'R' : frame.gear === 0 ? 'N' : frame.gear}
                  </div>
                </div>
                <div style={{ flex: 1 }}>
                  <div className="mono" style={{ fontSize: 21, fontWeight: 800 }}>
                    {frame.car_speed_kph.toFixed(0)} <span style={{ fontSize: 12, color: '#7d8da6' }}>km/h</span>
                  </div>
                  <div className="mono" style={{ fontSize: 11, color: '#7d8da6' }}>
                    {frame.rpm.toFixed(0)} / {frame.max_rpm.toFixed(0)} RPM
                  </div>
                </div>
              </div>

              {/* Live Throttle & Brake Bars */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 2 }}>
                    <span>THROTTLE</span>
                    <span className="mono">{(frame.throttle * 100).toFixed(0)}%</span>
                  </div>
                  <div style={{ height: 7, background: '#070a0f', borderRadius: 3, overflow: 'hidden' }}>
                    <div style={{ width: `${frame.throttle * 100}%`, height: '100%', background: '#22c55e' }} />
                  </div>
                </div>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, marginBottom: 2 }}>
                    <span>BRAKE {frame.abs_active && <strong style={{ color: '#facc15' }}>[ABS]</strong>}</span>
                    <span className="mono">{(frame.brake * 100).toFixed(0)}%</span>
                  </div>
                  <div style={{ height: 7, background: '#070a0f', borderRadius: 3, overflow: 'hidden' }}>
                    <div style={{ width: `${frame.brake * 100}%`, height: '100%', background: '#ef4444' }} />
                  </div>
                </div>
              </div>

              {/* Merged Live Lap Traces (Speed + Throttle/Brake) */}
              <div style={{ borderTop: '1px solid #1b2432', paddingTop: 8 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: '#7d8da6', marginBottom: 4 }}>
                  <span>LIVE SPEED TRACE (VS PB)</span>
                  <span className="mono">{frame.lap_distance.toFixed(0)}m / {frame.track_length.toFixed(0)}m</span>
                </div>
                <svg viewBox="0 0 360 64" style={{ width: '100%', height: 64, background: '#070a0f', borderRadius: 4, border: '1px solid #151c27', marginBottom: 6 }}>
                  {refSamples.length > 0 && (
                    <polyline fill="none" stroke="#475569" strokeDasharray="3 3" strokeWidth="1.2" points={buildMiniPolyline(refSamples, maxTraceDist, 360, 64, (s) => s.speed_kph, 0, maxTraceSpd)} />
                  )}
                  <polyline fill="none" stroke="#38bdf8" strokeWidth="1.8" points={buildMiniPolyline(liveSamples, maxTraceDist, 360, 64, (s) => s.speed_kph, 0, maxTraceSpd)} />
                </svg>

                <div style={{ fontSize: 10, color: '#7d8da6', marginBottom: 4 }}>LIVE THROTTLE (GREEN) & BRAKE (RED)</div>
                <svg viewBox="0 0 360 52" style={{ width: '100%', height: 52, background: '#070a0f', borderRadius: 4, border: '1px solid #151c27' }}>
                  <polyline fill="none" stroke="#22c55e" strokeWidth="1.5" points={buildMiniPolyline(liveSamples, maxTraceDist, 360, 52, (s) => s.throttle, 0, 1)} />
                  <polyline fill="none" stroke="#ef4444" strokeWidth="1.5" points={buildMiniPolyline(liveSamples, maxTraceDist, 360, 52, (s) => s.brake, 0, 1)} />
                </svg>
              </div>
            </>
          ) : (
            <div style={{ color: '#7d8da6', fontSize: 13, padding: '24px 0' }}>Waiting for RaceRoom telemetry frames...</div>
          )}
        </div>

        <div className="panel">
          <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Fuel size={13} /> Tires, Brakes, Fuel & Track Map
          </div>
          <div className="wheel-grid" style={{ marginBottom: 10 }}>
            {wheels.map(({ key, label }) => {
              const temp = frame ? frame.tire_temp_center[key] : 0;
              const wear = strat.tire_wear_pct[key];
              const brk = frame ? frame.brake_temp[key] : 0;
              const status = strat.tire_temp_status[key] || 'optimal';
              return (
                <div key={key} className="wheel-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, fontWeight: 700, marginBottom: 2 }}>
                    <span>{label}</span>
                    <span style={{ color: tempBadgeColor(status), textTransform: 'uppercase', fontSize: 10 }}>{status}</span>
                  </div>
                  <div className="mono" style={{ fontSize: 18, fontWeight: 800 }}>{temp.toFixed(1)}°C</div>
                  <div className="mono" style={{ fontSize: 11, color: '#7d8da6', marginTop: 1 }}>
                    Life {wear.toFixed(1)}% · Brk {brk.toFixed(0)}°C
                  </div>
                </div>
              );
            })}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, background: '#070a0f', border: '1px solid #1b2432', padding: 8, borderRadius: 4, marginBottom: 10 }}>
            <div>
              <div style={{ fontSize: 10, color: '#7d8da6' }}>FUEL LEFT</div>
              <div className="mono" style={{ fontSize: 15, fontWeight: 700 }}>{strat.fuel_left_l.toFixed(1)} L</div>
            </div>
            <div>
              <div style={{ fontSize: 10, color: '#7d8da6' }}>BURN / LAP</div>
              <div className="mono" style={{ fontSize: 15, fontWeight: 700 }}>{strat.fuel_per_lap_l.toFixed(2)} L</div>
            </div>
            <div>
              <div style={{ fontSize: 10, color: '#7d8da6' }}>FUEL LAPS</div>
              <div className="mono" style={{ fontSize: 15, fontWeight: 700, color: strat.laps_remaining_on_fuel < 2.0 ? '#ef4444' : '#4ade80' }}>
                {strat.laps_remaining_on_fuel.toFixed(1)}
              </div>
            </div>
          </div>

          {trackSvg}
        </div>

        <div className="panel" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
          <div className="panel-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Radio size={13} /> Pit-Wall Voice Radio
            </span>
            <span
              className="badge"
              style={{
                background: snapshot.ptt_active ? '#dc2626' : '#162032',
                color: snapshot.ptt_active ? '#fff' : '#8b9bb4',
              }}
            >
              <Mic size={11} /> {snapshot.ptt_active ? 'PTT TRANSMITTING' : 'PTT READY'}
            </span>
          </div>

          <div
            ref={radioScrollRef}
            style={{ flex: 1, minHeight: 210, maxHeight: 310, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 8 }}
          >
            {radioFeed.length === 0 ? (
              <div style={{ color: '#64748b', fontSize: 12 }}>Proactive alerts & PTT voice transcripts appear here.</div>
            ) : (
              radioFeed.map((ev) => (
                <div
                  key={ev.id}
                  style={{
                    padding: '7px 9px',
                    borderRadius: 4,
                    background: ev.speaker === 'driver' ? '#131d2d' : '#070a0f',
                    borderLeft: `2px solid ${ev.speaker === 'driver' ? '#38bdf8' : ev.priority === 'critical' ? '#ef4444' : '#22c55e'}`,
                  }}
                >
                  <div style={{ fontSize: 10, color: '#7d8da6', marginBottom: 2, display: 'flex', justifyContent: 'space-between' }}>
                    <span>
                      {ev.speaker === 'driver' ? 'DRIVER' : 'ENGINEER'} · L{ev.lap_number}
                      {ev.category ? ` · ${ev.category.toUpperCase()}` : ''}
                    </span>
                    {onSpeakText && ev.speaker === 'engineer' && (
                      <button
                        onClick={() => onSpeakText(ev.text)}
                        style={{ background: 'none', border: 'none', color: '#7d8da6', cursor: 'pointer', padding: 0 }}
                        title="Replay voice"
                      >
                        <Volume2 size={11} />
                      </button>
                    )}
                  </div>
                  <div style={{ fontSize: 12 }}>{ev.text}</div>
                </div>
              ))
            )}
          </div>

          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', marginBottom: 8 }}>
            {['Fuel status?', 'Rivals?', 'Weather & flags?', 'How is my racing line?'].map((q) => (
              <button key={q} className="btn" style={{ fontSize: 11, padding: '3px 7px' }} onClick={() => submitRadio(q)}>
                {q}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitRadio(question);
            }}
            style={{ display: 'flex', gap: 6 }}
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
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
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
            <AlertTriangle size={13} /> Latest Lap Corner Deltas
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
