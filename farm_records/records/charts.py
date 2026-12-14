"""Small server-drawn SVG line charts. No JavaScript and no external files, so they load on slow data."""
from html import escape

from django.utils.safestring import mark_safe

GREEN, GREY, GRID = '#16794A', '#8A93A0', '#E3E6EB'


def _fmt(v, span):
    return f'{v:.0f}' if span >= 10 else f'{v:.1f}'


def line_chart(labels, series, title, w=320, h=170):
    """series: [{'values': [num|None], 'color': str, 'dashed': bool, 'dots': bool}]. Returns safe SVG or ''."""
    n = len(labels)
    vals = [v for s in series for v in s['values'] if v is not None]
    if n < 2 or len(vals) < 2 or max(sum(v is not None for v in s['values']) for s in series) < 2:
        return ''
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad_v = (hi - lo) * 0.08
    lo, hi = lo - pad_v, hi + pad_v
    left, right, top, bottom = 38, 8, 8, 22
    iw, ih = w - left - right, h - top - bottom
    x = lambda i: left + iw * i / (n - 1)
    y = lambda v: top + ih * (1 - (v - lo) / (hi - lo))
    out = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}" preserveAspectRatio="xMidYMid meet">']
    for k in range(3):
        v = lo + (hi - lo) * k / 2
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text x="{left - 5}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="{GREY}">{_fmt(v, hi - lo)}</text>')
    for i in sorted({0, n // 2, n - 1}):
        anchor = 'start' if i == 0 else 'end' if i == n - 1 else 'middle'
        out.append(f'<text x="{x(i):.1f}" y="{h - 5}" text-anchor="{anchor}" font-size="11" fill="{GREY}">{escape(str(labels[i]))}</text>')
    for s in series:
        segs, cur = [], []
        for i, v in enumerate(s['values']):
            if v is None:
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append((x(i), y(v)))
        if cur:
            segs.append(cur)
        dash = ' stroke-dasharray="6 4"' if s.get('dashed') else ''
        for seg in segs:
            if len(seg) > 1:
                pts = ' '.join(f'{px:.1f},{py:.1f}' for px, py in seg)
                out.append(f'<polyline points="{pts}" fill="none" stroke="{s["color"]}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"{dash}/>')
        if s.get('dots', True) and n <= 40:
            for seg in segs:
                for px, py in seg:
                    out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{s["color"]}"/>')
    out.append('</svg>')
    return mark_safe(''.join(out))
