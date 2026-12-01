"""Presentation only: preserve validated structured report and real segment bounds."""
from collections import defaultdict
import re


def attach_evidence_ranges(result, segments):
    from .agent_evaluation import _supported
    for item in result.get('evidence', []):
        matches = {(s['startMs'], s['endMs']) for s in segments if _supported([s], item)}
        # Never infer a segment end from the next timestamp or a fixed duration.
        item.pop('segmentStartMs', None)
        item.pop('segmentEndMs', None)
        if len(matches) == 1:
            item['segmentStartMs'], item['segmentEndMs'] = next(iter(matches))


def _time(ms):
    h, rem = divmod(ms // 1000, 3600)
    m, s = divmod(rem, 60)
    return f'{h:02d}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def _range(item):
    t = item.get('timestampMs', 0)
    if type(t) is not int or t < 0:
        raise ValueError('invalid evidence timestamp')
    a, b = item.get('segmentStartMs'), item.get('segmentEndMs')
    if type(a) is int and type(b) is int and 0 <= a <= t < b:
        return a, b
    return t, None


def _link(bounds):
    a, b = bounds
    label = _time(a) if b is None else f'{_time(a)}–{_time(b)}'
    return f'[{label}](#video-t={a // 1000})' + ('（位置待核验）' if b is None else '')


def _key(text):
    return re.sub(r'\s+', '', text).rstrip('。；;.!！')


def render_report(result):
    title = (result.get('title') or '未命名分析').strip()
    parts = [f'## {title}\n\n## 核心知识与结论\n']
    by_claim = defaultdict(list)
    grouped = defaultdict(dict)
    for item in result.get('evidence') or []:
        bounds = _range(item)
        claim = item.get('claim') or ''
        if bounds not in by_claim[claim]:
            by_claim[claim].append(bounds)
        source = {'ASR': '语音内容', 'OCR': '画面文字', 'ASR+OCR': '语音与画面文字'}.get(item.get('source'), '视频证据')
        content = (item.get('content') or '').strip()
        if content:
            grouped[bounds][(source, content)] = None
    seen = set()
    def unique(items):
        for text in items or []:
            if not isinstance(text, str) or not text.strip():
                continue
            key = _key(text)
            if key not in seen:
                seen.add(key)
                yield text.strip()
    claim_groups = defaultdict(list)
    for claim in unique(result.get('conclusions')):
        bounds = tuple(sorted(by_claim[claim], key=lambda x: (x[0], x[1] or -1)))
        claim_groups[bounds].append(claim)
    for bounds, claims in claim_groups.items():
        if bounds:
            parts.append('\n**检索片段** ' + ' · '.join(_link(x) for x in bounds) + '\n\n')
        else:
            parts.append('\n**未绑定证据的结论（待核验）**\n\n')
        parts.extend(f'- {claim}\n' for claim in claims)
    for section in result.get('sections') or []:
        items = list(unique(section.get('items')))
        if items:
            parts.append('\n## ' + (section.get('title') or '补充内容').strip() + '\n')
            parts.extend(f'- {item}\n' for item in items)
    suggestions = list(unique(result.get('suggestions')))
    if suggestions:
        parts.append('\n## 建议\n')
        parts.extend(f'- {item}\n' for item in suggestions)
    if grouped:
        parts.append('\n> 时间链接指向检索片段起点，不代表句子级精确定位；无可靠区间的引用标为待核验。\n\n## 原始视频证据\n')
        for bounds, entries in sorted(grouped.items(), key=lambda pair: (pair[0][0], pair[0][1] or -1)):
            parts.append(f'\n### {_link(bounds)}\n\n')
            for source, content in entries:
                # Quote each line; preserve wording and prevent multiline evidence becoming headings.
                literal = re.sub(r'([\\`*_{}\[\]<>#+!|~])', r'\\\1', content)
                lines = (source + '：' + literal).splitlines()
                parts.append('\n'.join('> ' + line for line in lines) + '\n\n')
    return ''.join(parts)
