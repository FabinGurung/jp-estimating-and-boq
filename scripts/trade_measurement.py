#!/usr/bin/env python3
"""Calculate reviewed measurement scenarios without admitting them to procurement or BOQ."""

import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from urllib.parse import quote


TRADE_BASES = {
    'EXCAVATION_QTO': {'RECTANGULAR_VOLUME', 'AVERAGE_END_AREA'},
    'BACKFILLING_QTO': {'RECTANGULAR_VOLUME', 'AVERAGE_END_AREA', 'LAYER_VOLUME'},
    'SOLING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA', 'LAYER_VOLUME'},
    'SHUTTERING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA'},
    'MASONRY_QTO': {'RECTANGULAR_VOLUME', 'LAYER_VOLUME'},
    'PLASTER_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA'},
    'PAINT_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA'},
    'FLOORING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA', 'LAYER_VOLUME'},
    'TILING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA', 'LINEAR_RUN'},
    'WATERPROOFING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA'},
    'CEILING_QTO': {'RECTANGULAR_AREA', 'VERIFIED_AREA'},
}

BASE_DIMENSIONS = {
    'RECTANGULAR_AREA': ('length_mm', 'width_mm'),
    'VERIFIED_AREA': ('area_mm2',),
    'LAYER_VOLUME': ('area_mm2', 'thickness_mm'),
    'RECTANGULAR_VOLUME': ('length_mm', 'width_mm', 'height_mm'),
    'AVERAGE_END_AREA': ('section_a_mm2', 'section_b_mm2', 'length_mm'),
    'LINEAR_RUN': ('length_mm',),
}


def dimension(raw, name, allow_zero=False):
    if isinstance(raw, bool):
        raise ValueError(f'Invalid {name}')
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f'Missing or invalid {name}') from exc
    if not value.is_finite() or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f'Invalid {name}')
    return value


def stable_key(text, name):
    if not isinstance(text, str) or not text.strip() or text != text.strip():
        raise ValueError(f'Invalid {name}')
    return text


def geometry_quantity(basis, values):
    if set(values) != set(BASE_DIMENSIONS[basis]):
        raise ValueError('Dimensions must match the selected geometry basis')
    dims = [dimension(values[name], name, allow_zero=name.startswith('section_'))
            for name in BASE_DIMENSIONS[basis]]
    if basis == 'LINEAR_RUN':
        return dims[0], 'mm', 'm', Decimal(1000), Decimal(1)
    if basis == 'VERIFIED_AREA':
        return dims[0], 'mm²', 'm²', Decimal(10**6), Decimal(1)
    if basis == 'RECTANGULAR_AREA':
        return dims[0] * dims[1], 'mm²', 'm²', Decimal(10**6), Decimal(1)
    if basis == 'LAYER_VOLUME':
        return dims[0], 'mm²', 'm³', Decimal(10**9), dims[1]
    if basis == 'AVERAGE_END_AREA':
        if dims[0] == dims[1] == 0:
            raise ValueError('The interval has no measured end section')
        return (dims[0] + dims[1]) * dims[2] / 2, 'mm³', 'm³', Decimal(10**9), Decimal(1)
    return dims[0] * dims[1] * dims[2], 'mm³', 'm³', Decimal(10**9), Decimal(1)


def calculate(record):
    module = stable_key(record['moduleId'], 'module ID')
    basis = record['basis']
    if basis not in TRADE_BASES.get(module, ()):
        raise ValueError('Geometry basis is outside the specialist scope')
    member = stable_key(record['memberId'], 'member or surface ID')
    scenario = stable_key(record['scenarioId'], 'scenario ID')
    measure = stable_key(record['measure'], 'measure')
    revision = stable_key(record['revision'], 'source revision')
    source = stable_key(record['sourceId'], 'source ID')
    project = stable_key(record['projectId'], 'project ID')
    level = stable_key(record['levelId'], 'level ID')
    if record.get('measurementBasis') not in {'DRAWING', 'FIELD'}:
        raise ValueError('Choose the source measurement basis')
    if record.get('geometryReviewed') is not True:
        raise ValueError('Geometry and source identity require review')

    gross, deduction_unit, unit, divisor, factor = geometry_quantity(basis, record['dimensions'])
    deductions = record['deductions']
    if record.get('deductionsReviewed') is not True:
        raise ValueError('Confirm deductions and their nonoverlap, including an empty list')
    seen = set()
    deducted = Decimal(0)
    for entry in deductions:
        key = stable_key(entry['id'], 'deduction ID')
        stable_key(entry['sourceId'], 'deduction source ID')
        if key in seen or entry['unit'] != deduction_unit:
            raise ValueError('Duplicate or incompatible deduction')
        seen.add(key)
        deducted += dimension(entry['amount'], 'deduction')
    if deducted > gross:
        raise ValueError('Deductions exceed gross geometry')
    convert = lambda value: format(value * factor / divisor, 'f')
    return {
        'factId': '|'.join(quote(part, safe='') for part in (member, scenario, measure, revision)), 'moduleId': module,
        'projectId': project, 'levelId': level, 'sourceId': source,
        'memberId': member, 'scenarioId': scenario, 'measure': measure, 'revision': revision,
        'measurementBasis': record['measurementBasis'], 'unit': unit,
        'gross': convert(gross), 'deduction': convert(deducted), 'net': convert(gross - deducted),
        'release': 'HOLD',
    }


def batch(records):
    facts = []
    keys = set()
    for record in records:
        fact = calculate(record)
        if fact['factId'] in keys:
            raise ValueError('Duplicate quantity fact key')
        keys.add(fact['factId'])
        facts.append(fact)
    return facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    rows = json.loads(args.inputs.read_text(encoding='utf-8'), parse_float=Decimal, parse_int=Decimal)
    facts = batch(rows)
    args.output.write_text(json.dumps(facts, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(facts)} measured scenarios evaluated. All facts HOLD.')


if __name__ == '__main__':
    main()
