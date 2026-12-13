import React, { useState } from 'react';
import { Users } from 'lucide-react';
import { RivalCar, RivalsSummary } from '../types';

interface Props {
  rivals?: RivalsSummary;
}

const BATTLE_STYLE: Record<string, { bg: string; text: string }> = {
  clear: { bg: '#0b111c', text: '#94a3b8' },
  hunting: { bg: '#052e16', text: '#86efac' },
  under_pressure: { bg: '#451a03', text: '#fcd34d' },
  side_by_side: { bg: '#450a0a', text: '#fca5a5' },
  blue_flag_traffic: { bg: '#1e3a8a', text: '#93c5fd' },
};

export const RivalsPanel: React.FC<Props> = ({ rivals }) => {
  const [view, setView] = useState<'relative' | 'class' | 'overall'>('relative');

  if (!rivals || rivals.standings.length === 0) {
    return (
      <div className="panel">
        <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <Users size={14} /> Rivals & Traffic
        </div>
        <div style={{ color: '#64748b', fontSize: 13 }}>Waiting for multi-car grid data...</div>
      </div>
    );
  }

  let rows: RivalCar[] = [];
  if (view === 'relative') {
    const player = rivals.standings.find((r) => r.is_player);
    rows = [...rivals.relative_cars, ...(player ? [player] : [])].sort((a, b) => a.position - b.position);
  } else if (view === 'class') {
    rows = rivals.standings.filter((r) => r.same_class);
  } else {
    rows = rivals.standings;
  }

  const bStyle = BATTLE_STYLE[rivals.battle_status] || BATTLE_STYLE.clear;

  return (
    <div className="panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <div className="panel-title" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Users size={14} /> Rivals ({rivals.total_cars} Cars)
        </div>
        <div style={{ display: 'flex', gap: 4 }}>
          {(['relative', 'class', 'overall'] as const).map((tab) => (
            <button
              key={tab}
              className={`btn ${view === tab ? 'btn-primary' : ''}`}
              style={{ fontSize: 11, padding: '4px 8px', textTransform: 'capitalize' }}
              onClick={() => setView(tab)}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {rivals.battle_headline && (
        <div
          style={{
            background: bStyle.bg,
            color: bStyle.text,
            padding: '6px 10px',
            borderRadius: 6,
            fontSize: 12,
            fontWeight: 700,
            marginBottom: 10,
          }}
        >
          {rivals.battle_headline}
        </div>
      )}

      <div style={{ overflowX: 'auto' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Pos</th>
              <th>Driver</th>
              <th>Gap</th>
              <th>Trend</th>
              <th>Last Lap</th>
              <th>Tire / Pit</th>
            </tr>
          </thead>
          <tbody className="mono">
            {rows.map((r) => (
              <tr key={r.slot_id} style={{ background: r.is_player ? '#172554' : 'transparent' }}>
                <td style={{ fontWeight: 700 }}>P{r.position}</td>
                <td>
                  <span style={{ fontWeight: r.is_player ? 800 : 500 }}>{r.driver_name}</span>
                  {!r.same_class && <span style={{ marginLeft: 6, fontSize: 10, color: '#94a3b8' }}>[ALT]</span>}
                  {r.has_penalty && (
                    <span className="badge" style={{ marginLeft: 6, background: '#7f1d1d', color: '#fecaca', fontSize: 10, padding: '1px 5px' }}>
                      PEN
                    </span>
                  )}
                </td>
                <td style={{ color: r.gap_to_player_s === null ? '#64748b' : r.gap_to_player_s < 0 ? '#93c5fd' : '#fcd34d' }}>
                  {r.is_player
                    ? 'YOU'
                    : r.gap_to_player_s !== null
                    ? `${r.gap_to_player_s >= 0 ? '+' : ''}${r.gap_to_player_s.toFixed(2)}s`
                    : '--'}
                </td>
                <td style={{ color: r.gap_trend === 'closing' ? '#4ade80' : r.gap_trend === 'opening' ? '#f87171' : '#94a3b8' }}>
                  {r.is_player || r.closing_rate_s_per_lap === null
                    ? '--'
                    : `${r.closing_rate_s_per_lap >= 0 ? '+' : ''}${r.closing_rate_s_per_lap.toFixed(2)}s/L`}
                </td>
                <td>{r.last_lap_s ? `${r.last_lap_s.toFixed(2)}s` : '--'}</td>
                <td>
                  {r.in_pitlane ? (
                    <span className="badge" style={{ background: '#78350f', color: '#fde68a', fontSize: 10, padding: '1px 6px' }}>
                      PIT
                    </span>
                  ) : (
                    <span style={{ fontSize: 11, color: '#cbd5e1' }}>{r.tire_compound_front}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
