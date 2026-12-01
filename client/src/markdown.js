import { marked } from 'marked'
import { linkTimestampTokens } from './videoTimestamps.js'
import { readableEvidenceMarkdown } from './evidencePresentation.js'

const ALLOWED_TAGS = new Set([
  'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'P', 'BR', 'HR', 'BLOCKQUOTE',
  'UL', 'OL', 'LI', 'STRONG', 'EM', 'DEL', 'CODE', 'PRE', 'A',
  'TABLE', 'THEAD', 'TBODY', 'TR', 'TH', 'TD'
])

export function renderMarkdown(markdown) {
  if (!markdown) return ''

  let cleanText = markdown.replace(/<think>[\s\S]*?<\/think>/gi, '')
  if (cleanText.includes('</think>')) cleanText = cleanText.split('</think>').pop()
  if (!cleanText.trim()) cleanText = markdown

  const template = document.createElement('template')
  template.innerHTML = marked.parser(linkTimestampTokens(marked.lexer(readableEvidenceMarkdown(cleanText))))
  template.content.querySelectorAll('*').forEach(sanitizeNode)
  // Construct disclosure only after sanitization; never accept model-supplied HTML.
  const heading = [...template.content.children].find(node => node.tagName === 'H2' && node.textContent.trim() === '原始视频证据')
  if (heading) {
    const details = document.createElement('details')
    details.className = 'report-evidence-disclosure'
    const summary = document.createElement('summary')
    summary.textContent = '原始视频证据（展开核验）'
    details.append(summary)
    heading.before(details)
    let next = heading.nextSibling
    heading.remove()
    while (next && !(next.nodeType === 1 && /^H[12]$/.test(next.tagName))) {
      const following = next.nextSibling
      details.append(next)
      next = following
    }
  }
  return template.innerHTML
}

function sanitizeNode(node) {
  if (!ALLOWED_TAGS.has(node.tagName)) {
    node.replaceWith(document.createTextNode(node.textContent || ''))
    return
  }

  for (const attribute of [...node.attributes]) {
    const allowed = node.tagName === 'A'
      && (attribute.name === 'href' || attribute.name === 'title')
    if (!allowed) node.removeAttribute(attribute.name)
  }
  if (node.tagName !== 'A') return

  const href = node.getAttribute('href') || ''
  if (!/^(https?:|mailto:|\/|#)/i.test(href)) node.removeAttribute('href')
  node.setAttribute('rel', 'noopener noreferrer')
  if (!href.startsWith('#video-t=')) node.setAttribute('target', '_blank')
}
