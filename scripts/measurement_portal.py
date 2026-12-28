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
A7_MEMORY_WALL = 'https://fabingurung.github.io/jp-a7-system-registry/memory-wall.html'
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
TRADE_GALLERIES = (
    ('foundations', 'Foundation and earthworks', (
        ('pcc', 'PCC bedding', 'PCC_CONCRETE_QTO', 'Footing beds, offsets and concrete materials'),
        ('excavation', 'Excavation and earthwork', 'EXCAVATION_QTO', 'Footing pits, trenches and bank volumes'),
        ('backfilling', 'Backfilling and compaction', 'BACKFILLING_QTO', 'Compacted fill, deductions and loose-volume factors'),
        ('soling', 'Stone and brick soling', 'SOLING_QTO', 'Measured layer extents and thickness'),
    )),
    ('formwork', 'Formwork and masonry', (
        ('shuttering', 'Shuttering and formwork', 'SHUTTERING_QTO', 'Concrete contact faces and deductions'),
        ('masonry', 'Brick, block and stone masonry', 'MASONRY_QTO', 'Wall lengths, openings and material quantities'),
    )),
    ('finishes', 'Plaster and finishes', (
        ('plaster', 'Internal and external plaster', 'PLASTER_QTO', 'Wall and ceiling extents, thickness and openings'),
        ('paint', 'Painting and surface preparation', 'PAINT_QTO', 'Measured faces, coating systems and coats'),
        ('flooring', 'Flooring and screeding', 'FLOORING_QTO', 'Floor zones, finish areas and build-ups'),
        ('tiling', 'Floor and wall tiling', 'TILING_QTO', 'Tile areas, skirting and measured deductions'),
        ('waterproofing', 'Waterproofing', 'WATERPROOFING_QTO', 'Treated surfaces, upstands and overlaps'),
        ('ceiling', 'Ceiling and suspended finishes', 'CEILING_QTO', 'Ceiling zones, soffits and openings'),
    )),
)

MEASUREMENT_CSS = """
.measurement-route{color-scheme:light;--measure-paper:#efede6;--measure-panel:#f7f5ee;--measure-card:#faf8f1;
--measure-ink:#272d2b;--measure-muted:#49514c;--measure-line:#827e74;--measure-link:#28544a;
--measure-header:#29332f;--measure-header-ink:#faf8f1;background:var(--measure-paper);color:var(--measure-ink)}
.measurement-route header{background:var(--measure-header);color:var(--measure-header-ink)}
.measurement-route header nav a[aria-current=page]{background:var(--measure-card);color:var(--measure-ink)}
.measurement-route main a{color:var(--measure-link)}
.measurement-route .caption,.measurement-route .sub,.measurement-route .jp-wb-card small{color:var(--measure-muted)}
.measurement-route .section-card,.measurement-route .source-group,.measurement-route .jp-wb-controls button{
background:var(--measure-panel);color:var(--measure-ink);border-color:var(--measure-line);box-shadow:none}
.measurement-route .jp-workbook-gallery{background:var(--measure-paper)!important;color:var(--measure-ink)!important;
border-color:var(--measure-line)!important;box-shadow:none}
.measurement-route .jp-wb-card{background:var(--measure-card);color:var(--measure-ink);border-color:var(--measure-line);
border-top-color:var(--measure-line)!important;box-shadow:none}
.measurement-route .jp-wb-card a{color:var(--measure-link)!important}
.measurement-route .jp-wb-card[data-active=true]{border-color:var(--measure-link)!important;box-shadow:none}
.measurement-route a:focus-visible,.measurement-route button:focus-visible,.measurement-route select:focus-visible,
.measurement-route summary:focus-visible,.measurement-route .jp-workbook-gallery :focus-visible{outline:2px solid currentColor;outline-offset:3px}
.measurement-route h2,.measurement-route [id^=trade-]{scroll-margin-top:130px}
.measurement-route [hidden]{display:none!important}
.measurement-sections{display:flex;gap:.45rem;flex-wrap:wrap;white-space:normal;margin:0 0 1rem}
.measurement-sections a{border:1px solid var(--measure-line);padding:.45rem .65rem;line-height:1.25}
.measurement-actions{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;margin:1rem 0}
.measurement-actions select{background:var(--measure-panel);color:var(--measure-ink);font:inherit;
border:1px solid var(--measure-line);padding:.4rem;max-width:100%}
.measurement-route .measurement-table{width:100%;table-layout:fixed;font-size:.9rem;border-collapse:collapse}
.measurement-route .measurement-table th,.measurement-route .measurement-table td{background:var(--measure-panel);
border-color:var(--measure-line);min-width:0;overflow-wrap:anywhere}
.measurement-route .measurement-table small{display:block}
@media(prefers-color-scheme:dark){.measurement-route{color-scheme:dark;--measure-paper:#1d2321;
--measure-panel:#252e2a;--measure-card:#303b36;--measure-ink:#f2f0e6;--measure-muted:#c2cdc4;
--measure-line:#859286;--measure-link:#b8dace;--measure-header:#202825;--measure-header-ink:#f2f0e6}}
@media(max-width:480px){.measurement-route .jp-wb-card[data-active=false]>*{visibility:hidden}}
@media(max-width:600px){.measurement-route h2,.measurement-route [id^=trade-]{scroll-margin-top:1rem}.measurement-route .measurement-table{font-size:.79rem}.measurement-route .measurement-table th,.measurement-route .measurement-table td{padding:5px}}
"""


def search_link(title, label):
    return f'<a href="{DRIVE_SEARCH}{quote(title, safe="")}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def workbook_galleries(bbs_group, concrete_group):
    structural = [
        dict(group, cards=[dict(card, url=DRIVE_SEARCH + quote(WORKBOOK_NAMES[card['key']], safe=''))
                          for card in group['cards']])
        for group in (bbs_group, concrete_group)
    ]
    trade = [
        {'key': key, 'title': title, 'cards': [
            {'key': card, 'title': label, 'detail': detail, 'url': DRIVE_SEARCH + quote(workbook, safe='')}
            for card, label, workbook, detail in entries
        ]}
        for key, title, entries in TRADE_GALLERIES
    ]
    return structural + trade


def coverage_snapshot(data):
    keys = {'schema', 'readAtUtc', 'registeredProjects', 'masterProjects', 'deskProjects', 'modules'}
    if not keys <= set(data) <= keys | {'estimatingIssue', 'staircaseCoverage', 'matrix', 'reportReview'} or data['schema'] != 'jp.measurement.coverage.v1':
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
                or not 0 < issue['concreteProjects'] + issue['scopeOnlyProjects'] <= registered
                or issue['reinforcementProjects'] > issue['concreteProjects'] + issue['scopeOnlyProjects']
                or issue['normalizedStructuralWorkbooks'] > 2 * len(STRUCTURAL_ITEMS)):
            raise ValueError('Invalid estimating issue coverage')
    if 'staircaseCoverage' in data:
        stairs = data['staircaseCoverage']
        fields = {'registeredInBoth', 'concreteIssues', 'reinforcementIssues'}
        if (not isinstance(stairs, dict) or set(stairs) != fields
                or any(type(n) is not int or not 0 <= n <= registered for n in stairs.values())
                or max(stairs['concreteIssues'], stairs['reinforcementIssues']) > stairs['registeredInBoth']):
            raise ValueError('Invalid staircase coverage')
    if 'matrix' in data:
        m = data['matrix']
        fields = {'registeredWorkbooks','projectWorkbookPairs','unmapped','deskScope','otherReview','ownerReadbacks'}
        if (not isinstance(m, dict) or set(m) != fields or
                any(type(n) is not int or n < 0 for n in m.values()) or
                m['registeredWorkbooks'] != len(COVERAGE_MODULES) or
                m['ownerReadbacks'] != m['registeredWorkbooks'] or
                m['projectWorkbookPairs'] != registered * m['registeredWorkbooks'] or
                m['projectWorkbookPairs'] != m['unmapped'] + m['deskScope'] + m['otherReview']):
            raise ValueError('Coverage matrix totals do not reconcile')
    if 'reportReview' in data:
        r = data['reportReview']
        if (not isinstance(r, dict) or set(r) != {'edition','registeredReviewGroups','heldGroups'} or
                not re.fullmatch(r'R[0-9]{2}', r['edition']) or
                type(r['registeredReviewGroups']) is not int or r['registeredReviewGroups'] < 1 or
                r['heldGroups'] != r['registeredReviewGroups']):
            raise ValueError('Report review coverage invalid')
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
        'displayProjects': len({PROJECT_DISPLAY_ALIASES.get(row[0], row[0]) for row in rows}),
        'quantityStates': {'hold': sum(row[4].startswith('HOLD —') for row in rows),
                           'preliminary': sum(row[4].startswith('PRELIMINARY / HOLD —') for row in rows),
                           'approved': sum(row[4].startswith('APPROVED —') for row in rows)},
        'displaySha256': sha256(fingerprint).hexdigest(),
        'coverageReadAtUtc': coverage['readAtUtc'],
        'coverageSha256': sha256(coverage_fingerprint).hexdigest(),
        'buildCommit': build or None,
    }


def section(id_, title, body):
    return f'<section id="{id_}" class="section-card"><h2>{escape(title)}</h2>{body}</section>'


def source_list(items):
    return '<ul>' + ''.join(f'<li>{search_link(title, label)}</li>' for label, title in items) + '</ul>'


def gallery_target(group):
    return (f'<div id="measurement-{group["key"]}-gallery"><ul data-workbook-fallback>'
            + ''.join(f'<li><a href="{escape(c["url"], quote=True)}" target="_blank" '
                      f'rel="noopener noreferrer">{escape(c["title"])}</a></li>' for c in group['cards'])
            + '</ul></div>')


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
            f'{issue["normalizedStructuralWorkbooks"]} specialist workbooks have keyed measurement views. '
            f'Historical issue scope: {issue["concreteProjects"] + issue["scopeOnlyProjects"]} projects of the current {data["registeredProjects"]} registered; later registrations are not retroactive issue coverage.</p>'
        )
    stairs = data.get('staircaseCoverage')
    if stairs:
        issue_status += (
            f'<p id="staircase-coverage">Both staircase workbooks track {stairs["registeredInBoth"]} registered projects. '
            f'Issued concrete quantities cover {stairs["concreteIssues"]} of those projects. '
            f'Issued reinforcement schedules cover {stairs["reinforcementIssues"]}. These estimating issues are on HOLD.</p>'
        )
    return (
        '<details class="source-group" id="measurement-coverage">'
        '<summary>Portfolio coverage by workbook</summary>'
        f'<p>{data["registeredProjects"]} registered projects. {data["masterProjects"]} have original Master calculation tabs. '
        f'{data["deskProjects"]} have a matching Desk Resources catalogue record.</p>'
        + issue_status +
        (f'<p id="coverage-matrix">{data["matrix"]["registeredWorkbooks"]} registered specialist workbooks; '
         f'{data["matrix"]["projectWorkbookPairs"]} project/workbook combinations: '
         f'{data["matrix"]["unmapped"]} unmapped, {data["matrix"]["deskScope"]} Desk scope-only, '
         f'{data["matrix"]["otherReview"]} other documented review states. All remain gated; registration is not a measured quantity.</p>'
         if 'matrix' in data else '') +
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
        ('current-material-report-editions', 'Current material planning reports'),
    ]
    jump = ''.join(f'<a href="#{id_}">{escape(title)}</a>' for id_, title in sections)
    expected = [[group['key'], len(group['cards'])] for group in galleries]
    catalog = (
        '<div id="registeredWorkbookLinks"><div id="approvedWorkbookGalleries" '
        'data-json="data/quantity-links.json" data-allow-drive-search="true" '
        f'data-expected="{escape(json.dumps(expected), quote=True)}"></div></div>'
    )
    reading = {'AI_READ_SHEET_SNAPSHOT': 'Dated Sheet snapshot',
               'AUTHENTICATED_INDEX_SNAPSHOT': 'Authenticated approved Sheet snapshot',
               'AUTHENTICATED_MASTER_AND_INDEX_READ': 'Authenticated Master and snapshot read'}.get(publication['sourceMode'], 'Unverified source mode')
    evidence = f'{reading} · {escape(publication["readAtUtc"])} · {escape(publication["sourceCheckpoint"])}'
    states = projection_receipt(publication, coverage)['quantityStates']
    project_count = len({PROJECT_DISPLAY_ALIASES.get(row[0], row[0]) for row in publication['rows']})
    freshness = ('The approved snapshot is refreshed by the authorized source owner. Authentication of the index does not mean continuous access to the private Master.'
                 if publication['sourceMode'] == 'AUTHENTICATED_INDEX_SNAPSHOT' else 'The source timestamp is the verified snapshot capture, not a construction release.')
    return (
        f'<nav id="measurement-navigation" class="measurement-sections" aria-label="Measurement topics">{jump}</nav>'
        '<script defer src="measurement-projects.js"></script>'
        + '<p class="caption">Swipe, drag or use the arrows to browse workbooks. Each group also has a list of links.</p>'
        + catalog
        + ''.join(section(*sec, gallery_target(group)) for sec, group in zip(sections[:5], galleries, strict=True))
        + section(*sections[5], f'<p class="caption">{evidence}</p>'
                  + f'<p id="publication-counts">{len(publication["rows"])} display rows across {project_count} projects: {states["preliminary"]} preliminary/HOLD, {states["hold"]} HOLD, {states["approved"]} approved. All HOLD and alternative rows are excluded from released totals.</p>'
                  + f'<p class="caption">{escape(freshness)}</p>'
                  + '<p>For all registered projects and direct member and combined PDFs, open the Measurement Master and select <strong>00_FILE_CABINET</strong> (authorized Drive access required).</p>'
                  + '<p><a href="https://fabingurung.github.io/jp-drawing-coordination/">Drawing library</a> · <a href="https://fabingurung.github.io/jp-field-desk-library/">Desk and working drawings</a> · <a href="#current-material-report-editions">Report editions</a></p>'
                  + '<p>' + search_link('PROJECT_MATERIAL_AND_WORK_SUMMARY', 'Open Measurement Master') + ' · '
                  + search_link('Fishtail Builders Work Measurement Evidence', 'Open measured-work evidence')
                  + ' · <a href="data/measurement-source-receipt.json">Source receipt</a> · <a href="data/measurement-publication.json">Approved display data</a> · <a href="data/measurement-coverage.json">Coverage data</a></p>'
                  + coverage_view(coverage) + project_views(publication))
        + section(*sections[6], '<p><a href="memory-posters.html#jp-meas-norm-01">Measurement Memory Wall</a>'
                  + f' · <a href="{A7_MEMORY_WALL}">A7 Memory Wall</a></p>'
                  + source_list([('Measurement Control Protocol', 'JP Measurement Control Protocol'),
                                 ('Python calculation kernel', 'JP Measurement Python Calculation Kernel')]))
        + section(*sections[7], '<p>Earlier measurement and project costing records are available through their original custody.</p><p><a href="#current-material-report-editions">Current material planning reports</a></p>'
                  + source_list([('Measurement revision archive', 'Archive & Version History'),
                                 ('Archived Amrit Rawat measurements and BOQ', 'Amrit Rawat Measurements BOQ AOC')]))
        + section(*sections[8], '<p class="caption">R04 original report types; subsequent R06 foundation summaries and R07 structure-and-storey review packages.</p>'
                  + (f'<p id="report-review-count">Latest registered {escape(coverage["reportReview"]["edition"])}: {coverage["reportReview"]["registeredReviewGroups"]} combined review/index entries, all REVIEW / HOLD. Direct PDFs remain in authorized Drive custody.</p>'
                     if 'reportReview' in coverage else '')
                  + '<ul><li>Type 1: indexed source drawing and quantity atlas.</li>'
                  '<li>Type 2: modular member and trade calculations including updated transverse reinforcement and separate conditional lap allowance.</li>'
                  '<li>Type 3: combined and separate stage material and diameter schedules.</li></ul>'
                  '<p>Base requirements, conditional reserves, external structures and alternatives stay separate. Net purchasing requires confirmed stock, deliveries, scope and engineering approval. Project-specific files and quantities stay in authorized native workbooks and controlled Drive custody. Earlier report editions remain archived. This review status does not supersede the dated public source snapshot above.</p>')
    )


def memory_rule(posters):
    poster, = [p for p in posters['posters'] if p['id'] == 'jp-meas-norm-01']
    return section(poster['id'], poster['takeaway'], f'<p>{escape(poster["detail"])}</p>'
                   '<p><a href="quantity-workbooks.html#measurement-methodology">Open measurement methodology</a>'
                   f' · <a href="{A7_MEMORY_WALL}">A7 Memory Wall</a></p>') + section(
        'jp-meas-sd-01', 'Storey-wise Measurement & Material Delivery — V000002',
        '<p><strong>Measurement Control Tower:</strong> how much and where. Reconcile live specialist BBS/QTO sources; '
        'issue an indexed, colour-coded vector plan and materials summary first, then every member detail, '
        'as a combined book and direct standalone PDFs. No ZIPs. Storey and cumulative totals; verified diameters, '
        'weights and approved material/order factors. Unknown scope is not zero. Check direct links and source totals.</p>'
        '<p><strong>Construction Working Drawings &amp; Specifications (JP-WD-01):</strong> what to do and how. '
        'Separate approved execution details, specifications and inspection; shared project/member IDs, not a second quantity engine. '
        'Delivery review is not engineering, procurement, construction or BOQ approval.</p>'
        '<p><a href="https://github.com/FabinGurung/jp-estimating-and-boq/blob/research/open-estimation-engine-v0.1/docs/MEASUREMENT_STOREY_DELIVERY_V1.md">Reusable procedure and acceptance checklist</a>'
        ' · <a href="https://github.com/FabinGurung/jp-estimating-and-boq/blob/research/open-estimation-engine-v0.1/docs/MEASUREMENT_PDF_REPRODUCTION_V2.md">Detailed PDF reproduction contract (page recipes, layouts, QA)</a>'
        ' · <a href="https://github.com/FabinGurung/jp-estimating-and-boq/blob/research/open-estimation-engine-v0.1/templates/measurement-delivery/v2/layout.json">Machine-readable layout tokens</a>'
        f' · <a href="{A7_MEMORY_WALL}#measurement-pdf-standard">A7 memory standard</a></p>') + section(
        'jp-meas-cabinet-01', 'Measurement file cabinet and publication',
        '<p>Keep original BBS, concrete and trade workbooks with their owners. Browse the native Master file cabinet by project, structure and storey; archive older editions by date. Publish only the approved display projection and aggregate coverage, with an exact source receipt. No private source IDs, raw member data or unapproved procurement totals in the public measurement route.</p>'
        '<p><a href="quantity-workbooks.html#measurement-control">Measurement directory and source receipt</a></p>')
