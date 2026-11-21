import React, { useState } from 'react';
import { MessageSquare } from 'lucide-react';
import { LapSummary } from '../types';

interface Props {
  sessionId: string | null;
  laps: LapSummary[];
}

interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
}

export const DebriefChat: React.FC<Props> = ({ sessionId, laps }) => {
  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: 'assistant',
      content: 'Ready for your post-stint debrief. Ask where you lost time, how tire temps evolved, or what to adjust next stint.',
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || loading) return;
    const nextMsgs: ChatMsg[] = [...messages, { role: 'user', content: trimmed }];
    setMessages(nextMsgs);
    setInput('');
    setLoading(true);
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, messages: nextMsgs }),
      });
      const data = await res.json();
      setMessages([...nextMsgs, { role: 'assistant', content: data.reply }]);
    } catch {
      setMessages([...nextMsgs, { role: 'assistant', content: 'Failed to reach backend debrief API.' }]);
    } finally {
      setLoading(false);
    }
  };

  const bestLap = laps.find((l) => l.is_best);

  return (
    <div className="grid-2">
      <div className="panel">
        <div className="panel-title">Stint Summary</div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 14 }}>
          <div style={{ background: '#0b111c', padding: 10, borderRadius: 8 }}>
            <div style={{ fontSize: 11, color: '#94a3b8' }}>COMPLETED LAPS</div>
            <div className="mono" style={{ fontSize: 22, fontWeight: 800 }}>{laps.length}</div>
          </div>
          <div style={{ background: '#0b111c', padding: 10, borderRadius: 8 }}>
            <div style={{ fontSize: 11, color: '#94a3b8' }}>SESSION BEST</div>
            <div className="mono" style={{ fontSize: 22, fontWeight: 800, color: '#4ade80' }}>
              {bestLap ? `${bestLap.lap_time_s.toFixed(3)}s` : '--'}
            </div>
          </div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {[
            'Where am I losing the most time compared to my best lap?',
            'How are my tire temperatures and degradation looking across the stint?',
            'Should I push harder or conserve tires and fuel on the next stint?',
          ].map((prompt) => (
            <button key={prompt} className="btn" style={{ textAlign: 'left' }} onClick={() => sendMessage(prompt)}>
              {prompt}
            </button>
          ))}
        </div>
      </div>

      <div className="panel" style={{ display: 'flex', flexDirection: 'column', minHeight: 460 }}>
        <div className="panel-title" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <MessageSquare size={14} /> AI Race Engineer Debrief
        </div>
        <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 12 }}>
          {messages.map((m, idx) => (
            <div
              key={idx}
              style={{
                padding: '10px 12px',
                borderRadius: 8,
                background: m.role === 'user' ? '#1e3a8a' : '#0b111c',
                alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                maxWidth: '90%',
                whiteSpace: 'pre-wrap',
                fontSize: 13,
              }}
            >
              {m.content}
            </div>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(input);
          }}
          style={{ display: 'flex', gap: 8 }}
        >
          <input
            className="input"
            style={{ flex: 1 }}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about braking points, tire deg, strategy..."
          />
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? 'Thinking...' : 'Ask'}
          </button>
        </form>
      </div>
    </div>
  );
};
