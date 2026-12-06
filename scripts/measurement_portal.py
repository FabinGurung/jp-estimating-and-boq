"""Render the compact measurement route from the approved display projection."""

from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from html import escape
import json
import os
import re
from urllib.parse import quote


DRIVE_SEARCH = 'https://drive.google.com/drive/u/0/search?q='
# Both source spellings resolve to the same registered project. The receipt keeps the original rows.
PROJECT_DISPLAY_ALIASES = {'Samir Man Ghubaju': 'Samir Man Gubhaju'}
WORKBOOK_NAMES = {
    'bbs-footing': 'FOOTING_BBS', 'bbs-column': 'COLUMN_BBS',
    'bbs-beam': 'BEAM_BBS__Multi_Project__LIVE__A9_Intake', 'bbs-slab': 'SLAB_BBS',
    'bbs-stair': 'STAIRCASE_BBS', 'bbs-shear': 'Shear Wall BBS', 'bbs-water-tank': 'WATER_TANK_BBS',
    'concrete-footing': 'FOOTING_CONCRETE_QTO', 'concrete-column': 'COLUMN_CONCRETE_QTO',
    'concrete-beam': 'BEAM_CONCRETE_QTO', 'concrete-slab': 'SLAB_CONCRETE_QTO',
    'concrete-stair': 'STAIRCASE_CONCRETE_QTO', 'concrete-shear': 'SHEAR_WALL_CONCRETE_QTO',
    'concrete-water-tank': 'WATER_TANK_CONCRETE_QTO',
}
STRUCTURAL_ITEMS = ('SLAB', 'BEAM', 'COLUMN', 'FOOTING', 'STAIRCASE', 'SHEAR_WALL', 'WATER_TANK')
INTAKE_ITEMS = ('EXCAVATION', 'BACKFILLING', 'SOLING', 'SHUTTERING', 'MASONRY', 'PLASTER',
                'PAINT', 'FLOORING', 'TILING', 'WATERPROOFING', 'CEILING')
COVERAGE_MODULES = (
    *(f'{item}_{discipline}' for discipline in ('BBS', 'QTO') for item in STRUCTURAL_ITEMS),
    'PCC_QTO',
    *(f'{item}_QTO' for item in INTAKE_ITEMS),
)

MEASUREMENT_CSS = """
.measurement-route{background:#fff;color:#000}
.measurement-route header{background:#000;color:#fff}
.measurement-route header nav a[aria-current=page]{background:#fff;color:#000}
.measurement-route main a,.measurement-route .caption,.measurement-route .sub{color:#000}
.measurement-route .section-card,.measurement-route .source-group,.measurement-route .jp-workbook-gallery,
.measurement-route .jp-wb-card,.measurement-route .jp-wb-controls button{background:#fff;color:#000;border-color:#000;box-shadow:none}
.measurement-route .jp-wb-meta,.measurement-route .jp-wb-card small,.measurement-route .jp-wb-card a{color:#000}
.measurement-route .jp-wb-card[data-active=true]{border-color:#000;box-shadow:none}
.measurement-route a:focus-visible,.measurement-route button:focus-visible,.measurement-route select:focus-visible,
.measurement-route summary:focus-visible,.measurement-route .jp-workbook-gallery :focus-visible{outline:2px solid currentColor;outline-offset:3px}
.measurement-route h2,.measurement-route [id^=trade-]{scroll-margin-top:130px}
.measurement-route [hidden]{display:none!important}
.measurement-sections{display:flex;gap:.45rem;flex-wrap:wrap;white-space:normal;margin:0 0 1rem}
.measurement-sections a{border:1px solid #000;padding:.45rem .65rem;line-height:1.25}
.measurement-actions{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;margin:1rem 0}
.measurement-actions select{background:#fff;color:#000;font:inherit;border:1px solid #000;padding:.4rem;max-width:100%}
.measurement-route .measurement-table{width:100%;table-layout:fixed;font-size:.9rem;border-collapse:collapse}
.measurement-route .measurement-table th,.measurement-route .measurement-table td{background:#fff;border-color:#000;min-width:0;overflow-wrap:anywhere}
.measurement-route .measurement-table small{display:block}
@media(max-width:600px){.measurement-route h2,.measurement-route [id^=trade-]{scroll-margin-top:1rem}.measurement-route .measurement-table{font-size:.79rem}.measurement-route .measurement-table th,.measurement-route .measurement-table td{padding:5px}}
"""


def search_link(title, label):
    return f'<a href="{DRIVE_SEARCH}{quote(title, safe="")}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def workbook_galleries(bbs_group, concrete_group):
    return [
        dict(group, cards=[dict(card, url=DRIVE_SEARCH + quote(WORKBOOK_NAMES[card['key']], safe=''))
                          for card in group['cards']])
        for group in (bbs_group, concrete_group)
    ]


def coverage_snapshot(data):
    keys = {'schema', 'readAtUtc', 'registeredProjects', 'masterProjects', 'deskProjects', 'modules'}
    if set(data) not in (keys, keys | {'estimatingIssue'}) or data['schema'] != 'jp.measurement.coverage.v1':
        raise ValueError('Invalid coverage snapshot shape')
    date = datetime.fromisoformat(data['readAtUtc'])
    if date.tzinfo is None:
        raise ValueError('Coverage timestamp needs an offset')
    registered, master, desk = (data[k] for k in ('registeredProjects', 'masterProjects', 'deskProjects'))
    if (any(type(n) is not int for n in (registered, master, desk))
            or registered < 1 or not 0 <= master <= registered or not 0 <= desk <= registered):
        raise ValueError('Invalid project coverage counts')
    if [row[0] for row in data['modules']] != list(COVERAGE_MODULES):
        raise ValueError('Coverage snapshot modules do not match the registered catalogue')
    for _, count, aliases in data['modules']:
        if type(count) is not int or type(aliases) is not int or not 0 <= count <= registered or aliases < 0:
            raise ValueError('Invalid specialist project count')
    if 'estimatingIssue' in data:
        issue = data['estimatingIssue']
        issue_counts = ('concreteProjects', 'scopeOnlyProjects', 'reinforcementProjects',
                        'normalizedStructuralWorkbooks')
        if (not isinstance(issue, dict) or set(issue) != {'revision', *issue_counts}
                or not isinstance(issue['revision'], str)
                or not re.fullmatch(r'PM-R[0-9]{6}', issue['revision'])
                or any(type(issue[key]) is not int or issue[key] < 0 for key in issue_counts)
                or issue['concreteProjects'] + issue['scopeOnlyProjects'] != registered
                or issue['reinforcementProjects'] > registered
                or issue['normalizedStructuralWorkbooks'] > 2 * len(STRUCTURAL_ITEMS)):
            raise ValueError('Invalid estimating issue coverage')
    return data


def projection_receipt(publication, coverage):
    build = os.environ.get('GITHUB_SHA', '')
    if build and not re.fullmatch(r'[0-9a-f]{40}', build):
        raise ValueError('Invalid Pages build commit')
    rows = publication['rows']
    fingerprint = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    coverage_fingerprint = json.dumps(coverage, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return {
        'schema': 'jp.measurement.pages-receipt.v1',
        'sourceCheckpoint': publication['sourceCheckpoint'],
        'sourceMode': publication['sourceMode'],
        'readAtUtc': publication['readAtUtc'],
        'displayRows': len(rows),
        'displaySha256': sha256(fingerprint).hexdigest(),
        'coverageReadAtUtc': coverage['readAtUtc'],
        'coverageSha256': sha256(coverage_fingerprint).hexdigest(),
        'buildCommit': build or None,
    }


def section(id_, title, body):
    return f'<section id="{id_}" class="section-card"><h2>{escape(title)}</h2>{body}</section>'


def source_list(items):
    return '<ul>' + ''.join(f'<li>{search_link(title, label)}</li>' for label, title in items) + '</ul>'


def project_views(publication):
    projects = defaultdict(list)
    for project, level, measure, amount, status in publication['rows']:
        project = PROJECT_DISPLAY_ALIASES.get(project, project)
        projects[project].append((level, measure, amount, status))
    options = ['<option value="">All projects</option>']
    blocks = []
    for index, (name, rows) in enumerate(sorted(projects.items())):
        value = f'project-{index + 1}'
        options.append(f'<option value="{value}">{escape(name)}</option>')
        body = ''.join(
            '<tr><td>{}</td><td>{}</td><td><strong>{}</strong><small>{}</small></td></tr>'.format(
                escape(level), escape(measure), escape(amount), escape(status)
            )
            for level, measure, amount, status in rows
        )
        blocks.append(f'<details class="source-group" data-measurement-project="{value}">'
                      f'<summary>{escape(name)}</summary><table class="measurement-table">'
                      '<thead><tr><th scope="col">Level / scope</th><th scope="col">Measure / scenario</th>'
                      f'<th scope="col">Reported amount / status</th></tr></thead><tbody>{body}</tbody></table></details>')
    return ('<div class="measurement-actions" hidden><label for="measurement-project">Project</label>'
            f'<select id="measurement-project">{"".join(options)}</select></div>{"".join(blocks)}')


def coverage_view(data):
    rows = []
    for module, count, aliases in data['modules']:
        name, discipline = module.rsplit('_', 1)
        label = name.replace('_', ' ').title() if name != 'PCC' else name
        status = 'Intake / HOLD' if name in INTAKE_ITEMS else 'Scope review / HOLD'
        if aliases:
            status += f' · {aliases} separate source alias'
        rows.append(f'<tr><th scope="row">{label} {discipline}</th><td>{count}</td><td>{status}</td></tr>')
    issue = data.get('estimatingIssue')
    issue_status = ''
    if issue:
        issue_status = (
            f'<p id="portfolio-estimating-issue">Estimating issue {escape(issue["revision"])} includes '
            f'{issue["concreteProjects"]} registered projects with concrete quantities, '
            f'{issue["scopeOnlyProjects"]} awaiting source measurements and '
            f'{issue["reinforcementProjects"]} with reinforcement schedules. '
            f'{issue["normalizedStructuralWorkbooks"]} specialist workbooks have keyed measurement views.</p>'
        )
    return (
        '<details class="source-group" id="measurement-coverage">'
        '<summary>Portfolio coverage by workbook</summary>'
        f'<p>{data["registeredProjects"]} registered projects. {data["masterProjects"]} have Master quantity reviews. '
        f'{data["deskProjects"]} have a matching Desk Resources catalogue record.</p>'
        + issue_status +
        f'<p class="caption">Coverage read {escape(data["readAtUtc"])}. A project row can represent intake or a partial review.</p>'
        '<table class="measurement-table"><thead><tr><th scope="col">Workbook</th>'
        '<th scope="col">Registered project rows</th><th scope="col">Scope status</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></details>'
    )


def render(publication, galleries, coverage):
    sections = [
        ('trade-reinforcement', 'Reinforcement BBS'), ('trade-concrete', 'Concrete QTO'),
        ('trade-foundations', 'Foundation and earthworks'), ('trade-formwork', 'Formwork and masonry'),
        ('trade-finishes', 'Plaster and finishes'), ('measurement-control', 'Measurement Master and BOQ'),
        ('measurement-methodology', 'Methodology and Memory Wall'), ('closed-and-archived-work', 'Closed and archived work'),
    ]
    jump = ''.join(f'<a href="#{id_}">{escape(title)}</a>' for id_, title in sections)
    expected = [[group['key'], len(group['cards'])] for group in galleries]
    catalog = (
        '<div id="registeredWorkbookLinks"><div id="approvedWorkbookGalleries" '
        'data-json="data/quantity-links.json" data-allow-drive-search="true" '
        f'data-expected="{escape(json.dumps(expected), quote=True)}"><p data-workbook-loading>'
        'Loading workbook directories…</p></div></div>'
    )
    reading = 'Dated Sheet snapshot' if publication['sourceMode'] == 'AI_READ_SHEET_SNAPSHOT' else 'Authenticated Sheet read'
    evidence = f'{reading} · {escape(publication["readAtUtc"])} · {escape(publication["sourceCheckpoint"])}'
    return (
        f'<nav id="measurement-navigation" class="measurement-sections" aria-label="Measurement topics">{jump}</nav>'
        '<script defer src="measurement-projects.js"></script>'
        + section(*sections[0], '<div id="measurement-bbs-gallery"></div>' + catalog)
        + section(*sections[1], '<div id="measurement-concrete-gallery"></div>')
        + section(*sections[2], source_list([
            ('PCC bedding workbook', 'PCC_CONCRETE_QTO'), ('Excavation and earthwork', 'EXCAVATION_QTO'),
            ('Backfilling and compaction', 'BACKFILLING_QTO'), ('Stone and brick soling', 'SOLING_QTO'),
        ]) + '<p>Excavation, backfill and soling require source, scope and measurement-unit review before BOQ admission.</p>')
        + section(*sections[3], source_list([
            ('Shuttering and formwork', 'SHUTTERING_QTO'), ('Brick, block and stone masonry', 'MASONRY_QTO'),
        ]))
        + section(*sections[4], source_list([
            ('Internal and external plaster', 'PLASTER_QTO'), ('Painting and surface preparation', 'PAINT_QTO'),
            ('Flooring and screeding', 'FLOORING_QTO'), ('Floor and wall tiling', 'TILING_QTO'),
            ('Waterproofing', 'WATERPROOFING_QTO'), ('Ceiling and suspended finishes', 'CEILING_QTO'),
        ]))
        + section(*sections[5], f'<p class="caption">{evidence}</p>'
                  + '<p>All HOLD and alternative rows are excluded from released totals.</p>'
                  + '<p>' + search_link('PROJECT_MATERIAL_AND_WORK_SUMMARY', 'Open Measurement Master') + ' · '
                  + search_link('Fishtail Builders Work Measurement Evidence', 'Open measured-work evidence')
                  + ' · <a href="data/measurement-source-receipt.json">Source receipt</a></p>'
                  + coverage_view(coverage) + project_views(publication))
        + section(*sections[6], '<p><a href="memory-posters.html#jp-meas-norm-01">JP-MEAS-NORM-01 on the Memory Wall</a></p>'
                  + source_list([('Measurement Control Protocol', 'JP Measurement Control Protocol'),
                                 ('Python calculation kernel', 'JP Measurement Python Calculation Kernel')]))
        + section(*sections[7], '<p>Earlier measurement and project costing records are available through their original custody.</p>'
                  + source_list([('Measurement revision archive', 'Archive & Version History'),
                                 ('Archived Amrit Rawat measurements and BOQ', 'Amrit Rawat Measurements BOQ AOC')]))
    )


def memory_rule(posters):
    poster, = [p for p in posters['posters'] if p['id'] == 'jp-meas-norm-01']
    return section(poster['id'], poster['takeaway'], f'<p>{escape(poster["detail"])}</p>'
                   '<p><a href="quantity-workbooks.html#measurement-methodology">Open measurement methodology</a></p>')
