#!/usr/bin/env python3
"""Render monochrome PCC review plans from the verified keyed projection."""

import argparse
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


WIDTH, HEIGHT = A4
MARGIN = 42


def line_text(pdf, x, y, text, size=10, bold=False):
    pdf.setFont('Times-Bold' if bold else 'Times-Roman', size)
    pdf.drawString(x, y, str(text))


def header(pdf, project, subtitle, page):
    pdf.setStrokeColor(colors.black)
    pdf.setFillColor(colors.black)
    line_text(pdf, MARGIN, HEIGHT - 51, project, 17, bold=True)
    line_text(pdf, MARGIN, HEIGHT - 70, subtitle, 11)
    pdf.line(MARGIN, HEIGHT - 82, WIDTH - MARGIN, HEIGHT - 82)
    pdf.line(MARGIN, 48, WIDTH - MARGIN, 48)
    line_text(pdf, MARGIN, 32, 'PCC quantity review | Engineering HOLD', 9)
    pdf.drawRightString(WIDTH - MARGIN, 32, str(page))


def plan(pdf, project, rows):
    header(pdf, project, 'Foundation bedding | Relative grid plan', 1)
    unique = {row['grid']: row for row in rows}
    if len({(r['xMm'], r['yMm']) for r in unique.values()}) != len(unique):
        raise ValueError('PCC grid labels share a coordinate')
    xs = sorted({r['xMm'] for r in unique.values()})
    ys = sorted({r['yMm'] for r in unique.values()})
    scale = min((WIDTH - 2 * MARGIN - 66) / (xs[-1] - xs[0] or 1), 345 / (ys[-1] - ys[0] or 1))
    left, bottom = MARGIN + 33, 245
    x = lambda n: left + (n - xs[0]) * scale
    y = lambda n: bottom + (n - ys[0]) * scale
    pdf.setLineWidth(.35)
    pdf.setDash(3, 3)
    for item in xs:
        pdf.line(x(item), bottom - 13, x(item), y(ys[-1]) + 25)
    for item in ys:
        pdf.line(left - 13, y(item), x(xs[-1]) + 25, y(item))
    pdf.setDash()
    for row in unique.values():
        cx, cy = x(row['xMm']), y(row['yMm'])
        if row['scenario'] == 'RULE':
            pdf.circle(cx, cy, 4, stroke=1, fill=0)
        else:
            pdf.rect(cx - 4, cy - 4, 8, 8, stroke=1, fill=0)
        line_text(pdf, cx + 5, cy + 7, row['displayGrid'].replace('′', "'"), 8, bold=True)
    pdf.setFont('Times-Roman', 8)
    pdf.drawCentredString(left + (x(xs[-1]) - left) / 2, bottom - 33, f'X station span: {xs[-1] - xs[0]:g} mm')
    line_text(pdf, MARGIN, bottom - 54, f'Y station span: {ys[-1] - ys[0]:g} mm', 8)
    line_text(pdf, MARGIN, 155, 'Circle: symmetric projection scenario. Square: eccentric boundary sides pending.', 10)
    line_text(pdf, MARGIN, 138, 'Grid stations are relative. Footing placement and property offsets require verification.', 10)
    line_text(pdf, MARGIN, 121, 'Grid coordinates, footing sizes and quantities are listed on the schedule pages.', 10)
    pdf.showPage()


def schedule(pdf, project, rows, page):
    header(pdf, project, 'PCC quantities by member and scenario', page)
    line_text(pdf, MARGIN, HEIGHT - 104, 'Bags: 50 kg. Water: trial litres. Lengths and coordinates: mm.', 9)
    line_text(pdf, MARGIN, HEIGHT - 118, 'Each lower/upper pair represents alternatives. Material allowance is included in the trial schedule.', 9)
    line_text(pdf, MARGIN, HEIGHT - 132, 'Ground-supported beam beds, overlaps and final water demand require verification.', 9)
    labels = ('Grid', 'Basis', 'X / Y', 'L × B × t', 'PCC m³', 'Bags', 'Sand m³', 'Agg. m³', 'Water L')
    offsets = (0, 34, 75, 157, 265, 314, 351, 401, 454)
    top = HEIGHT - 165
    for label, offset in zip(labels, offsets, strict=True):
        line_text(pdf, MARGIN + offset, top, label, 8.5, bold=True)
    pdf.setLineWidth(.5)
    pdf.line(MARGIN, top - 6, WIDTH - MARGIN, top - 6)
    for i, row in enumerate(rows):
        volume, cement, sand, aggregate, water = row['values']
        label = row['displayGrid']
        values = (label, row['scenario'], f"{row['xMm']:g} / {row['yMm']:g}",
                  f"{row['lengthMm']:g} × {row['widthMm']:g} × {row['thicknessMm']:g}",
                  f'{volume:.4f}', f'{cement:.2f}', f'{sand:.3f}', f'{aggregate:.3f}', f'{water:.1f}')
        y = top - 23 - i * 19
        for value, offset in zip(values, offsets, strict=True):
            line_text(pdf, MARGIN + offset, y, str(value).replace('′', "'"), 8.5)
        pdf.setLineWidth(.18)
        pdf.line(MARGIN, y - 5, WIDTH - MARGIN, y - 5)
    pdf.showPage()


def render(project, rows, destination):
    pdf = canvas.Canvas(str(destination), pagesize=A4, invariant=1, pageCompression=1)
    pdf.setTitle(f'{project} | PCC quantity review')
    plan(pdf, project, rows)
    for page, start in enumerate(range(0, len(rows), 26), 2):
        schedule(pdf, project, rows[start:start + 26], page)
    pdf.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('projection', type=Path)
    parser.add_argument('project_names', type=Path, help='JSON object of admitted project key to display name')
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    projection = json.loads(args.projection.read_text(encoding='utf-8'))
    names = json.loads(args.project_names.read_text(encoding='utf-8'))
    if set(names) != set(projection['projects']):
        raise ValueError('PCC project display names do not match the projection')
    args.destination.mkdir(parents=True, exist_ok=True)
    for key, rows in projection['projects'].items():
        name = names[key]
        filename = '_'.join(name.split()) + '_PCC_Quantity_Review.pdf'
        render(name, rows, args.destination / filename)


if __name__ == '__main__':
    main()
