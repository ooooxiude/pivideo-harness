export const formatEvidenceSource = source => ({
  ASR: '语音内容', OCR: '画面文字', 'ASR+OCR': '语音与画面文字'
}[source?.trim()] || '视频证据')

export function readableEvidenceMarkdown(markdown) {
  // Protect actual code and links. Models also put video references in inline code;
  // translate those only when the entire code span is a recognizable time reference.
  return (markdown || '').replace(
    /(`{3,}|~{3,})[^\n]*\n[\s\S]*?\1|(`+)[^`]*?\2|<(?:code|pre)\b[^>]*>[\s\S]*?<\/(?:code|pre)>|<[^>]*>|!?\[[^\]\n]*\]\([^\n]*?\)|(?<![\w.+-])\[?(?:(?:ASR\+OCR|ASR|OCR)\s*@\s*)?\d+\s*(?:ms\s*)?[-–—至]\s*\d+\s*ms\b\]?|\[\d+:\d{2}(?::\d{2})?\]\s*(?:ASR\+OCR|ASR|OCR)\s*[：:]/g,
    token => {
      const inline = token.match(/^(`+)([^`\n]*)\1$/)
      const candidate = inline ? inline[2].trim() : token
      const range = candidate.match(/^\[?(?:(ASR\+OCR|ASR|OCR)\s*@\s*)?(\d+)\s*(?:ms\s*)?[-–—至]\s*(\d+)\s*ms\]?$/)
      if (range) {
        const start = Number(range[2]), end = Number(range[3])
        if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || end < start) return token
        const source = range[1] ? `${formatEvidenceSource(range[1])} ` : ''
        return `${source}[${videoTime(start)}]–[${videoTime(end)}]`
      }
      return token.replace(/^(\[\d+:\d{2}(?::\d{2})?\]\s*)(ASR\+OCR|ASR|OCR)(\s*[：:])$/,
        (_, time, source, colon) => time + formatEvidenceSource(source) + colon)
    }
  )
}

function videoTime(milliseconds) {
  const seconds = Math.floor(milliseconds / 1000)
  const hours = Math.floor(seconds / 3600)
  const time = `${String(Math.floor(seconds / 60) % 60).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
  return hours ? `${String(hours).padStart(2, '0')}:${time}` : time
}

// Plans are display-only. Never change the stored plan or machine timestamps.
export function formatPlanTimestamps(value) {
  const safe = ms => Number.isSafeInteger(Number(ms)) && Number(ms) >= 0
  return String(value ?? '').replace(/(?<![\d.+-])([0-9]+)\s*(?:(?:ms\s*)?[-–—~～至]\s*([0-9]+)\s*)?ms\b/gi,
    (raw, start, end) => {
      if (!safe(start) || (end !== undefined && (!safe(end) || Number(start) > Number(end)))) return raw
      const first = videoTime(Number(start))
      return end === undefined ? first : `${first}–${videoTime(Number(end))}`
    })
}
