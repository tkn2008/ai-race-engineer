import React from 'react';
import { CloudSun, Flag, ShieldAlert } from 'lucide-react';
import { SessionConditions } from '../types';

interface Props {
  conditions?: SessionConditions;
}

export const TrackConditionsPanel: React.FC<Props> = ({ conditions }) => {
  if (!conditions) {
    return (
      <div className="panel">
        <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <CloudSun size={14} /> Weather, Track & Session Conditions
        </div>
        <div style={{ color: '#64748b', fontSize: 13 }}>Waiting for session condition telemetry...</div>
      </div>
    );
  }

  const w = conditions.weather;
  const f = conditions.flags;

  return (
    <div className="panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <div className="panel-title" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
          <CloudSun size={14} /> Weather & Track Conditions
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <span className="badge" style={{ background: '#0f172a', color: '#93c5fd', fontSize: 10 }}>
            TELEMETRY PROXIES
          </span>
          <span
            className="badge"
            style={{
              background: w.provenance === 'telemetry_plus_vision' ? '#052e16' : '#1e293b',
              color: w.provenance === 'telemetry_plus_vision' ? '#86efac' : '#94a3b8',
              fontSize: 10,
            }}
          >
            {w.provenance === 'telemetry_plus_vision' ? 'VISION CUE ACTIVE' : 'WEATHER N/A IN $R3E'}
          </span>
        </div>
      </div>

      {/* Honest Weather / Surface Summary */}
      <div style={{ background: '#0b111c', padding: 10, borderRadius: 8, marginBottom: 10, fontSize: 13 }}>
        <div style={{ color: '#e2e8f0', fontWeight: 600 }}>{w.thermal_proxy_summary}</div>
        <div style={{ color: '#94a3b8', fontSize: 12, marginTop: 4 }}>
          Native air/track temp & rain sensors: <strong>N/A in RaceRoom ($R3E v3.6)</strong>
          {w.vision_lighting !== 'unknown' && (
            <span>
              {' '}
              · Visual: <strong>{w.vision_lighting}</strong> / <strong>{w.vision_visibility}</strong>
            </span>
          )}
        </div>
        {w.vision_surface_cue && (
          <div style={{ color: '#86efac', fontSize: 12, marginTop: 2 }}>Vision cue: {w.vision_surface_cue}</div>
        )}
      </div>

      {/* Flags & Pit Window */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 10 }}>
        <div style={{ background: '#0b111c', padding: 8, borderRadius: 8 }}>
          <div style={{ fontSize: 10, color: '#94a3b8', display: 'flex', alignItems: 'center', gap: 4 }}>
            <Flag size={11} /> TRACK FLAGS
          </div>
          <div className="mono" style={{ fontSize: 13, fontWeight: 700, marginTop: 2 }}>
            {f.black ? (
              <span style={{ color: '#ef4444' }}>BLACK FLAG</span>
            ) : f.yellow ? (
              <span style={{ color: '#facc15' }}>YELLOW</span>
            ) : f.blue ? (
              <span style={{ color: '#38bdf8' }}>BLUE FLAG</span>
            ) : (
              <span style={{ color: '#4ade80' }}>GREEN</span>
            )}
          </div>
        </div>

        <div style={{ background: '#0b111c', padding: 8, borderRadius: 8 }}>
          <div style={{ fontSize: 10, color: '#94a3b8' }}>PIT WINDOW</div>
          <div className="mono" style={{ fontSize: 13, fontWeight: 700, marginTop: 2, textTransform: 'uppercase' }}>
            <span style={{ color: conditions.pit_window_status === 'open' ? '#4ade80' : '#cbd5e1' }}>
              {conditions.pit_window_status}
            </span>
          </div>
        </div>

        <div style={{ background: '#0b111c', padding: 8, borderRadius: 8 }}>
          <div style={{ fontSize: 10, color: '#94a3b8' }}>OFF-TRACK WHEELS</div>
          <div className="mono" style={{ fontSize: 13, fontWeight: 700, marginTop: 2, color: conditions.off_track_wheels > 0 ? '#f59e0b' : '#4ade80' }}>
            {conditions.off_track_wheels} / 4
          </div>
        </div>
      </div>

      {/* Surface Materials & Damage */}
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: '#94a3b8', flexWrap: 'wrap', gap: 8 }}>
        <div>
          Surface:{' '}
          <span className="mono" style={{ color: '#e2e8f0' }}>
            FL:{conditions.wheel_surface.fl} · FR:{conditions.wheel_surface.fr} · RL:{conditions.wheel_surface.rl} · RR:{conditions.wheel_surface.rr}
          </span>
        </div>
        {conditions.active_penalty && (
          <div style={{ color: '#f87171', fontWeight: 700, display: 'flex', alignItems: 'center', gap: 4 }}>
            <ShieldAlert size={13} /> {conditions.active_penalty}
          </div>
        )}
      </div>
    </div>
  );
};
