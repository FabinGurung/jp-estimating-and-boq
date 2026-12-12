"""Public-safe material-planning helpers.

These functions aggregate an existing engineering review scenario. They do
not determine structural dimensions, construction approval, or cutting lists.
No project data, production credentials or provider identifiers are included.
"""
from math import ceil, isfinite

STEEL_FIELDS = ("run", "mass", "reserve_run", "reserve_kg")

def summary(items, fields):
    """Sum numerically validated fields, without mixing scenario scope."""
    records = list(items)
    return {key: sum(row[key] for row in records) for key in fields}

def diameter_rows(items, standards):
    """Aggregate base and separate conditional allowance by diameter.

    standards maps diameter to (rods_per_bundle, reference_rod_length_m).
    These are equivalent rod and bundle allowances, not a cut optimization.
    Caller is responsible for selecting mutually exclusive, applicable scope.
    """
    records = list(items)
    result = []
    for diameter in sorted({row["dia"] for row in records}):
        group = [row for row in records if row["dia"] == diameter]
        for row in group:
            for name in STEEL_FIELDS:
                if not isfinite(row[name]) or row[name] < 0:
                    raise ValueError(f"Invalid {name}")
        totals = summary(group, STEEL_FIELDS)
        rods_per_bundle, length = standards[diameter]
        if not isfinite(length) or length <= 0 or rods_per_bundle <= 0 or int(rods_per_bundle) != rods_per_bundle:
            raise ValueError("Invalid stock standard")
        equivalent = ceil(totals["run"] / length - 1e-10)
        with_reserve = ceil((totals["run"] + totals["reserve_run"]) / length - 1e-10)
        result.append(dict(dia=diameter, **totals, rod_equiv=equivalent,
                           bundles=ceil(equivalent / rods_per_bundle),
                           reserve_rod_equiv=with_reserve,
                           reserve_bundles=ceil(with_reserve / rods_per_bundle),
                           bundle_standard=rods_per_bundle))
    return result

def _self_test():
    test = [{"dia": 8, "run": 24, "mass": 9.5, "reserve_run": 1, "reserve_kg": .4},
            {"dia": 8, "run": 0, "mass": 0, "reserve_run": 0, "reserve_kg": 0}]
    q, = diameter_rows(test, {8: (2, 12)})
    assert q["rod_equiv"] == 2 and q["bundles"] == 1
    assert q["reserve_rod_equiv"] == 3 and q["reserve_bundles"] == 2
    assert q["mass"] == 9.5 and q["reserve_kg"] == .4
    assert diameter_rows([], {}) == []

if __name__ == "__main__":
    _self_test()
