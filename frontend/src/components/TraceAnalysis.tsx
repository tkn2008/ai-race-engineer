import React, { useEffect, useState } from 'react';
import { DistanceSample, LapSummary } from '../types';

interface Props {
  sessionId: string | null;
  laps: LapSummary[];
  liveTrace?: DistanceSample[];
  refTrace?: DistanceSample[];
  trackLength?: number;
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
      const y = height - norm * (height - 14) - 7;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
}

export const TraceAnalysis: React.FC<Props> = ({
  sessionId,
  laps,
  liveTrace = [],
  refTrace = [],
  trackLength = 4000,
}) => {
  const [selectedLap, setSelectedLap] = useState<'live' | number>('live');
  const [histSamples, setHistSamples] = useState<DistanceSample[]>([]);
  const [histRefSamples, setHistRefSamples] = useState<DistanceSample[]>([]);
  const [refLapNum, setRefLapNum] = useState<number | null>(null);

  useEffect(() => {
    setSelectedLap('live');
    setHistSamples([]);
    setHistRefSamples([]);
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId || selectedLap === 'live') return;
    fetch(`/api/sessions/${sessionId}/laps/${selectedLap}/trace`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) {
          setHistSamples(data.samples || []);
          setHistRefSamples(data.reference_samples || []);
          setRefLapNum(data.reference_lap_number ?? null);
        }
      })
      .catch(() => {});
  }, [sessionId, selectedLap]);

  const isLive = selectedLap === 'live';
  const samples = isLive ? liveTrace : histSamples;
  const refSamples = isLive ? refTrace : histRefSamples;

  if (!isLive && !laps.length) {
    return (
      <div className="panel" style={{ color: '#94a3b8' }}>
        Drive on track to see Live Lap Traces, or complete a lap to inspect historical overlays.
      </div>
    );
  }

  const maxDist = Math.max(
    trackLength,
    100,
    ...samples.map((s) => s.dist_m),
    ...refSamples.map((s) => s.dist_m)
  );
  const maxSpeed = Math.max(200, ...samples.map((s) => s.speed_kph), ...refSamples.map((s) => s.speed_kph));
  const maxDelta = Math.max(0.5, ...samples.map((s) => Math.abs(s.delta_s)));
  const activeSummary = typeof selectedLap === 'number' ? laps.find((l) => l.lap_number === selectedLap) : undefined;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <span style={{ fontWeight: 700, fontSize: 15 }}>
            {isLive ? 'Live Lap Trace (In Progress)' : `Lap ${selectedLap} Trace Overlay`}
          </span>
          <span style={{ marginLeft: 10, fontSize: 13, color: '#94a3b8' }}>
            Blue = {isLive ? 'Live Car' : 'Selected Lap'} · Dashed Gray = Personal Best {refLapNum ? `(Lap ${refLapNum})` : ''}
          </span>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button
            className={`btn mono ${isLive ? 'btn-primary' : ''}`}
            onClick={() => setSelectedLap('live')}
          >
            ● LIVE LAP
          </button>
          {laps.map((l) => (
            <button
              key={l.lap_number}
              className={`btn mono ${selectedLap === l.lap_number ? 'btn-primary' : ''}`}
              onClick={() => setSelectedLap(l.lap_number)}
            >
              L{l.lap_number}: {l.lap_time_s.toFixed(2)}s {l.is_best ? '★' : ''}
            </button>
          ))}
        </div>
      </div>

      {/* Speed & Delta Chart */}
      <div className="panel">
        <div className="panel-title">Speed (km/h) & Cumulative Time Delta (s)</div>
        <svg viewBox="0 0 900 180" style={{ width: '100%', height: 180, background: '#0b111c', borderRadius: 8 }}>
          {refSamples.length > 0 && (
            <polyline
              fill="none"
              stroke="#64748b"
              strokeDasharray="4 4"
              strokeWidth="1.8"
              points={buildPolyline(refSamples, maxDist, 900, 180, (s) => s.speed_kph, 0, maxSpeed)}
            />
          )}
          <polyline
            fill="none"
            stroke="#38bdf8"
            strokeWidth="2.2"
            points={buildPolyline(samples, maxDist, 900, 180, (s) => s.speed_kph, 0, maxSpeed)}
          />
        </svg>

        <div className="panel-title" style={{ marginTop: 12 }}>Δt vs Reference Lap (±{maxDelta.toFixed(2)}s)</div>
        <svg viewBox="0 0 900 100" style={{ width: '100%', height: 100, background: '#0b111c', borderRadius: 8 }}>
          <line x1="0" y1="50" x2="900" y2="50" stroke="#334155" strokeWidth="1" />
          <polyline
            fill="none"
            stroke="#f59e0b"
            strokeWidth="2"
            points={buildPolyline(samples, maxDist, 900, 100, (s) => -s.delta_s, -maxDelta, maxDelta)}
          />
        </svg>

        <div className="panel-title" style={{ marginTop: 12 }}>Throttle (Green) & Brake (Red)</div>
        <svg viewBox="0 0 900 110" style={{ width: '100%', height: 110, background: '#0b111c', borderRadius: 8 }}>
          <polyline
            fill="none"
            stroke="#22c55e"
            strokeWidth="1.8"
            points={buildPolyline(samples, maxDist, 900, 110, (s) => s.throttle, 0, 1)}
          />
          <polyline
            fill="none"
            stroke="#ef4444"
            strokeWidth="1.8"
            points={buildPolyline(samples, maxDist, 900, 110, (s) => s.brake, 0, 1)}
          />
        </svg>
      </div>

      {activeSummary && activeSummary.corners.length > 0 && (
        <div className="panel">
          <div className="panel-title">Lap {activeSummary.lap_number} Corner Breakdown</div>
          <table className="table">
            <thead>
              <tr>
                <th>Corner</th>
                <th>Delta</th>
                <th>Peak Brake</th>
                <th>Trail Score</th>
                <th>Min Speed</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody className="mono">
              {activeSummary.corners.map((c) => (
                <tr key={c.corner_id}>
                  <td style={{ fontWeight: 700 }}>{c.name}</td>
                  <td style={{ color: c.delta_vs_best_s > 0.05 ? '#f87171' : '#4ade80' }}>
                    {c.delta_vs_best_s >= 0 ? `+${c.delta_vs_best_s.toFixed(3)}s` : `${c.delta_vs_best_s.toFixed(3)}s`}
                  </td>
                  <td>{c.peak_brake_pct.toFixed(0)}%</td>
                  <td>{(c.trail_brake_score * 100).toFixed(0)}%</td>
                  <td>{c.min_speed_kph.toFixed(1)} km/h</td>
                  <td>
                    {c.front_lockup ? 'LOCKUP ' : ''}
                    {c.rear_wheelspin ? 'WHEELSPIN ' : ''}
                    {!c.front_lockup && !c.rear_wheelspin ? 'Clean' : ''}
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
