"""Quantity conversions for the portfolio estimating projection."""

import math


NOMINAL_GRADES = frozenset(('M10', 'M15', 'M20'))


def nominal_coefficients(rows):
    """Read per-m³ material coefficients from the owner mix library block."""
    heading = ['Grade', 'Cement kg/m³', 'Sand m³/m³', 'Aggregate m³/m³', 'Water L/m³']
    start = next(i for i, row in enumerate(rows) if row[:5] == heading)
    coefficients = {}
    for row in rows[start + 1:]:
        if len(row) != 5 or type(row[1]) not in (int, float):
            break
        grade, cement_kg, sand, aggregate, water = row
        if grade in NOMINAL_GRADES:
            if grade in coefficients or not all(math.isfinite(v) and v > 0 for v in row[1:]):
                raise ValueError(f'Invalid mix library row for {grade}')
            coefficients[grade] = (cement_kg / 50, sand, aggregate, water)
    if coefficients.keys() != NOMINAL_GRADES:
        raise ValueError('Owner mix library is missing nominal planning coefficients')
    return coefficients


def estimate_materials(volume, grade, coefficients):
    """Return wet volume, 50 kg cement bags, sand, aggregate and mixing water."""
    if type(volume) not in (int, float) or not math.isfinite(volume) or volume < 0:
        raise ValueError('Concrete volume must be a nonnegative finite number')
    if grade is None:
        return [volume, None, None, None, None]
    return [volume] + [volume * factor for factor in coefficients[grade]]


def rectangular_volume_mm(length, width, depth):
    return math.prod((length, width, depth)) / 1_000_000_000
