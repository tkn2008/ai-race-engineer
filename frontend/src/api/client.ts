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
