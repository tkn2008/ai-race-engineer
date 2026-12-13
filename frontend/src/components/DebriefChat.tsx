import React, { useState } from 'react';
import { MessageSquare } from 'lucide-react';
import { sendDebriefChat } from '../api/client';
import { LapSummary } from '../types';

export interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
  usedOllama?: boolean;
}

interface Props {
  sessionId: string | null;
  laps: LapSummary[];
  messages: ChatMsg[];
  setMessages: React.Dispatch<React.SetStateAction<ChatMsg[]>>;
}

export const DebriefChat: React.FC<Props> = ({ sessionId, laps, messages, setMessages }) => {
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
      const data = await sendDebriefChat(
        sessionId,
        nextMsgs.map((m) => ({ role: m.role, content: m.content }))
      );
      setMessages([...nextMsgs, { role: 'assistant', content: data.reply, usedOllama: Boolean(data.used_ollama) }]);
    } catch {
      setMessages([...nextMsgs, { role: 'assistant', content: 'Failed to reach backend debrief API.', usedOllama: false }]);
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
            'Analyze my rival battles, closing rates, and pit strategy.',
            'Summarize my driving line and apex consistency from AI Vision.',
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
              {m.role === 'assistant' && m.usedOllama !== undefined && (
                <div style={{ fontSize: 10, color: m.usedOllama ? '#4ade80' : '#f59e0b', marginBottom: 4, fontWeight: 700 }}>
                  {m.usedOllama ? 'OLLAMA AI' : 'DETERMINISTIC FALLBACK'}
                </div>
              )}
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
            placeholder="Ask about braking points, rivals, vision line, strategy..."
          />
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? 'Thinking...' : 'Ask'}
          </button>
        </form>
      </div>
    </div>
  );
};
