/** Presentation contract. Only the host can approve a timestamp from observed tool results. */
type Range = { startMs: number; endMs: number | null; source: 'SEARCH' | 'CONTEXT' | 'HISTORY' };
type Entry = { text: string; citations: Range[] };
type Section = { title: string; items: Entry[] };
export type QuickAnswer = { version: 1; kind: string; sections: Section[]; format: 'structured' | 'fallback'; droppedCitations: number; historyWarning: boolean; historyTruncated: boolean };
const isMs = (n: unknown): n is number => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;
const rangeKey = (start: number, end: number | null) => `${start}:${end ?? ''}`;
const clock = /(?<![\d:])(?:(\d{1,3}):)?([0-5]?\d):([0-5]\d)(?![\d:])/g;
const asObj = (v: unknown): Record<string, unknown> | undefined => v && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, unknown> : undefined;
// Accept one complete JSON object with incidental prose or Markdown fences.
// Never repair JSON syntax or pick arbitrarily among multiple objects.
function parseAnswerObject(raw: string): unknown {
  const clean = raw.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  try { return JSON.parse(clean); } catch { /* tolerate incidental prose */ }
  if (clean.length > 120000) throw new Error('answer too large');
  const start = clean.indexOf('{');
  if (start < 0 || /[{}\[\]]/.test(clean.slice(0, start))) throw new Error('missing or ambiguous object');
  let depth = 0, quoted = false, escaped = false;
  for (let i = start; i < clean.length; i++) {
    const c = clean[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (c === '\\') escaped = true;
      else if (c === '"') quoted = false;
      continue;
    }
    if (c === '"') quoted = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) {
      if (/[{}\[\]]/.test(clean.slice(i + 1))) throw new Error('ambiguous trailing content');
      return JSON.parse(clean.slice(start, i + 1));
    }
  }
  throw new Error('incomplete object');
}
function titles(kind: string): string[] {
  return kind === 'RESEARCH_MEMORY' ? ['历史记录概览', '报告主要结论', '使用说明'] : kind === 'TASK_MONITOR' ? ['任务状态', '详细信息', '补充说明'] : ['问题结论', '关键证据（ASR/OCR）', '补充说明'];
}
export const quickAnswerInstruction = [
  'Final answer format (host presentation contract): return only a JSON object, no Markdown fences, with exactly overview, conclusions, notes arrays.',
  'Each array item is {"text":"plain Simplified Chinese text", "citations":[{"startMs":0,"endMs":null}]}. Use empty citations when no evidence supports a timestamp. Do not write video timestamp strings inside text; historical saved date/time and task status times may be written as text.',
  'For video questions, overview answers the question directly; conclusions lists distinct evidence-backed details; notes explains gaps. For historical questions, overview gives title/mode/saved time/review status, conclusions summarizes report, notes explains history is not fresh evidence and any warning/truncation. For task status use overview for actual status.',
  'Cite only exact startMs/endMs pairs or startMs with endMs=null returned by successful video tools. Prefer get_segment_context for genuinely finer source intervals when needed, within existing tool budget. Never estimate or subdivide a coarse interval. For saved reports cite only time points explicitly printed in report text, converted to milliseconds, endMs=null. No invented timestamps.',
  'Keep text concise, with one idea per item. Use no Markdown headings, bullets or bold in text. At least one overview or conclusions item.'
].join('\n');
export class QuickAnswerEvidence {
  private ranges = new Map<string, Range>();
  private historyWarning = false;
  private historyTruncated = false;
  private add(start: unknown, end: unknown, source: Range['source']) {
    if (!isMs(start) || !(end === null || (isMs(end) && end > start)) || this.ranges.size >= 2048) return;
    const key = rangeKey(start, end);
    const old = this.ranges.get(key);
    if (!old || source === 'CONTEXT') this.ranges.set(key, { startMs: start, endMs: end, source });
  }
  observe(tool: string, result: unknown) {
    const obj = asObj(result);
    if (!Array.isArray(obj?.content)) return;
    for (const block of obj.content) {
      if (block?.type !== 'text' || typeof block.text !== 'string') continue;
      let data: Record<string, unknown> | undefined;
      try { data = asObj(JSON.parse(block.text)); } catch { continue; }
      if (!data) continue;
      if (tool === 'search_video_segments' || tool === 'get_segment_context') {
        const rows = tool === 'search_video_segments' ? data.hits : data.segments;
        if (!Array.isArray(rows)) continue;
        const source = tool === 'search_video_segments' ? 'SEARCH' : 'CONTEXT';
        for (const raw of rows) {
          const row = asObj(raw);
          if (!row || !isMs(row.startMs) || !isMs(row.endMs) || row.endMs <= row.startMs) continue;
          // Empty text is not evidence. The precise interval is the source interval, not a model guess.
          if (!(typeof row.transcript === 'string' && row.transcript.trim()) && !(Array.isArray(row.ocrTexts) && row.ocrTexts.some(x => typeof x === 'string' && x.trim()))) continue;
          this.add(row.startMs, row.endMs, source);
          this.add(row.startMs, null, source);
        }
      } else if (tool === 'get_analysis_report' && data.source === 'SAVED_ANALYSIS_REPORT' && typeof data.content === 'string') {
        this.historyWarning ||= data.warning === true;
        this.historyTruncated ||= data.truncated === true;
        for (const m of data.content.matchAll(clock)) this.add((Number(m[1] ?? 0)*3600+Number(m[2])*60+Number(m[3]))*1000, null, 'HISTORY');
      }
    }
  }
  format(raw: string, kind: string): QuickAnswer {
    const names = titles(kind);
    let droppedCitations = 0;
    try {
      const data = asObj(parseAnswerObject(raw));
      if (!data) throw new Error('invalid answer');
      const sections = ['overview','conclusions','notes'].map((key, i) => {
        const arr = data[key];
        if (!Array.isArray(arr)) throw new Error('invalid section');
        const items = arr.slice(0, 24).map(v => {
          const entry = asObj(v);
          if (!entry || typeof entry.text !== 'string' || !entry.text.trim() || !Array.isArray(entry.citations)) throw new Error('invalid entry');
          const citations: Range[] = [];
          for (const c of entry.citations.slice(0, 8)) {
            const r = asObj(c);
            const approved = r && isMs(r.startMs) && (r.endMs === null || isMs(r.endMs)) ? this.ranges.get(rangeKey(r.startMs, r.endMs)) : undefined;
            if (!approved) { droppedCitations++; continue; }
            if (!citations.some(x => x.startMs === approved.startMs && x.endMs === approved.endMs)) citations.push({...approved});
          }
          // Remove unverified inline clock strings; clickable references are supplied only by the host.
          const text = (kind === 'RESEARCH_MEMORY' && key === 'overview' || kind === 'TASK_MONITOR' ? entry.text : entry.text.replace(clock, '')).slice(0, 3000).trim();
          return { text, citations };
        }).filter(x => x.text);
        return { title: names[i], items };
      });
      if (!sections[0].items.length && !sections[1].items.length) throw new Error('empty answer');
      return { version: 1, kind, sections, format: 'structured', droppedCitations, historyWarning: this.historyWarning, historyTruncated: this.historyTruncated };
    } catch {
      return { version: 1, kind, sections: [{ title: '原始回答（格式未通过校验）', items: [{ text: raw.slice(0, 24000), citations: [] }] }], format: 'fallback', droppedCitations, historyWarning: this.historyWarning, historyTruncated: this.historyTruncated };
    }
  }
}

// Keep the previous string response contract for existing API consumers. The new UI uses sections directly.
export function quickAnswerMarkdown(view: QuickAnswer): string {
  if (view.format === 'fallback') return view.sections[0]?.items[0]?.text || '回答格式未通过校验';
  return view.sections.filter(s => s.items.length).map(s => `### ${s.title}\n\n${s.items.map(item => `- ${item.text}`).join('\n')}`).join('\n\n');
}
