#!/usr/bin/env python3
"""Test the compact portal without access to private Drive."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from stage_source_only_portal import stage
from sync_estimation_sources import WORKBOOK_GROUPS, MEASUREMENT_HEADERS, validate_measurement_rows, SourceHold
from pcc_measurement_projection import volumes
from portfolio_measurement import estimate_materials, nominal_coefficients
from trade_measurement import TRADE_BASES, batch, calculate


def check_measurement_engines():
    fixture = {'projectId': 'P-FIXTURE', 'levelId': 'FND', 'scenarioId': 'REVIEW', 'measure': 'NET',
               'revision': 'REV-1', 'sourceId': 'S-FIXTURE', 'geometryReviewed': True,
               'deductionsReviewed': True, 'deductions': [], 'measurementBasis': 'DRAWING'}
    inputs = {
        'RECTANGULAR_AREA': ({'length_mm': 2000, 'width_mm': 3000}, '6', 'm²'),
        'LAYER_VOLUME': ({'area_mm2': 2000000, 'thickness_mm': 100}, '0.2', 'm³'),
        'RECTANGULAR_VOLUME': ({'length_mm': 2000, 'width_mm': 3000, 'height_mm': 1000}, '6', 'm³'),
    }
    for module, allowed in TRADE_BASES.items():
        basis = next(name for name in inputs if name in allowed)
        dimensions, expected, unit = inputs[basis]
        record = dict(fixture, moduleId=module, memberId=f'M|{module}', basis=basis, dimensions=dimensions)
        fact = calculate(record)
        assert (fact['net'], fact['unit'], fact['release']) == (expected, unit, 'HOLD')
        for duplicate in (True, False):
            try:
                if duplicate:
                    batch([record, record])
                else:
                    calculate(dict(record, deductionsReviewed=False))
            except ValueError:
                pass
            else:
                raise AssertionError('Unreviewed or repeated quantities reached the output')
    rectangle = {'RCC length': 1000, 'RCC width': 1000, 'Thickness': 75,
                 'Left projection': 100, 'Right projection': 100, 'Front projection': 100, 'Rear projection': 100}
    assert volumes(rectangle, 100) == (0.075, {'RULE': 0.108})
    for side in ('Left projection', 'Right projection', 'Front projection', 'Rear projection'):
        rectangle[side] = None
    assert volumes(rectangle, 100) == (0.075, {'LOWER': 0.075, 'UPPER': 0.099})
    mix = nominal_coefficients([
        ['Grade', 'Cement kg/m³', 'Sand m³/m³', 'Aggregate m³/m³', 'Water L/m³'],
        ['M10', 221.76, .462, .924, 110.88],
        ['M15', 316.8, .44, .88, 158.4],
        ['M20', 403.2, .42, .84, 201.6],
        [],
        ['M20', 1, 1.5, 3, .5],
    ])
    assert estimate_materials(1, 'M20', mix) == [1, 403.2 / 50, .42, .84, 201.6]
    assert estimate_materials(1, None, mix) == [1, None, None, None, None]


check_measurement_engines()


def check_index_snapshot():
    from unittest.mock import patch
    from sync_estimation_sources import read_measurement_index_snapshot, measurement_fingerprint, publish_measurement_projection
    root = Path(__file__).resolve().parents[1]
    snapshot = json.loads((root/'data'/'measurement-sheet-snapshot.json').read_text())
    coverage = json.loads((root/'data'/'measurement-coverage-snapshot.json').read_text())
    rows = [MEASUREMENT_HEADERS, *snapshot['rows']]
    controls = [['Key','Value'], ['schema','jp.measurement.index-snapshot.v1'],
                ['sourceCheckpoint',snapshot['sourceCheckpoint']], ['readAtUtc',snapshot['readAtUtc']],
                ['displayRows',str(len(snapshot['rows']))], ['displaySha256',measurement_fingerprint(snapshot['rows'])],
                ['coverageJson',json.dumps(coverage)], ['coverageSha256',measurement_fingerprint(coverage, True)],
                ['scope','Display only']]
    with patch('sync_estimation_sources.sheet_rows', side_effect=[controls, rows]):
        got = read_measurement_index_snapshot(None, 'fixture')
        assert got == (snapshot['rows'], snapshot['sourceCheckpoint'], snapshot['readAtUtc'], coverage)
    tampered = [*controls[:5], ['displaySha256','0'*64], *controls[6:]]
    with patch('sync_estimation_sources.sheet_rows', side_effect=[tampered, rows]):
        try:
            read_measurement_index_snapshot(None, 'fixture')
            raise AssertionError('Tampered publication accepted')
        except SourceHold:
            pass
    with TemporaryDirectory() as tmp, patch('sync_estimation_sources.sheet_rows',
            side_effect=[controls, rows, SourceHold('Measurement projection: HTTP 403')]):
        site = Path(tmp)
        (site/'data').mkdir()
        publish_measurement_projection(None, 'private', 'index', site)
        result = json.loads((site/'data'/'measurement-publication.json').read_text())
        assert result['sourceMode'] == 'AUTHENTICATED_INDEX_SNAPSHOT' and result['rows'] == snapshot['rows']
    with TemporaryDirectory() as tmp, patch('sync_estimation_sources.sheet_rows',
            side_effect=[controls, rows, rows[:-1], [[snapshot['sourceCheckpoint']]]]):
        try:
            publish_measurement_projection(None, 'private', 'index', Path(tmp))
            raise AssertionError('Changed Master accepted')
        except SourceHold:
            pass


check_index_snapshot()

with TemporaryDirectory() as tmp:
    site=Path(tmp)
    data=site/'data'
    data.mkdir()
    n=0
    def cards(entries):
        global n
        out=[]
        for key,title,detail,*_ in entries:
            n+=1
            out.append(dict(key=key,title=title,detail=detail,url=f'https://docs.google.com/spreadsheets/d/fixture-{n:030d}/edit'))
        return out
    core=[dict(key=k,title=t,cards=cards([item for item in e if item[3] != 'Archived'])) for k,t,e in WORKBOOK_GROUPS]
    quantity=[dict(key='bbs',title='BBS',cards=cards([('bbs-slab','Slab BBS',''),('bbs-beam','Beam BBS',''),('bbs-shear','Shear Wall BBS',''),('bbs-stair','Staircase BBS',''),('bbs-footing','Footing BBS',''),('bbs-column','Column BBS',''),('bbs-water-tank','Water Tank BBS','')])),
              dict(key='concrete',title='Concrete QTO',cards=cards([(f'concrete-{key}',key+' concrete','Planning only') for key in ('slab','beam','shear','stair','footing','column','water-tank')])),
              dict(key='quantity',title='Measurement',cards=cards([('project-materials','Project materials','Manual snapshot'),('field-1','Measurement','')]))]
    payloads={'estimating-workbook-links.json':dict(schema='jp.estimating.workbook-links.v1',groups=core),
        'quantity-workbook-links.json':dict(groups=quantity),
        'estimating-project-directory.json':dict(schema='jp.estimating.project-directory.v1',groups=[],readAtUtc='2026-11-24T00:00:00Z'),
        'estimating-source-receipt.json':dict(reinforcement=[dict(item=x,sourceRead=True) for x in ['Slab','Beam','Shear wall','Staircase','Footing','Column','Water Tank']])}
    payloads['clean-wage-summaries.json'] = dict(schema='jp.clean-wage-summaries.v1', sections=[], readAtUtc='2026-11-25T00:00:00Z')
    for kind in ('vendors','contractors'):
        url='https://docs.google.com/spreadsheets/d/fixture-'+('v' if kind=='vendors' else 'c')*30+'/edit'
        record=dict(name='Fixture Vendor' if kind=='vendors' else 'Fixture Contractor',url=url+'#gid=123')
        if kind=='contractors':
            record['project']='Fixture Project'
        payloads[f'{kind}-directory.json']=dict(schema='jp.business-directory.v1',kind=kind,source='AUTHENTICATED_SHEET_READ',readAtUtc='2026-11-27T00:00:00Z',registerUrl=url,records=[record])
    payloads['plumbing-comparison.json']=dict(schema='jp.plumbing-comparison.v2',source='REVIEWED_SHEET_SNAPSHOT',url='https://docs.google.com/spreadsheets/d/fixture-comparison-12345678901234567890/edit',title='Fixture comparison',vendors=[['Fixture A',100,'Unknown',10,'Partial'],['Fixture B',100,'30%',14,'Complete'],['Fixture C',200,'30%',21,'Complete'],['Fixture D',90,'Unknown',9,'Complete']],strategies=[['Best one',90,'Fixture D'],['Best two',80,'Conditional'],['Best three',79,'Conditional'],['All four',78,'Conditional']])
    fixture_row=['Fixture Project','Z +3000 mm','SLAB BBS · D08 MUUTHA · TRIAL','3 muutha','PRELIMINARY / HOLD — not order']
    alias_rows=[['Samir Man Ghubaju', *fixture_row[1:]],
                ['Samir Man Gubhaju', 'Z +6000 mm', *fixture_row[2:]]]
    assert validate_measurement_rows([MEASUREMENT_HEADERS,fixture_row])==[fixture_row]
    for bad in ([*fixture_row[:3],'3 muutha','HOLD — blocked'],['PRJ-000001',*fixture_row[1:]]):
        try:
            validate_measurement_rows([MEASUREMENT_HEADERS,bad])
            raise AssertionError('Unsafe measurement row accepted')
        except SourceHold:
            pass
    payloads['measurement-publication.json']=dict(schema='jp.measurement.publication.v1',sourceCheckpoint='V000003 — AI keyed refresh fixture',readAtUtc='2026-11-29T00:00:00Z',sourceMode='AI_READ_SHEET_SNAPSHOT',headers=MEASUREMENT_HEADERS,rows=[fixture_row,*alias_rows])
    root=Path(__file__).resolve().parents[1]
    for name in ('contractor-packages-status.v1.json','contractor-bills-current.v1.json'):
        payloads[name]=json.loads((root/'data'/name).read_text())
    for name,value in payloads.items():
        (data/name).write_text(json.dumps(value))
    (site/'measurements-boq.html').write_text('Archived')
    (site/'projects').mkdir()
    (site/'projects'/'old.html').write_text('Archived')
    stage(site)
    assert [g['key'] for g in json.loads((data/'home-links.json').read_text())['groups']]==['core']
    assert [g['key'] for g in json.loads((data/'registers-links.json').read_text())['groups']]==['finance']
    assert [g['key'] for g in json.loads((data/'estimating-workbook-links.json').read_text())['groups']]==['core']
    restricted_ids={c['url'].split('/d/')[1].split('/')[0] for g in core[1:3] for c in g['cards']}
    for path in list(site.glob('*.html'))+list(site.glob('*.js'))+list(data.rglob('*.json')):
        assert not any(file_id in path.read_text(encoding='utf-8') for file_id in restricted_ids), path.name
    assert sum(len(g['cards']) for g in json.loads((data/'rates-links.json').read_text())['groups'])==2
    assert {c['key'] for g in json.loads((data/'quantity-links.json').read_text())['groups'] for c in g['cards']} >= {'bbs-column','bbs-footing','bbs-water-tank'}
    assert any(c['key']=='bbs-water-tank' and 'no purchase release' in c['detail'] for g in json.loads((data/'quantity-links.json').read_text())['groups'] for c in g['cards'])
    assert any(g['key']=='concrete' and len(g['cards'])==7 for g in json.loads((data/'quantity-links.json').read_text())['groups'])
    assert 'rotateY' in (site/'portal-carousels.js').read_text()
    assert 'id="homeOverview"' in (site/'index.html').read_text()
    assert 'id="approvedWorkbookGalleries"' not in (site/'index.html').read_text()
    assert 'id="registerDirectory"' in (site/'finance.html').read_text()
    assert 'id="workforce-payroll"' in (site/'finance.html').read_text()
    assert 'id="wageSummaries"' not in (site/'finance.html').read_text()
    assert not (data/'clean-wage-summaries.json').is_file()
    assert 'Open the restricted payroll file cabinet' in (site/'finance.html').read_text()
    assert (site/'particle-study.html').is_file()
    assert 'View all ' not in (site/'portal-directory.js').read_text()
    assert 'Work keyword category' in (site/'portal-rate-evidence.js').read_text()
    assert 'id="approvedWorkbookGalleries"' not in (site/'finance.html').read_text()
    assert 'id="rateEvidence"' in (site/'rate-sources.html').read_text()
    assert (data/'contractor-summary-v0.1/page-005.jpg').is_file()
    assert len(json.loads((data/'contractor-work-items.v0.1.json').read_text())['items'])==158
    assert 'Fixture comparison' in (site/'rate-comparisons.html').read_text()
    assert 'Fixture Vendor' in (site/'vendors.html').read_text()
    assert 'Fixture Contractor' in (site/'contractors.html').read_text()
    assert (site/'memory-posters.html').read_text().count('id="contractor-bills-intake"') == 1
    assert 'JP-CB-01' in (site/'contractors.html').read_text()
    assert (data/'contractor-packages-status.v1.json').is_file()
    assert (data/'contractor-bills-current.v1.json').is_file()
    assert 'Fixture Vendor' not in (site/'finance.html').read_text()
    for page in ('index.html','rate-sources.html','projects.html','quantity-workbooks.html','finance.html','vendors.html','contractors.html'):
        html=(site/page).read_text()
        assert 'class="mascot-lane"' not in html
        assert html.count('class="mascot-track"') == 1
        assert html.count('class="motion-toggle"') == 1
    css=(site/'portal.css').read_text()
    assert '@keyframes calc-free-flight' in css
    assert '.mascot-track{position:fixed;inset:0' in css
    assert 'var(--fly-bottom)' in css and 'var(--fly-middle)' in css
    assert 'pointer-events:none' in css
    assert 'N / PAGE' not in (site/'index.html').read_text()
    assert 'W / SECTIONS' not in (site/'index.html').read_text()
    quantity = json.loads((data/'quantity-links.json').read_text())['groups']
    assert [(g['key'],len(g['cards'])) for g in quantity] == [
        ('bbs',7),('concrete',7),('foundations',4),('formwork',2),('finishes',6),
    ]
    assert len({card['url'] for group in quantity for card in group['cards']}) == 26
    assert all('/drive/u/0/search?q=' in card['url'] for group in quantity for card in group['cards'])
    measurement = (site/'quantity-workbooks.html').read_text()
    assert measurement.count('data-workbook-fallback') == 5
    assert 'prefers-color-scheme:dark' in css and 'A7 Memory Wall' in measurement
    for anchor in ('measurement-navigation', 'trade-reinforcement', 'trade-concrete', 'trade-foundations',
                   'trade-formwork', 'trade-finishes', 'measurement-control', 'measurement-methodology',
                   'closed-and-archived-work'):
        assert measurement.count(f'id="{anchor}"') == 1
    assert '3 muutha' in measurement and 'PRELIMINARY / HOLD' in measurement
    assert measurement.count('data-measurement-project=') == 2
    assert '<summary>Samir Man Gubhaju</summary>' in measurement and 'Samir Man Ghubaju' not in measurement
    assert 'Open measured-work evidence' in measurement
    assert measurement.count('id="measurement-coverage"') == 1
    assert '33 registered projects. 10 have original Master calculation tabs.' in measurement
    assert 'PM-R000001 includes 11 registered projects with concrete quantities' in measurement
    assert '21 awaiting source measurements' in measurement
    assert 'Historical issue scope: 32 projects of the current 33 registered' in measurement
    assert '13 have a matching Desk Resources catalogue record.' in measurement
    assert 'Both staircase workbooks track 32 registered projects.' in measurement
    assert 'Issued concrete quantities cover 5 of those projects. Issued reinforcement schedules cover 1.' in measurement
    assert '<th scope="row">Plaster QTO</th><td>1</td><td>Intake / HOLD</td>' in measurement
    assert 'docs.google.com/' not in measurement and 'drive/folders/' not in measurement and '#gid=' not in measurement
    assert (site/'measurement-projects.js').is_file()
    receipt = json.loads((data/'measurement-source-receipt.json').read_text())
    assert receipt['displayRows'] == 3 and len(receipt['displaySha256']) == 64
    assert receipt['sourceMode'] == 'AI_READ_SHEET_SNAPSHOT'
    assert len(receipt['coverageSha256']) == 64 and receipt['coverageReadAtUtc'].endswith('Z')
    assert (site/'memory-posters.html').read_text().count('id="jp-meas-norm-01"') == 1
    memory = (site/'memory-posters.html').read_text()
    assert memory.count('id="google-sheets-fetched"') == 1
    assert memory.count('id="drive-cabinet"') == 1
    assert 'Reviewed native Memory Palace projection: 2026-12-30' in memory
    assert memory.count('Find in Google Drive') >= 6
    assert 'memory-posters.html#drive-cabinet' in (site/'index.html').read_text()
    assert 'url=memory-posters.html#drive-cabinet' in (site/'source-sheets.html').read_text()
    assert 'Google Drive' in memory

    assert 'quantity-workbooks.html#measurement-control' in memory
    assert 'source-gallery.js' not in (site/'index.html').read_text()
    assert 'url=quantity-workbooks.html#measurement-control' in (site/'measurements-boq.html').read_text()
    assert json.loads((data/'measurement-publication.json').read_text())['rows'] == payloads['measurement-publication.json']['rows']
    assert json.loads((data/'measurement-coverage.json').read_text())['matrix']['projectWorkbookPairs'] == 858
    assert receipt['quantityStates']['approved'] == 0
    assert '00_FILE_CABINET' in measurement and 'R07' in measurement
    assert 'jp-meas-cabinet-01' in memory
    assert not (site/'projects').exists()
print('Compact portal: measurement routes, source receipt, privacy and historical redirect passed.')
