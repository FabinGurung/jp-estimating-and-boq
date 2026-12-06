#!/usr/bin/env python3
"""Render indexed vector quantity reviews from private, source-keyed rows."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re

from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
import reportlab


WIDTH, HEIGHT = landscape(A3)
MARGIN = 46
MODULE_UNITS = ('m³', '50 kg bags', 'm³', 'm³', 'L')
MATERIAL_LABELS = ('Concrete', 'Cement', 'Sand', 'Aggregate', 'Water')
MAX_ROWS = 15
FONT = 'ReviewSans'
BOLD_FONT = 'ReviewSans-Bold'
FONT_DIR = Path(reportlab.__file__).resolve().parent / 'fonts'


def material_quantities(volume, coefficients):
    """Use the selected source coefficients, in kg, m³, m³ and L per m³."""
    volume = Decimal(str(volume))
    factors = tuple(Decimal(str(value)) for value in coefficients)
    if any(not value.is_finite() or value <= 0 for value in (volume, *factors)):
        raise ValueError('A volume or source mix coefficient is invalid')
    cement, sand, aggregate, water = factors
    return (volume, volume * cement / 50, volume * sand, volume * aggregate, volume * water)


def number(value):
    return f'{Decimal(str(value)):.12f}'.rstrip('0').rstrip('.')


def label(text):
    return str(text).replace('′', "'").replace('–', '-').replace('—', '-')


def text(pdf, x, y, value, size=11, bold=False, align='left'):
    font = BOLD_FONT if bold else FONT
    pdf.setFont(font, size)
    draw = {'left': pdf.drawString, 'right': pdf.drawRightString, 'center': pdf.drawCentredString}
    draw[align](x, y, label(value))


def paragraph(pdf, x, y, value, width, size=11, space=16):
    line = ''
    for word in label(value).split():
        candidate = f'{line} {word}'.strip()
        if line and pdf.stringWidth(candidate, FONT, size) > width:
            text(pdf, x, y, line, size)
            y -= space
            line = word
        else:
            line = candidate
    if line:
        text(pdf, x, y, line, size)
        y -= space
    return y


def header(pdf, project, title, page):
    pdf.setLineWidth(.75)
    text(pdf, MARGIN, HEIGHT - 49, f'{project}   /   {title}', 12, True)
    text(pdf, WIDTH - MARGIN, HEIGHT - 49, 'MEASUREMENT REVIEW   /   HOLD', 11, True, 'right')
    pdf.line(MARGIN, HEIGHT - 62, WIDTH - MARGIN, HEIGHT - 62)
    pdf.line(MARGIN, 58, WIDTH - MARGIN, 58)
    text(pdf, MARGIN, 39, 'Estimation & BOQ  |  Project measurement evidence', 10)
    text(pdf, WIDTH - MARGIN, 39, f'{page:02d}', 11, True, 'right')
    if page > 1:
        text(pdf, WIDTH - 135, 39, 'Plan and index', 10, False, 'right')
        pdf.linkRect('', 'overview', (WIDTH - 245, 34, WIDTH - 132, 52), thickness=0)


def mapper(grid, x, y, w, h):
    xs, ys = zip(*grid.values(), strict=True)
    scale = min((w - 64) / max(max(xs) - min(xs), 1), (h - 44) / max(max(ys) - min(ys), 1))
    x0 = x + (w - (max(xs) - min(xs)) * scale) / 2
    y0 = y + (h - (max(ys) - min(ys)) * scale) / 2
    low_x, low_y = min(xs), min(ys)
    return (lambda point: (x0 + (point[0] - low_x) * scale, y0 + (point[1] - low_y) * scale)), scale


def cross(pdf, x, y):
    pdf.line(x - 4, y, x + 4, y)
    pdf.line(x, y - 4, x, y + 4)


def guide_lines(positions):
    last = -100
    for value in sorted(set(positions)):
        if value - last >= 11:
            yield value
            last = value


def plan(pdf, grid, rows, box, figure_indexes=None):
    x, y, w, h = box
    convert, scale = mapper(grid, x, y, w, h)
    named = {tag: convert(point) for tag, point in grid.items()}
    xs, ys = zip(*named.values(), strict=True)
    pdf.setDash(2, 3)
    pdf.setLineWidth(.28)
    for nx in guide_lines(xs):
        pdf.line(nx, min(ys) - 14, nx, max(ys) + 14)
    for ny in guide_lines(ys):
        pdf.line(min(xs) - 14, ny, max(xs) + 14, ny)
    pdf.setDash()
    for name, (nx, ny) in named.items():
        cross(pdf, nx, ny)
        text(pdf, nx + 6, ny + 9, name, 8)
        if figure_indexes and name in figure_indexes:
            n = figure_indexes[name]
            text(pdf, nx + 6, ny - 11, f'Fig {n:02d}', 7, True)
            pdf.linkRect('', f'figure-{n}', (nx + 4, ny - 14, nx + 36, ny), thickness=0)
    seen = set()
    for row in rows:
        key = row['mark']
        if key in seen:
            continue
        seen.add(key)
        points = [named[point] for point in row['grid']]
        if not points:
            continue
        shape = row['shape']
        pdf.setLineWidth(.85 if shape == 'panel' else 1.35)
        if shape == 'span':
            pdf.line(*points[0], *points[1])
            tx = (points[0][0] + points[1][0]) / 2 + 5
            ty = (points[0][1] + points[1][1]) / 2 + 7
        elif shape == 'panel':
            ax, ay = points[0]
            bx, by = points[1]
            left, low = min(ax, bx) + 5, min(ay, by) + 5
            pdf.rect(left, low, abs(bx - ax) - 10, abs(by - ay) - 10)
            tx, ty = (ax + bx) / 2, (ay + by) / 2
        else:
            cx, cy = points[0]
            tx, ty = cx + 8, cy - 13
            if shape == 'normal-bed':
                l, b, projection = row['outline']
                dx, dy = l * scale / 2, b * scale / 2
                pdf.rect(cx - dx, cy - dy, dx * 2, dy * 2)
                p = projection * scale
                pdf.setDash(3, 1.5)
                pdf.rect(cx - dx - p, cy - dy - p, (dx + p) * 2, (dy + p) * 2)
                pdf.setDash()
                ty = cy - dy - p - 11
            elif shape == 'uncertain-bed':
                pdf.rect(cx - 5, cy - 5, 10, 10)
            else:
                pdf.circle(cx, cy, 5, stroke=1, fill=0)
        if key not in named:
            pdf.setFillColorRGB(1, 1, 1)
            tw = pdf.stringWidth(label(key), BOLD_FONT, 8)
            pdf.rect(tx - 1, ty - 2, tw + 3, 10, stroke=0, fill=1)
            pdf.setFillColorRGB(0, 0, 0)
            text(pdf, tx, ty, key, 8, True)


def overview(pdf, package):
    pdf.bookmarkPage('overview')
    pdf.addOutlineEntry('Plan and figure index', 'overview')
    header(pdf, package['name'], 'Plan and figure index', 1)
    text(pdf, MARGIN, HEIGHT - 112, 'Indexed project grid', 31, True)
    paragraph(pdf, MARGIN, HEIGHT - 140, package['revision'], 600, 12)
    figure_indexes = {
        row['mark']: i for i, figure in enumerate(package['figures'], 1)
        for row in figure['rows'] if row['shape'] in ('normal-bed', 'uncertain-bed')
    }
    plan(pdf, package['grid'], [], (MARGIN, 188, 543, HEIGHT - 385), figure_indexes)
    x = MARGIN + 580
    text(pdf, x, HEIGHT - 118, 'Figure index', 19, True)
    pdf.setLineWidth(.65)
    pdf.line(x, HEIGHT - 131, WIDTH - MARGIN, HEIGHT - 131)
    for n, figure in enumerate(package['figures'], 1):
        y = HEIGHT - 154 - 21 * (n - 1)
        if y < 170:
            raise ValueError('The figure index does not fit on the overview')
        text(pdf, x, y, f'{n:02d}', 10, True)
        text(pdf, x + 37, y, figure['title'], 10)
        text(pdf, WIDTH - MARGIN - 5, y, f'p. {n + 1}', 9, False, 'right')
        pdf.linkRect('', f'figure-{n}', (x, y - 6, WIDTH - MARGIN, y + 10), thickness=0)
    text(pdf, MARGIN, 163, 'Drawing legend', 14, True)
    lines = (
        '+ Grid station   /   Fig number = PCC detail   /   circle = member location',
        'Solid span = beam axis   /   framed bay = slab panel envelope',
        'PCC solid rectangle = nominal RCC outline   /   dashed rectangle = rule projection',
        'PCC small square = eccentric station with unresolved offsets',
    )
    for i, line in enumerate(lines):
        text(pdf, MARGIN, 141 - i * 17, line, 10)
    paragraph(pdf, x, 141, package['limit'], WIDTH - MARGIN - x, 10, 14)
    pdf.showPage()


def part_index(pdf, figure, box):
    x, y, w, h = box
    text(pdf, x + 20, y + h - 44, 'Stair scenario component index', 15, True)
    marks = list(dict.fromkeys(row['mark'] for row in figure['rows']))
    for i, mark in enumerate(marks):
        rect_y = y + h - 112 - i * 46
        pdf.setLineWidth(.72)
        pdf.rect(x + 20, rect_y, w - 40, 28)
        text(pdf, x + 35, rect_y + 9, mark, 10, True)
    paragraph(pdf, x + 20, y + h - 119 - len(marks) * 46, 'Stair position and actual layout remain open.',
              w - 40, 10, 14)


def schedule(pdf, package, figure, n):
    header(pdf, package['name'], f'Figure {n:02d}', n + 1)
    pdf.bookmarkPage(f'figure-{n}')
    pdf.addOutlineEntry(figure['title'], f'figure-{n}')
    text(pdf, MARGIN, HEIGHT - 109, figure['title'], 27, True)
    paragraph(pdf, MARGIN, HEIGHT - 136, figure['basis'], WIDTH - 2 * MARGIN, 12)
    x = MARGIN + 393
    y0 = HEIGHT - 191
    box = (MARGIN, 188, x - MARGIN - 22, HEIGHT - 380)
    if any(row['grid'] for row in figure['rows']):
        text(pdf, MARGIN, HEIGHT - 178, 'Relative grid reference', 14, True)
        plan(pdf, package['grid'], figure['rows'], box)
    else:
        part_index(pdf, figure, box)
    total = WIDTH - MARGIN - x
    col = (total - 169) / 5
    text(pdf, x, y0 + 15, 'Member / scenario', 10, True)
    for i, (heading, unit) in enumerate(zip(MATERIAL_LABELS, MODULE_UNITS, strict=True)):
        pos = x + 164 + i * col + col / 2
        text(pdf, pos, y0 + 15, heading, 10, True, 'center')
        text(pdf, pos, y0 + 1, unit, 8, False, 'center')
    pdf.setLineWidth(.65)
    pdf.line(x, y0 - 7, WIDTH - MARGIN, y0 - 7)
    for i, row in enumerate(figure['rows']):
        y = y0 - 26 - i * 32
        text(pdf, x, y, f'{row["mark"]} / {row["scenario"]}', 9, True)
        for j, value in enumerate(row['values']):
            text(pdf, x + 164 + (j + 1) * col - 4, y, number(value), 8, False, 'right')
        text(pdf, x, y - 12, row['witness'], 8)
        pdf.setLineWidth(.25)
        pdf.line(x, y - 16, WIDTH - MARGIN, y - 16)
    paragraph(pdf, MARGIN, 139, figure['note'], x - MARGIN - 24, 10, 14)
    text(pdf, x, 83, 'Quantities are shown to 12 decimal places. The keyed Sheet retains source precision.', 9)
    pdf.showPage()


def render(package, destination):
    if not package['grid'] or not package['figures']:
        raise ValueError('A source-backed grid and figure index are required')
    tags = set()
    for figure in package['figures']:
        if not 1 <= len(figure['rows']) <= MAX_ROWS:
            raise ValueError('Figure material schedule exceeds the usable area')
        for row in figure['rows']:
            if len(row['values']) != 5 or any(Decimal(str(n)) <= 0 for n in row['values']):
                raise ValueError('Every quantity row must include concrete and the four material values')
            if any(point not in package['grid'] for point in row['grid']):
                raise ValueError('Quantity refers to a grid point absent from the source plan')
            identity = (figure['title'], row['mark'], row['scenario'])
            if identity in tags:
                raise ValueError('Duplicate figure quantity row')
            tags.add(identity)
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_DIR / 'Vera.ttf')))
        pdfmetrics.registerFont(TTFont(BOLD_FONT, str(FONT_DIR / 'VeraBd.ttf')))
    pdf = canvas.Canvas(str(destination), pagesize=(WIDTH, HEIGHT), invariant=1, pageCompression=1)
    pdf.setTitle(f'{package["name"]} | Indexed concrete quantities')
    overview(pdf, package)
    for n, figure in enumerate(package['figures'], 1):
        schedule(pdf, package, figure, n)
    pdf.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    packages = json.loads(args.data.read_text(encoding='utf-8'))
    args.destination.mkdir(parents=True, exist_ok=True)
    for package in packages:
        stem = re.sub(r'[^a-zA-Z0-9]+', '_', package['name']).strip('_')
        render(package, args.destination / f'{stem}_Indexed_Concrete_Review_R02.pdf')


if __name__ == '__main__':
    main()
