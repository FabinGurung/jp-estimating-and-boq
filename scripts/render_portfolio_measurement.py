#!/usr/bin/env python3
"""Render project quantity issues from the normalized measurement projection."""

import argparse
import json
import math
from pathlib import Path

from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


WIDTH, HEIGHT = landscape(A3)
MARGIN = 48
NUMBER_HEADERS = ('Concrete m³', 'Cement bags', 'Sand m³', 'Aggregate m³', 'Water L')
BAR_HEADERS = ('Ø mm', 'Pieces', 'Each mm', 'Run m', 'Mass kg')
FONT_PATH = Path('/usr/share/fonts/truetype/liberation')


def register_fonts():
    for label, filename in (
        ('Body', 'LiberationSans-Regular.ttf'),
        ('Strong', 'LiberationSans-Bold.ttf'),
        ('Title', 'LiberationSerif-Bold.ttf'),
    ):
        font = FONT_PATH / filename
        if not font.exists():
            font = FONT_PATH.with_name('liberation2') / filename
        pdfmetrics.registerFont(TTFont(label, str(font)))


def number(value):
    if value is None:
        return '—'
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError(f'Invalid published quantity {value!r}')
    return f'{value:,.6f}'.rstrip('0').rstrip('.') or '0'


def label(canvas, value, x, y, *, font='Body', size=11, width=None, align='left'):
    value = str(value)
    if width is not None:
        span = pdfmetrics.stringWidth(value, font, size)
        if span > width:
            size = max(8, size * width / span)
    canvas.setFont(font, size)
    if align == 'right':
        canvas.drawRightString(x, y, value)
    else:
        canvas.drawString(x, y, value)


def write_paragraph(canvas, text, x, y, width, *, size=12, spacing=20):
    lines = []
    words = []
    for word in text.split():
        if words and pdfmetrics.stringWidth(' '.join(words + [word]), 'Body', size) > width:
            lines.append(' '.join(words))
            words = []
        words.append(word)
    if words:
        lines.append(' '.join(words))
    for line in lines:
        label(canvas, line, x, y, size=size)
        y -= spacing
    return y


def header(canvas, project, issue, title, folio, page_count):
    canvas.setLineWidth(.8)
    canvas.line(MARGIN, HEIGHT - 61, WIDTH - MARGIN, HEIGHT - 61)
    label(canvas, 'JP ESTIMATING & BOQ', MARGIN, HEIGHT - 44, font='Strong', size=11)
    label(canvas, f'{project["id"]}  /  {issue["revision"]}', WIDTH - MARGIN,
          HEIGHT - 44, font='Strong', size=11, align='right')
    label(canvas, project['name'], MARGIN, HEIGHT - 111, font='Title', size=33,
          width=WIDTH - 2 * MARGIN)
    label(canvas, title, MARGIN, HEIGHT - 146, font='Title', size=23, width=WIDTH - 2 * MARGIN)
    canvas.line(MARGIN, 63, WIDTH - MARGIN, 63)
    label(canvas, f'{issue["date"]}   •   Estimating issue   •   Procurement and construction HOLD',
          MARGIN, 42, size=10)
    label(canvas, f'{folio:02d} / {page_count:02d}', WIDTH - MARGIN, 42, size=10, align='right')


def grid_panel(canvas, grid, rows, bounds, *, active_panel=False):
    x, y, width, height = bounds
    margin = 25 if active_panel else 38
    xmin, xmax = min(p[0] for p in grid.values()), max(p[0] for p in grid.values())
    ymin, ymax = min(p[1] for p in grid.values()), max(p[1] for p in grid.values())
    scale = min((width - margin * 2) / max(xmax - xmin, 1),
                (height - margin * 2) / max(ymax - ymin, 1))
    x0 = x + (width - (xmax - xmin) * scale) / 2
    y0 = y + (height - (ymax - ymin) * scale) / 2

    def pt(xy):
        return (x0 + (xy[0] - xmin) * scale, y0 + (xy[1] - ymin) * scale)

    canvas.setLineWidth(.35)
    canvas.setDash(2, 4)
    for gx in sorted({p[0] for p in grid.values()}):
        px, _ = pt((gx, ymin))
        canvas.line(px, y + 9, px, y + height - 9)
    for gy in sorted({p[1] for p in grid.values()}):
        _, py = pt((xmin, gy))
        canvas.line(x + 9, py, x + width - 9, py)
    canvas.setDash()
    marked = set()
    drawn_spans = set()
    for row in rows:
        nodes = [mark for mark in row.get('grid', []) if mark in grid]
        marked.update(nodes)
        if len(nodes) == 2 and tuple(sorted(nodes)) not in drawn_spans:
            canvas.setLineWidth(1.15)
            canvas.line(*pt(grid[nodes[0]]), *pt(grid[nodes[1]]))
            drawn_spans.add(tuple(sorted(nodes)))
        outline = row.get('outline')
        if len(nodes) == 1 and outline and len(outline) >= 2 and active_panel:
            px, py = pt(grid[nodes[0]])
            w, h = outline[0] * scale, outline[1] * scale
            if w > 0 and h > 0:
                canvas.setLineWidth(.6)
                canvas.rect(px - w / 2, py - h / 2, w, h)
    for mark, coords in sorted(grid.items(), key=lambda item: (item[1][1], item[1][0], item[0])):
        px, py = pt(coords)
        active = mark in marked or not active_panel
        radius = 2.6 if active else 1.8
        canvas.setFillColorRGB(0, 0, 0)
        canvas.circle(px, py, radius, stroke=1, fill=int(active))
        canvas.setFillColorRGB(1, 1, 1)
        canvas.rect(px + 3, py + 2, pdfmetrics.stringWidth(mark, 'Strong', 9) + 4, 12, stroke=0, fill=1)
        canvas.setFillColorRGB(0, 0, 0)
        label(canvas, mark, px + 5, py + 4, font='Strong' if active else 'Body', size=9)


def cover(canvas, project, issue, figures, kind):
    grid = project.get('grid', {})
    subject = 'Concrete quantity takeoff' if kind == 'CONCRETE_QTO' else 'Reinforcement schedule'
    if not figures:
        subject = 'Concrete measurement scope'
    canvas.bookmarkPage('index')
    canvas.addOutlineEntry('Index', 'index')
    header(canvas, project, issue, subject, 1, len(figures) + 1)

    plan_x, plan_y, plan_w, plan_h = MARGIN, 288, WIDTH - 2 * MARGIN, 342
    if not figures:
        label(canvas, 'Quantity schedule', MARGIN, HEIGHT - 205, font='Strong', size=15)
        label(canvas, 'Source measurements pending', MARGIN, HEIGHT - 239, size=15)
        label(canvas, 'Material', MARGIN, HEIGHT - 289, font='Strong')
        label(canvas, 'Unit', MARGIN + 390, HEIGHT - 289, font='Strong')
        label(canvas, 'Quantity', MARGIN + 545, HEIGHT - 289, font='Strong')
        for i, (name, unit) in enumerate(zip(
            ('Concrete', 'Cement', 'Sand', 'Aggregate', 'Mixing water'),
            ('m³', '50 kg bags', 'm³', 'm³', 'L'), strict=True,
        )):
            y = HEIGHT - 324 - i * 32
            canvas.line(MARGIN, y + 15, MARGIN + 670, y + 15)
            label(canvas, name, MARGIN, y)
            label(canvas, unit, MARGIN + 390, y)
            label(canvas, '—', MARGIN + 545, y)
        label(canvas, 'Legend   —  quantity pending', MARGIN, 300, size=11)
        canvas.showPage()
        return

    if grid:
        plan_w = 650
        label(canvas, 'Annotated reference plan', plan_x, plan_y + plan_h + 18, font='Strong', size=13)
        canvas.rect(plan_x, plan_y, plan_w, plan_h, stroke=1, fill=0)
        grid_panel(canvas, grid, [r for f in figures for r in f['rows']], (plan_x, plan_y, plan_w, plan_h))
        label(canvas, 'Grid coordinates in mm  •  Relative plan', plan_x, plan_y - 22, size=10)
        label(canvas, '●  Grid intersection     · · ·  Grid line     Solid line  Measured span', plan_x, plan_y - 40, size=10)
        index_x = plan_x + plan_w + 37
        index_y = plan_y + plan_h + 18
        index_w = WIDTH - MARGIN - index_x
        index_rows = 23
    else:
        index_x = MARGIN
        index_y = HEIGHT - 195
        index_w = WIDTH - 2 * MARGIN
        index_rows = 23
    label(canvas, 'Figure index', index_x, index_y, font='Strong', size=13)
    index_y -= 25
    cols = max(1, (len(figures) + index_rows - 1) // index_rows)
    if grid and cols > 1:
        index_x = MARGIN
        index_y = 235
        index_w = WIDTH - 2 * MARGIN
        index_rows = 6
        cols = max(1, (len(figures) + index_rows - 1) // index_rows)
        label(canvas, 'Figure index', index_x, index_y + 22, font='Strong', size=13)
    col_w = index_w / cols
    for i, fig in enumerate(figures):
        fx = index_x + (i // index_rows) * col_w
        fy = index_y - (i % index_rows) * 19
        label(canvas, fig['ref'], fx, fy, font='Strong', size=10)
        label(canvas, fig['title'], fx + 30, fy, size=10, width=col_w - 52)
        label(canvas, str(i + 2), fx + col_w - 4, fy, size=9, align='right')
        canvas.linkRect('', fig['ref'], (fx, fy - 2, fx + col_w - 2, fy + 13), thickness=0)
    if kind == 'CONCRETE_QTO':
        legend = 'Cement in 50 kg bags. Water is estimated total mixing water. — indicates a pending quantity.'
        if any('Alternate' in f['basis'] or 'range' in f['basis'].lower() for f in figures):
            legend += ' Alternative views are separate quantity bases.'
    else:
        legend = 'Lengths and masses are theoretical. Detail status is shown by section. — indicates a pending quantity.'
    write_paragraph(canvas, legend, MARGIN, 110, WIDTH - 2 * MARGIN, size=11, spacing=16)
    canvas.showPage()


def detail(canvas, project, issue, fig, kind, folio, total):
    canvas.bookmarkPage(fig['ref'])
    canvas.addOutlineEntry(f'{fig["ref"]}  {fig["title"]}', fig['ref'])
    header(canvas, project, issue, f'{fig["ref"]}   {fig["title"]}', folio, total)
    label(canvas, fig['basis'], MARGIN, HEIGHT - 176, size=12, width=WIDTH - 2 * MARGIN - 80)
    label(canvas, 'Figure index', WIDTH - MARGIN, HEIGHT - 176, font='Strong', size=10, align='right')
    canvas.linkRect('', 'index', (WIDTH - MARGIN - 70, HEIGHT - 179, WIDTH - MARGIN, HEIGHT - 163), thickness=0)

    grid = project.get('grid', {})
    panel = grid and any(row.get('grid') for row in fig['rows'])
    right = WIDTH - MARGIN - (310 if panel else 0)
    if panel:
        x, y, w, h = right + 25, 385, 285, 246
        label(canvas, 'Figure location', x, y + h + 9, font='Strong', size=11)
        canvas.rect(x, y, w, h, stroke=1, fill=0)
        grid_panel(canvas, grid, fig['rows'], (x, y, w, h), active_panel=True)
        label(canvas, '●  Figure grid', x, y - 17, size=9)
    left = MARGIN
    y = HEIGHT - 225
    width = right - left
    first, second = width * .19, width * .26
    numeric_w = (width - first - second) / 5
    header_names = BAR_HEADERS if kind == 'BBS' else NUMBER_HEADERS
    canvas.setFillColorRGB(0, 0, 0)
    canvas.rect(left, y - 10, width, 31, stroke=0, fill=1)
    canvas.setFillColorRGB(1, 1, 1)
    label(canvas, 'Mark', left + 10, y + 1, font='Strong', size=10)
    label(canvas, 'Geometry / part' if kind != 'BBS' else 'Bar mark', left + first + 5, y + 1,
          font='Strong', size=10)
    xs = [left + first + second + (i + 1) * numeric_w - 8 for i in range(5)]
    for x, title in zip(xs, header_names, strict=True):
        label(canvas, title, x, y + 1, width=numeric_w - 5, font='Strong', size=10, align='right')
    canvas.setFillColorRGB(0, 0, 0)
    for row in fig['rows']:
        y -= 23
        canvas.setLineWidth(.35)
        canvas.line(left, y - 9, right, y - 9)
        label(canvas, row['mark'], left + 10, y, width=first - 12, font='Strong', size=10)
        label(canvas, row.get('part', ''), left + first + 5, y, width=second - 8, size=9.5)
        for x, value in zip(xs, row['values'], strict=True):
            label(canvas, number(value), x, y, width=numeric_w - 5, size=10, align='right')
    if y < 115:
        raise ValueError(f'Figure {fig["ref"]} overflows the quantity area')
    if kind == 'CONCRETE_QTO':
        label(canvas, 'Cement bags of 50 kg     •     — quantity pending', MARGIN, 90, size=10)
    canvas.showPage()


def render_project(project, issue, output, kind):
    if kind == 'CONCRETE_QTO':
        figures = project['concrete']
    else:
        figures = project['bbs']
    path = output / f'{project["id"]}_{kind}_{issue["file_revision"]}.pdf'
    canvas = Canvas(str(path), pagesize=(WIDTH, HEIGHT), pageCompression=1, invariant=1)
    canvas.setAuthor('JP Estimating & BOQ')
    canvas.setTitle(f'{project["name"]} | {"Concrete quantity takeoff" if kind == "CONCRETE_QTO" else "Reinforcement schedule"}')
    canvas.setSubject(f'{project["id"]} | {issue["date"]} | Estimating issue')
    cover(canvas, project, issue, figures, kind)
    for i, fig in enumerate(figures, 2):
        detail(canvas, project, issue, fig, kind, i, len(figures) + 1)
    canvas.save()
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('projection', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    issue = json.loads(args.projection.read_text(encoding='utf-8'))
    args.output.mkdir(parents=True, exist_ok=True)
    register_fonts()
    for project in issue['projects']:
        render_project(project, issue, args.output, 'CONCRETE_QTO')
        if project['bbs']:
            render_project(project, issue, args.output, 'BBS')


if __name__ == '__main__':
    main()
