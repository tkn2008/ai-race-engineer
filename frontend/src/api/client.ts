import { VisionConfig, VisionEvaluation, VisionStatus } from '../types';

export async function fetchState() {
  const res = await fetch('/api/state');
  if (!res.ok) throw new Error('Failed to fetch state');
  return res.json();
}

export async function askRadio(question: string) {
  const res = await fetch('/api/radio/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error('Radio request failed');
  return res.json();
}

export async function sendDebriefChat(sessionId: string | null, messages: Array<{ role: string; content: string }>) {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, messages }),
  });
  if (!res.ok) throw new Error('Debrief chat failed');
  return res.json();
}

export async function patchVisionConfig(patch: Partial<VisionConfig>): Promise<VisionStatus> {
  const res = await fetch('/api/vision/config', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error('Failed to update vision config');
  return res.json();
}

export async function triggerVisionAnalyze(question?: string): Promise<{
  ok: boolean;
  evaluation: VisionEvaluation | null;
  skipped_reason: string | null;
  status: VisionStatus;
}> {
  const res = await fetch('/api/vision/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question: question || null, trigger: 'manual', speak: false }),
  });
  if (!res.ok) throw new Error('Vision analyze request failed');
  return res.json();
}

export async function patchVoiceConfig(patch: { enabled?: boolean; pitwall_readout?: boolean; speak_on_straights_only?: boolean }) {
  const res = await fetch('/api/voice/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error('Failed to update voice config');
  return res.json();
}

export async function speakText(text: string) {
  const res = await fetch('/api/voice/speak', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error('Failed to speak text');
  return res.json();
}

export async function fetchHealth() {
  const res = await fetch('/api/health');
  if (!res.ok) throw new Error('Health check failed');
  return res.json();
}

export async function fetchSetup() {
  const res = await fetch('/api/setup');
  if (!res.ok) throw new Error('Failed to load setup');
  return res.json();
}

export async function saveSetup(payload: Record<string, unknown>) {
  const res = await fetch('/api/setup/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to save setup');
  return res.json();
}
