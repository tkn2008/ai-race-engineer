import React, { useState } from 'react';
import { Eye, ShieldCheck, ShieldOff, Sparkles } from 'lucide-react';
import { patchVisionConfig, triggerVisionAnalyze } from '../api/client';
import { VisionEvaluation, VisionStatus } from '../types';

interface Props {
  status: VisionStatus | null;
  history: VisionEvaluation[];
  compact?: boolean;
  onStatusChange?: (s: VisionStatus) => void;
  onNewEvaluation?: (ev: VisionEvaluation) => void;
}

export const VisionCoachPanel: React.FC<Props> = ({
  status,
  history,
  compact = false,
  onStatusChange,
  onNewEvaluation,
}) => {
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const cfg = status?.config;
  const latest = history[0] ?? null;

  const toggleEnabled = async () => {
    if (!cfg) return;
    try {
      const next = await patchVisionConfig({ enabled: !cfg.enabled });
      onStatusChange?.(next);
    } catch {
      setFeedback('Failed to update Vision enabled setting');
    }
  };

  const togglePassive = async () => {
    if (!cfg) return;
    try {
      const next = await patchVisionConfig({ passive_enabled: !cfg.passive_enabled });
      onStatusChange?.(next);
    } catch {
      setFeedback('Failed to update Passive Vision setting');
    }
  };

  const runAnalyze = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await triggerVisionAnalyze(question.trim() || undefined);
      onStatusChange?.(res.status);
      if (res.ok && res.evaluation) {
        onNewEvaluation?.(res.evaluation);
        setQuestion('');
      } else if (res.skipped_reason) {
        setFeedback(res.skipped_reason);
      }
    } catch {
      setFeedback('Failed to call vision analyze endpoint');
    } finally {
      setBusy(false);
    }
  };

  const isAllowed = Boolean(status?.capture_allowed);

  return (
    <div className="panel">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <div className="panel-title" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
          <Eye size={14} /> AI Screen Vision (RaceRoom ONLY)
        </div>
        <span
          className="badge"
          style={{
            background: isAllowed ? '#052e16' : '#1e293b',
            color: isAllowed ? '#86efac' : '#cbd5e1',
            fontSize: 11,
          }}
        >
          {isAllowed ? <ShieldCheck size={12} /> : <ShieldOff size={12} />}
          {status ? status.guard_state : 'loading'}
        </span>
      </div>

      {/* Controls */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10, alignItems: 'center' }}>
        <button className={`btn ${cfg?.enabled ? 'btn-primary' : ''}`} onClick={toggleEnabled}>
          {cfg?.enabled ? 'Vision: ON' : 'Vision: OFF'}
        </button>
        <button className={`btn ${cfg?.passive_enabled ? 'btn-primary' : ''}`} disabled={!cfg?.enabled} onClick={togglePassive}>
          {cfg?.passive_enabled ? 'Passive: ON' : 'Passive: OFF'}
        </button>
        <button className="btn" disabled={!cfg?.enabled || busy} onClick={runAnalyze} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Sparkles size={13} /> {busy ? 'Analyzing...' : 'Analyze Now'}
        </button>
      </div>

      <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 10 }}>
        {status?.guard_reason || 'Checking RaceRoom window guard...'} · Model:{' '}
        <span className="mono">{cfg?.model || 'qwen2.5vl:7b'}</span>
        {status?.ollama_vision_ready === false && status?.config.enabled && (
          <span style={{ color: '#f59e0b', marginLeft: 6 }}>(Ollama vision model not ready)</span>
        )}
      </div>

      {feedback && (
        <div style={{ background: '#451a03', color: '#fcd34d', padding: '6px 10px', borderRadius: 6, fontSize: 12, marginBottom: 10 }}>
          {feedback}
        </div>
      )}

      {!compact && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <input
            className="input"
            style={{ flex: 1 }}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Optional active question (e.g. Did I clip the inside apex curb?)"
          />
        </div>
      )}

      {latest ? (
        <div style={{ background: '#0b111c', padding: 12, borderRadius: 8, borderLeft: '3px solid #38bdf8' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
            <span className="mono" style={{ fontWeight: 800, fontSize: 14, color: '#38bdf8' }}>
              LINE SCORE: {latest.driving_score ?? '--'}/100 ({latest.driving_line_rating})
            </span>
            <span className="mono" style={{ fontSize: 11, color: '#94a3b8' }}>
              Lap {latest.lap_number} {latest.corner_name ? `· ${latest.corner_name}` : ''} · {latest.latency_ms}ms
            </span>
          </div>
          <div style={{ fontSize: 13, fontWeight: 600, color: '#f1f5f9', marginBottom: 6 }}>{latest.coaching_tip}</div>
          <div style={{ fontSize: 12, color: '#94a3b8' }}>
            Apex: <strong>{latest.apex_verdict}</strong> · Track limits: <strong>{latest.track_limits_status}</strong> · Lighting:{' '}
            <strong>{latest.visual_lighting}</strong>
          </div>
          {!compact && (
            <div style={{ marginTop: 8, fontSize: 12, color: '#cbd5e1', display: 'grid', gap: 4 }}>
              <div>Entry: {latest.entry_line}</div>
              <div>Apex: {latest.apex_note}</div>
              <div>Exit / Curbs: {latest.exit_usage} {latest.curb_usage}</div>
            </div>
          )}
        </div>
      ) : (
        <div style={{ color: '#64748b', fontSize: 12 }}>
          Enable Vision while RaceRoom is in the foreground (Borderless Windowed) to evaluate your racing line, apexes, and track limits.
        </div>
      )}

      {!compact && status && status.audit_log.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <div className="panel-title">Privacy Audit Log (Metadata Only)</div>
          <table className="table">
            <thead>
              <tr>
                <th>Trigger</th>
                <th>State</th>
                <th>Process</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody className="mono">
              {status.audit_log.slice(-8).reverse().map((a, i) => (
                <tr key={i}>
                  <td>{a.trigger}</td>
                  <td style={{ color: a.allowed ? '#4ade80' : '#f59e0b' }}>{a.state}</td>
                  <td>{a.verified_process || '--'}</td>
                  <td>{a.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
