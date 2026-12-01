import assert from 'node:assert/strict'
import test from 'node:test'
import { readableEvidenceMarkdown, formatEvidenceSource } from './evidencePresentation.js'
import { marked } from 'marked'
import { linkTimestampTokens } from './videoTimestamps.js'

test('old result references show understandable sources and video time ranges', () => {
  const input = 'OCR @0-60000ms、ASR @0-60000ms、[ASR @120000-180000ms]、ASR+OCR @3600000-3660000ms'
  const result = readableEvidenceMarkdown(input)
  assert.equal(result, '画面文字 [00:00]–[01:00]、语音内容 [00:00]–[01:00]、语音内容 [02:00]–[03:00]、语音与画面文字 [60:00]–[61:00]')
  const html = marked.parser(linkTimestampTokens(marked.lexer(result)))
  assert.match(html, /href="#video-t=120"/)
  assert.equal(readableEvidenceMarkdown(result), result)
})

test('structured evidence labels become readable without rewriting technical discussion or code blocks', () => {
  const input = '- [02:00] ASR+OCR：原始文字\n\nOCR 是文字识别。\n\n`ASR @0-60000ms`\n\n```text\nOCR @0-60000ms\n```'
  assert.equal(readableEvidenceMarkdown(input), input.replace('ASR+OCR：', '语音与画面文字：')
    .replace('`ASR @0-60000ms`', '语音内容 [00:00]–[01:00]'))
  assert.equal(formatEvidenceSource(' OCR '), '画面文字')
  assert.equal(formatEvidenceSource(null), '视频证据')
})

test('invalid ranges and link destinations are preserved', () => {
  const input = 'ASR @60000-0ms ASR @99999999999999999999-999999999999999999999ms [link](https://example.com/ASR@0-60000ms)'
  assert.equal(readableEvidenceMarkdown(input), input)
})

test('standalone millisecond video ranges use minutes and seconds without requiring source prefixes', () => {
  const input = '片段 0–60000ms；语音内容（120000-180000 ms）；画面文字 [0ms—60000ms]；0 ms 至 60000 ms'
  const result = readableEvidenceMarkdown(input)
  assert.equal(result, '片段 [00:00]–[01:00]；语音内容（[02:00]–[03:00]）；画面文字 [00:00]–[01:00]；[00:00]–[01:00]')
  assert.equal(readableEvidenceMarkdown(result), result)
  const html = marked.parser(linkTimestampTokens(marked.lexer(result)))
  assert.match(html, /href="#video-t=180"/)
  assert.doesNotMatch(html, /60000\s*ms/)
})

test('inline code used only to decorate a video range is displayed as a readable time', () => {
  assert.equal(readableEvidenceMarkdown('片段 `0–60000ms`、`OCR @0ms–60000ms`'),
    '片段 [00:00]–[01:00]、画面文字 [00:00]–[01:00]')
})

test('already readable times, ordinary durations, actual code and invalid bare ranges stay unchanged', () => {
  const input = '00:00–01:00，0–1 分钟，延迟 300ms，60000–0ms，1.5–60000ms，-1–60000ms\n`timeout = "0–60000ms"`\n```js\nconst range = "0–60000ms"\n```'
  assert.equal(readableEvidenceMarkdown(input), input)
})
