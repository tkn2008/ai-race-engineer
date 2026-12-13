import React, { useEffect, useState } from 'react';
import { DistanceSample, LapSummary, TelemetryFrame } from '../types';

interface Props {
  sessionId: string | null;
  laps: LapSummary[];
  frame: TelemetryFrame | null;
}

interface LapStats {
  top_speed_kph: number;
  avg_speed_kph: number;
  full_throttle_pct: number;
  braking_pct: number;
  coasting_pct: number;
  max_lat_g: number;
  max_long_g: number;
}

function buildPolyline(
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
      const y = height - norm * (height - 12) - 6;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
}

function nearestSample(samples: DistanceSample[], distM: number): DistanceSample | null {
  if (!samples.length) return null;
  let best = samples[0];
  let bestDiff = Math.abs(best.dist_m - distM);
  for (let i = 1; i < samples.length; i++) {
    const d = Math.abs(samples[i].dist_m - distM);
    if (d < bestDiff) {
      bestDiff = d;
      best = samples[i];
    }
  }
  return best;
}

export const InDepthAnalysis: React.FC<Props> = ({ sessionId, laps, frame }) => {
  const [selectedLap, setSelectedLap] = useState<number | null>(null);
  const [samples, setSamples] = useState<DistanceSample[]>([]);
  const [refSamples, setRefSamples] = useState<DistanceSample[]>([]);
  const [refLapNum, setRefLapNum] = useState<number | null>(null);
  const [stats, setStats] = useState<LapStats | null>(null);
  const [hoverDist, setHoverDist] = useState<number | null>(null);

  useEffect(() => {
    setSelectedLap(null);
    setSamples([]);
    setRefSamples([]);
    setStats(null);
  }, [sessionId]);

  useEffect(() => {
    if (laps.length > 0 && selectedLap === null) {
      setSelectedLap(laps[laps.length - 1].lap_number);
    }
  }, [laps, selectedLap]);

  useEffect(() => {
    if (!sessionId || selectedLap === null) return;
    fetch(`/api/sessions/${sessionId}/laps/${selectedLap}/trace`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) {
          setSamples(data.samples || []);
          setRefSamples(data.reference_samples || []);
          setRefLapNum(data.reference_lap_number ?? null);
          setStats(data.stats || null);
        }
      })
      .catch(() => {});
  }, [sessionId, selectedLap]);

  if (!laps.length) {
    return (
      <div className="panel" style={{ color: '#8b9bb4' }}>
        Complete at least 1 lap to unlock the MoTeC-style In-Depth telemetry workbook (G-G friction circle, thermal matrix, synchronized channels, and corner scorecard). Live traces are available directly on the <strong>Pit Wall</strong> tab.
      </div>
    );
  }

  const maxDist = Math.max(100, ...samples.map((s) => s.dist_m), ...refSamples.map((s) => s.dist_m));
  const maxSpeed = Math.max(200, ...samples.map((s) => s.speed_kph), ...refSamples.map((s) => s.speed_kph));
  const maxDelta = Math.max(0.5, ...samples.map((s) => Math.abs(s.delta_s)));
  const activeSummary = laps.find((l) => l.lap_number === selectedLap);
  const bestTime = Math.min(...laps.filter((l) => l.valid).map((l) => l.lap_time_s), Infinity);

  const cursorSample = hoverDist !== null ? nearestSample(samples, hoverDist) : null;
  const cursorRef = hoverDist !== null ? nearestSample(refSamples, hoverDist) : null;
  const cursorX = hoverDist !== null ? (hoverDist / maxDist) * 900 : null;

  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
    setHoverDist(ratio * maxDist);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* Lap Selector Bar */}
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <span style={{ fontWeight: 700, fontSize: 14 }}>In-Depth Telemetry Workbook</span>
          <span style={{ marginLeft: 10, fontSize: 12, color: '#7d8da6' }}>
            Cyan = Lap {selectedLap} · Dashed = PB {refLapNum ? `(L${refLapNum})` : ''} · Hover charts to inspect any meter
          </span>
        </div>
        <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
          {laps.map((l) => (
            <button
              key={l.lap_number}
              className={`btn mono ${selectedLap === l.lap_number ? 'btn-primary' : ''}`}
              onClick={() => setSelectedLap(l.lap_number)}
            >
              L{l.lap_number} {l.lap_time_s.toFixed(2)}s {l.is_best ? '★' : ''}
            </button>
          ))}
        </div>
      </div>

      {/* Lap KPI Strip */}
      {activeSummary && (
        <div className="panel" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 10 }}>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>LAP TIME</div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 800 }}>{activeSummary.lap_time_s.toFixed(3)}s</div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>DELTA VS PB</div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 800, color: activeSummary.is_best ? '#4ade80' : '#f87171' }}>
              {Number.isFinite(bestTime) ? `${(activeSummary.lap_time_s - bestTime) >= 0 ? '+' : ''}${(activeSummary.lap_time_s - bestTime).toFixed(3)}s` : '--'}
            </div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>TOP / AVG SPEED</div>
            <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>
              {stats ? `${stats.top_speed_kph} / ${stats.avg_speed_kph}` : '--'} <span style={{ fontSize: 11, color: '#7d8da6' }}>km/h</span>
            </div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>FULL THROTTLE</div>
            <div className="mono" style={{ fontSize: 16, fontWeight: 700, color: '#4ade80' }}>
              {stats ? `${stats.full_throttle_pct}%` : '--'}
            </div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>BRAKING / COAST</div>
            <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>
              {stats ? `${stats.braking_pct}% / ${stats.coasting_pct}%` : '--'}
            </div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>PEAK G (LAT/LONG)</div>
            <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>
              {stats ? `${stats.max_lat_g}g / ${stats.max_long_g}g` : '--'}
            </div>
          </div>
          <div>
            <div className="panel-title" style={{ marginBottom: 2 }}>FUEL USED</div>
            <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>{activeSummary.fuel_used_l.toFixed(2)} L</div>
          </div>
        </div>
      )}

      {/* Interactive Cursor Readout */}
      <div className="panel mono" style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 12, padding: '8px 14px', background: '#090d14' }}>
        <span style={{ color: '#7d8da6' }}>CURSOR:</span>
        <span>Dist: <strong>{cursorSample ? `${cursorSample.dist_m.toFixed(0)}m` : '--'}</strong></span>
        <span>Speed: <strong style={{ color: '#38bdf8' }}>{cursorSample ? `${cursorSample.speed_kph.toFixed(1)}` : '--'}</strong> {cursorRef ? `(PB ${cursorRef.speed_kph.toFixed(1)})` : ''} km/h</span>
        <span>Δt: <strong style={{ color: (cursorSample?.delta_s ?? 0) <= 0 ? '#4ade80' : '#f87171' }}>{cursorSample ? `${cursorSample.delta_s >= 0 ? '+' : ''}${cursorSample.delta_s.toFixed(3)}s` : '--'}</strong></span>
        <span>Thr: <strong style={{ color: '#22c55e' }}>{cursorSample ? `${(cursorSample.throttle * 100).toFixed(0)}%` : '--'}</strong></span>
        <span>Brk: <strong style={{ color: '#ef4444' }}>{cursorSample ? `${(cursorSample.brake * 100).toFixed(0)}%` : '--'}</strong></span>
        <span>Gear: <strong>{cursorSample ? cursorSample.gear : '--'}</strong></span>
        <span>LatG: <strong>{cursorSample ? `${cursorSample.lat_g.toFixed(2)}g` : '--'}</strong></span>
      </div>

      {/* Synchronized Multi-Channel Traces */}
      <div className="panel">
        <div className="panel-title">Speed (km/h)</div>
        <svg viewBox="0 0 900 140" onMouseMove={handleMouseMove} onMouseLeave={() => setHoverDist(null)} style={{ width: '100%', height: 140, background: '#070a0f', borderRadius: 4, cursor: 'crosshair' }}>
          {refSamples.length > 0 && (
            <polyline fill="none" stroke="#475569" strokeDasharray="4 4" strokeWidth="1.5" points={buildPolyline(refSamples, maxDist, 900, 140, (s) => s.speed_kph, 0, maxSpeed)} />
          )}
          <polyline fill="none" stroke="#38bdf8" strokeWidth="2" points={buildPolyline(samples, maxDist, 900, 140, (s) => s.speed_kph, 0, maxSpeed)} />
          {cursorX !== null && <line x1={cursorX} y1="0" x2={cursorX} y2="140" stroke="#94a3b8" strokeWidth="1" strokeDasharray="2 2" />}
        </svg>

        <div className="panel-title" style={{ marginTop: 10 }}>Time Delta Δt (±{maxDelta.toFixed(2)}s)</div>
        <svg viewBox="0 0 900 85" onMouseMove={handleMouseMove} onMouseLeave={() => setHoverDist(null)} style={{ width: '100%', height: 85, background: '#070a0f', borderRadius: 4, cursor: 'crosshair' }}>
          <line x1="0" y1="42.5" x2="900" y2="42.5" stroke="#1e293b" strokeWidth="1" />
          <polyline fill="none" stroke="#f59e0b" strokeWidth="1.8" points={buildPolyline(samples, maxDist, 900, 85, (s) => -s.delta_s, -maxDelta, maxDelta)} />
          {cursorX !== null && <line x1={cursorX} y1="0" x2={cursorX} y2="85" stroke="#94a3b8" strokeWidth="1" strokeDasharray="2 2" />}
        </svg>

        <div className="panel-title" style={{ marginTop: 10 }}>Throttle (Green) & Brake (Red)</div>
        <svg viewBox="0 0 900 95" onMouseMove={handleMouseMove} onMouseLeave={() => setHoverDist(null)} style={{ width: '100%', height: 95, background: '#070a0f', borderRadius: 4, cursor: 'crosshair' }}>
          <polyline fill="none" stroke="#22c55e" strokeWidth="1.7" points={buildPolyline(samples, maxDist, 900, 95, (s) => s.throttle, 0, 1)} />
          <polyline fill="none" stroke="#ef4444" strokeWidth="1.7" points={buildPolyline(samples, maxDist, 900, 95, (s) => s.brake, 0, 1)} />
          {cursorX !== null && <line x1={cursorX} y1="0" x2={cursorX} y2="95" stroke="#94a3b8" strokeWidth="1" strokeDasharray="2 2" />}
        </svg>

        <div className="panel-title" style={{ marginTop: 10 }}>Steering Angle (Purple) & Lateral G (Cyan)</div>
        <svg viewBox="0 0 900 85" onMouseMove={handleMouseMove} onMouseLeave={() => setHoverDist(null)} style={{ width: '100%', height: 85, background: '#070a0f', borderRadius: 4, cursor: 'crosshair' }}>
          <line x1="0" y1="42.5" x2="900" y2="42.5" stroke="#1e293b" strokeWidth="1" />
          <polyline fill="none" stroke="#a855f7" strokeWidth="1.5" points={buildPolyline(samples, maxDist, 900, 85, (s) => s.steer, -1, 1)} />
          <polyline fill="none" stroke="#06b6d4" strokeWidth="1.4" points={buildPolyline(samples, maxDist, 900, 85, (s) => s.lat_g, -2.5, 2.5)} />
          {cursorX !== null && <line x1={cursorX} y1="0" x2={cursorX} y2="85" stroke="#94a3b8" strokeWidth="1" strokeDasharray="2 2" />}
        </svg>
      </div>

      {/* G-G Friction Circle & Tire/Brake Matrix */}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-title">Friction Circle (G-G Diagram)</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <svg viewBox="0 0 200 200" style={{ width: 190, height: 190, background: '#070a0f', borderRadius: 4 }}>
              <circle cx="100" cy="100" r="35" fill="none" stroke="#1e293b" strokeWidth="1" />
              <circle cx="100" cy="100" r="70" fill="none" stroke="#283548" strokeWidth="1" />
              <line x1="100" y1="10" x2="100" y2="190" stroke="#1e293b" strokeWidth="1" />
              <line x1="10" y1="100" x2="190" y2="100" stroke="#1e293b" strokeWidth="1" />
              {samples.filter((_, i) => i % 2 === 0).map((s, idx) => (
                <circle
                  key={idx}
                  cx={100 + Math.max(-2.5, Math.min(2.5, s.lat_g)) * 34}
                  cy={100 - Math.max(-2.5, Math.min(2.5, s.long_g)) * 34}
                  r="1.6"
                  fill={s.brake > 0.1 ? '#ef4444' : s.throttle > 0.5 ? '#22c55e' : '#38bdf8'}
                  opacity="0.7"
                />
              ))}
            </svg>
            <div style={{ fontSize: 12, color: '#8b9bb4', display: 'grid', gap: 6 }}>
              <div>Outer ring = <strong>2.0g</strong> · Inner ring = <strong>1.0g</strong></div>
              <div><span style={{ color: '#22c55e' }}>●</span> Acceleration / Exit</div>
              <div><span style={{ color: '#ef4444' }}>●</span> Braking</div>
              <div><span style={{ color: '#38bdf8' }}>●</span> Trail / Mid-Corner</div>
            </div>
          </div>
        </div>

        {activeSummary && (
          <div className="panel">
            <div className="panel-title">Tire & Brake End-of-Lap Matrix (Lap {activeSummary.lap_number})</div>
            <div className="wheel-grid">
              {(['fl', 'fr', 'rl', 'rr'] as const).map((w) => (
                <div key={w} className="wheel-card">
                  <div style={{ fontSize: 11, fontWeight: 700, color: '#7d8da6', textTransform: 'uppercase' }}>{w}</div>
                  <div className="mono" style={{ fontSize: 16, fontWeight: 700 }}>
                    Avg {activeSummary.avg_tire_temp_c[w].toFixed(1)}°C
                  </div>
                  <div className="mono" style={{ fontSize: 12, color: '#94a3b8' }}>
                    Life {activeSummary.end_tire_wear_pct[w].toFixed(1)}%
                    {frame ? ` · Live Brk ${frame.brake_temp[w].toFixed(0)}°C` : ''}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Full Corner Breakdown */}
      {activeSummary && activeSummary.corners.length > 0 && (
        <div className="panel">
          <div className="panel-title">Corner-by-Corner Telemetry Scorecard (Lap {activeSummary.lap_number})</div>
          <table className="table">
            <thead>
              <tr>
                <th>Corner</th>
                <th>Delta</th>
                <th>Entry / Apex / Exit (km/h)</th>
                <th>Brake Point</th>
                <th>Peak Brake</th>
                <th>Trail Score</th>
                <th>Entry / Mid / Exit Δ</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody className="mono">
              {activeSummary.corners.map((c) => (
                <tr key={c.corner_id}>
                  <td style={{ fontWeight: 700 }}>{c.name}</td>
                  <td style={{ color: c.delta_vs_best_s > 0.05 ? '#f87171' : '#4ade80', fontWeight: 700 }}>
                    {c.delta_vs_best_s >= 0 ? `+${c.delta_vs_best_s.toFixed(3)}s` : `${c.delta_vs_best_s.toFixed(3)}s`}
                  </td>
                  <td>
                    {c.entry_speed_kph.toFixed(0)} / <strong>{c.min_speed_kph.toFixed(0)}</strong> / {c.exit_speed_kph.toFixed(0)}
                  </td>
                  <td>{c.brake_point_m !== null ? `${c.brake_point_m.toFixed(0)}m` : '--'}</td>
                  <td>{c.peak_brake_pct.toFixed(0)}%</td>
                  <td>{(c.trail_brake_score * 100).toFixed(0)}%</td>
                  <td>
                    {c.entry_delta_s.toFixed(2)} / {c.mid_delta_s.toFixed(2)} / {c.exit_delta_s.toFixed(2)}s
                  </td>
                  <td>
                    {c.front_lockup ? 'LOCKUP ' : ''}
                    {c.rear_wheelspin ? 'WHEELSPIN ' : ''}
                    {c.oversteer_corrections >= 2 ? 'OVERSTEER ' : ''}
                    {!c.front_lockup && !c.rear_wheelspin && c.oversteer_corrections < 2 ? 'Clean' : ''}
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
