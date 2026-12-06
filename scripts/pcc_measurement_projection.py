#!/usr/bin/env python3
"""Reproduce the PCC member schedule from a private, revisioned workbook readback."""

import argparse
from collections import Counter, defaultdict
import json
from math import isclose, isfinite
from pathlib import Path


MEASURES = (
    ('PCC_VOLUME', 'm³', '12_MEMBER_MATERIALS', 'B'),
    ('CEMENT_BAGS', '50 kg bags', '12_MEMBER_MATERIALS', 'C'),
    ('SAND_VOLUME', 'm³', '12_MEMBER_MATERIALS', 'D'),
    ('AGGREGATE_VOLUME', 'm³', '12_MEMBER_MATERIALS', 'E'),
    ('WATER_TRIAL', 'L', '13_MEMBER_WATER', 'B'),
)
SIDES = ('Left projection', 'Right projection', 'Front projection', 'Rear projection')


def indexed(rows, name):
    result = {}
    for row_number, row in enumerate(rows[1:], 2):
        if not row:
            continue
        key = row[0]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError(f'{name} has a duplicate or invalid key at row {row_number}')
        result[key] = (row_number, row[1:])
    return result


def number(value, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError('Missing or non-numeric PCC input')
    if value < 0 or (positive and value == 0):
        raise ValueError('PCC input outside the accepted range')
    return value


def volumes(inputs, free_projection):
    length, width, thickness = (number(inputs[k], positive=True) for k in ('RCC length', 'RCC width', 'Thickness'))

    def rectangle(left, right, front, rear):
        return (length + left + right) * (width + front + rear) * thickness / 1e9

    sides = [inputs[side] for side in SIDES]
    footprint = rectangle(0, 0, 0, 0)
    if all(side is None for side in sides):
        upper = max(rectangle(0, free_projection, free_projection, free_projection),
                    rectangle(free_projection, free_projection, 0, free_projection))
        return footprint, {'LOWER': footprint, 'UPPER': upper}
    if any(side is None for side in sides):
        raise ValueError('Partly resolved offsets need a separately reviewed scenario')
    return footprint, {'RULE': rectangle(*(number(side) for side in sides))}


def assert_parity(expected, recorded, label):
    if not isclose(number(recorded), expected, rel_tol=0, abs_tol=1e-8):
        raise ValueError(f'PCC numerical parity failed for {label}')


def build_projection(readback):
    revision = readback['workbookRevision']
    if not revision:
        raise ValueError('Workbook revision is required')
    tables = readback['tables']
    members = indexed(tables['03_FOOTING_REGISTER'], 'footings')
    plan = indexed(tables['14_FOUNDATION_PLAN'], 'plan')
    sources = indexed(tables['02_SOURCE_REGISTER'], 'sources')
    materials = indexed(tables['12_MEMBER_MATERIALS'], 'materials')
    water = indexed([row if row and row[0] != 'Water planning input' else []
                     for row in tables['13_MEMBER_WATER']], 'water')
    checks = indexed([row for row in tables['05_PCC_CALCULATION'] if row and (row[0] in members or row[0] == 'Member reference')], 'calculation')
    parameters = {row[1]: row[2] for row in tables['06_MATERIAL_QUANTITIES']
                  if len(row) >= 3 and row[0] in ('Source mix', 'Planning')}
    mix = [number(parameters[item], positive=True) for item in ('Cement parts', 'Sand parts', 'Aggregate parts')]
    dry = number(parameters['Dry factor'], positive=True)
    density = number(parameters['Cement bulk density'], positive=True)
    bag = number(parameters['Bag weight'], positive=True)
    if bag != 50:
        raise ValueError('Check the bag-unit label against the revised workbook assumption')
    waste = number(parameters['Wastage']) / 100
    free_projection = number(readback['freeProjectionMm'], positive=True)
    geometry = defaultdict(dict)
    for key, parameter, value, source, _ in tables['04_PCC_GEOMETRY'][1:]:
        if key not in members or parameter in geometry[key] or source not in sources:
            raise ValueError('PCC geometry has an orphan or duplicate')
        geometry[key][parameter] = value
    if set(geometry) != set(members) or set(plan) != set(members) or set(checks) != set(members) or set(water) != set(materials):
        raise ValueError('PCC member or scenario registers do not reconcile')

    scope = []
    values = []
    schedules = defaultdict(list)
    used = set()
    footing_checks = Counter()
    for member, (_, (project, grid, kind, _)) in members.items():
        footprint, scenarios = volumes(geometry[member], free_projection)
        _, (footprint_recorded, gross_recorded, *_) = checks[member]
        assert_parity(footprint, footprint_recorded, member + ' footprint')
        footing_checks['footprint'] += 1
        if 'RULE' in scenarios:
            assert_parity(scenarios['RULE'], gross_recorded, member + ' full bed')
            footing_checks['fullBed'] += 1
        elif gross_recorded is not None:
            raise ValueError('Unresolved eccentric bed has a stated full volume')
        for scenario, volume in scenarios.items():
            key = f'{member}|{scenario}'
            material_row, recorded = materials[key]
            water_row, (water_recorded, cement_recorded, wc, *_) = water[key]
            material_basis = volume * dry * (1 + waste) / sum(mix)
            cement = material_basis * mix[0] * density
            results = [volume, cement / bag, material_basis * mix[1], material_basis * mix[2], cement * number(wc)]
            assert_parity(cement, cement_recorded, key + ' cement mass')
            for (measure, unit, table, column), expected, value in zip(MEASURES, results, [*recorded, water_recorded], strict=True):
                assert_parity(expected, value, key + ' ' + measure)
                fact = f'{key}|{measure}|{revision}'
                row_number = water_row if table == '13_MEMBER_WATER' else material_row
                scope.append([fact, member, scenario, measure, revision])
                values.append([fact, value, unit, 'HOLD', f"'{table}'!{column}{row_number}"])
            used.add(key)
            _, (x, y, coordinate_class, coordinate_source) = plan[member]
            if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not isfinite(n) for n in (x, y)):
                raise ValueError('PCC plan coordinate is missing or invalid')
            display_grid = coordinate_source.partition('legacy FK = ')[2].partition(';')[0] or grid
            schedules[project].append({'grid': grid, 'displayGrid': display_grid,
                'type': kind, 'scenario': scenario, 'basis': coordinate_class,
                'xMm': x, 'yMm': y, 'lengthMm': geometry[member]['RCC length'],
                'widthMm': geometry[member]['RCC width'], 'thicknessMm': geometry[member]['Thickness'], 'values': [*recorded, water_recorded]})
    if used != set(materials):
        raise ValueError('Unreferenced PCC material scenario')
    return {'workbookRevision': revision, 'memberCount': len(members), 'scenarioCount': len(used),
            'footingParity': dict(footing_checks), 'factScope': scope, 'factValues': values,
            'projects': {key: rows for key, rows in schedules.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('readback', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    payload = json.loads(args.readback.read_text(encoding='utf-8'))
    projection = build_projection(payload)
    args.output.write_text(json.dumps(projection, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{projection['memberCount']} PCC members, {projection['scenarioCount']} scenarios, "
          f"{len(projection['factValues'])} material/volume/water comparisons passed; all facts HOLD")


if __name__ == '__main__':
    main()
