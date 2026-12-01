// Playback metadata, not the model, is the upper bound for displayed evidence.
export function boundedCitation(citation, durationMs) {
  if (!Number.isFinite(durationMs) || durationMs <= 0 || !Number.isSafeInteger(citation?.startMs) || citation.startMs < 0 || citation.startMs >= durationMs) return null
  if (citation.endMs !== null && (!Number.isSafeInteger(citation.endMs) || citation.endMs <= citation.startMs)) return null
  return { startMs: citation.startMs, endMs: citation.endMs === null ? null : Math.min(citation.endMs, Math.floor(durationMs)), clipped: citation.endMs !== null && citation.endMs > durationMs }
}
export function formatAnswerClock(ms) {
  const seconds = Math.floor(ms / 1000)
  const pad = n => String(n).padStart(2, '0')
  const h = Math.floor(seconds / 3600)
  return `${h ? pad(h)+':' : ''}${pad(Math.floor(seconds / 60) % 60)}:${pad(seconds % 60)}`
}
