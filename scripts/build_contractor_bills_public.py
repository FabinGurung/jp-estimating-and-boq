#!/usr/bin/env python3
"""Read-only, aggregate-only public status for the A9 Contractor Bills LIVE register.

Google Drive owns all original claims, measurements, historical rows and review evidence.
Only an explicitly dispatched authenticated Actions workflow may read the LIVE Sheet.
Neither this script nor GitHub Pages writes back to Google Sheets.
"""
import argparse
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data/contractor-bills-status.v1.json"
SOURCE_TABS = (
    "Hari_Chaudhari", "Khem_Bahadur_Thapa",
    "14_Bishal paija (2)", "14_Bishal paija (3)", "13_hari_baral", "Sheet1",
)
READ_RANGES = {
    "00_MANIFEST": "A1:C35",
    "CT_CONTRACTOR_PACKAGES": "A1:J50",
    "CT_CURRENT_BILLS": "A1:L50",
    "CT_PAYMENT_EVIDENCE": "A1:S50",
    "CT_CLAIM_REGISTER": "A1:L50",
    "CT_WORK_ITEMS": "A1:N100",
    "CT_HISTORICAL_ROWS": "A1:L110",
    "CT_RECONCILIATION": "A1:J60",
    "CT_REVIEW_QUEUE": "A1:H100",
    "CT_SOURCE_INDEX": "A1:G150",
    "Hari_Chaudhari": "A1:E40",
    "Khem_Bahadur_Thapa": "A1:D21",
}
COUNT_KEYS = ("sourceTabs", "sourceRows", "claimRows", "workRows", "historicalRows",
              "comparisonRows", "reviewFlags", "approvedClaims")
PUBLIC_FIELDS = {"schema", "sourceMode", "revision", "normalizedDataRevision", *COUNT_KEYS}


def amount(value):
    try:
        return Decimal(str(value or "0").replace(",", "").strip())
    except InvalidOperation as exc:
        raise ValueError("SOURCE_NUMBER") from exc


def valid(payload):
    if set(payload) != PUBLIC_FIELDS or payload["schema"] != "jp.contractor-bills-status.v1":
        raise ValueError("PUBLIC_SCHEMA")
    if payload["sourceMode"] not in ("VERIFIED_SNAPSHOT", "MANUAL_AUTHENTICATED_READ"):
        raise ValueError("SOURCE_MODE")
    for name in ("revision", "normalizedDataRevision"):
        if not isinstance(payload.get(name), str) or not re.fullmatch(r"V[0-9]{6}", payload[name]):
            raise ValueError("CONTROL_VERSION")
    for name in COUNT_KEYS:
        if type(payload[name]) is not int or payload[name] < 0:
            raise ValueError("PUBLIC_COUNT")
    if (payload["sourceTabs"] < 1 or payload["sourceRows"] < payload["workRows"]
            or payload["approvedClaims"] > payload["claimRows"]):
        raise ValueError("SOURCE_RECONCILIATION")
    return payload


def populated(sheet, header):
    rows = sheet or []
    if not rows or not rows[0] or rows[0][0] != header:
        raise ValueError("SOURCE_HEADER")
    records = [row for row in rows[1:] if row and row[0]]
    if len({row[0] for row in records}) != len(records):
        raise ValueError("DUPLICATE_RECORD_ID")
    return records


def derive(sheets):
    manifest_rows = sheets["00_MANIFEST"]
    if not manifest_rows or manifest_rows[0][:2] != ["Field", "Value"]:
        raise ValueError("SOURCE_MANIFEST")
    manifest = {r[0]: r[1] for r in manifest_rows[1:] if len(r) > 1 and r[0]}
    if manifest.get("LIVE_REGISTER_STATUS") != "MANUAL_FIRST_UNAPPROVED":
        raise ValueError("SOURCE_GOVERNANCE")
    if manifest.get("FINANCIAL_APPROVAL") != "NOT_APPROVED":
        raise ValueError("SOURCE_FINANCIAL_STATUS")
    if any(name not in manifest.get("SOURCE_DATA_TABS", "") for name in
           ("Hari_Chaudhari", "Khem_Bahadur_Thapa", "14_Bishal paija (2)/(3)",
            "13_hari_baral", "Sheet1")):
        raise ValueError("SOURCE_TAB_CONTRACT")

    claims = populated(sheets["CT_CLAIM_REGISTER"], "Claim ID")
    works = populated(sheets["CT_WORK_ITEMS"], "Work Item ID")
    historic = populated(sheets["CT_HISTORICAL_ROWS"], "Historical Row ID")
    reconcile = populated(sheets["CT_RECONCILIATION"], "Comparison ID")
    reviews = populated(sheets["CT_REVIEW_QUEUE"], "Issue ID")
    indexed = populated(sheets["CT_SOURCE_INDEX"], "Source Row ID")
    ids = {row[0]: row for row in indexed}
    claim_ids = {r[0] for r in claims}
    if any(len(r) < 14 or r[1] not in claim_ids or r[13] != "REVIEW_REQUIRED" for r in works):
        raise ValueError("WORK_LINK_APPROVAL")
    if any(len(r) < 12 or r[10] != "NO" for r in historic):
        raise ValueError("HISTORICAL_DOUBLE_COUNT")
    if any(len(r) < 8 or r[6] not in ("OPEN", "IN_REVIEW", "RESOLVED_WITH_EVIDENCE",
                                      "REJECTED_WITH_EVIDENCE") for r in reviews):
        raise ValueError("REVIEW_STATUS")
    for r in works:
        original = r[11].split(":")[0]
        source_row = int(re.search(r"[0-9]+$", original).group(0)) if re.search(r"[0-9]+$", original) else None
        key = f"CTSI-1198426674-{source_row}"
        if (source_row is None or key not in ids or ids[key][1] != r[10]
                or ids[key][2] != r[11] or ids[key][4] != r[0]):
            raise ValueError("WORK_SOURCE_POINTER")
    for r in historic:
        if len(r) < 9 or r[0].replace("CTH-", "CTSI-", 1) not in ids:
            raise ValueError("HISTORICAL_SOURCE_POINTER")
    if any(len(r) < 7 or amount(r[6]) != 0 for r in reconcile):
        raise ValueError("SOURCE_RECONCILIATION_DIFFERENCE")
    if len(claims) != 2 or len(works) < 1:
        raise ValueError("SOURCE_CLAIM_GRAIN")
    source = sheets["Hari_Chaudhari"]
    if len(source) < 40 or len(source[1]) < 2 or len(source[39]) < 3:
        raise ValueError("PRIMARY_SOURCE_RANGE")
    primary_amount = sum((amount(r[7]) for r in works), Decimal("0"))
    # Compare source totals at paisa precision after summing the original
    # values. Sheets can return formula results with fractional binary noise.
    totals = [primary_amount, amount(claims[0][5]), amount(source[1][1]), amount(source[39][2])]
    if any(not value.is_finite() for value in totals) or len({value.quantize(Decimal("0.01")) for value in totals}) != 1:
        raise ValueError("PRIMARY_SOURCE_AMOUNT")
    if amount(claims[1][5]) != 0:
        raise ValueError("SECONDARY_SOURCE_AMOUNT")
    if not sheets["Khem_Bahadur_Thapa"] or amount(sheets["Khem_Bahadur_Thapa"][1][1]) != 0:
        raise ValueError("SECONDARY_SOURCE_RANGE")
    result = {
        "schema": "jp.contractor-bills-status.v1",
        "sourceMode": "MANUAL_AUTHENTICATED_READ",
        "revision": manifest.get("CONTROL_VERSION"),
        "normalizedDataRevision": manifest.get("NORMALIZED_DATA_VERSION"),
        "sourceTabs": len(SOURCE_TABS),
        "sourceRows": len(indexed),
        "claimRows": len(claims),
        "workRows": len(works),
        "historicalRows": len(historic),
        "comparisonRows": len(reconcile),
        "reviewFlags": sum(r[6] in ("OPEN", "IN_REVIEW") for r in reviews),
        "approvedClaims": sum(r[10] == "APPROVED_WITH_EVIDENCE" for r in claims),
    }
    return valid(result)


CURRENT_SNAPSHOT = ROOT / "data/contractor-bills-current.v1.json"
CURRENT_FIELDS = {"schema", "sourceMode", "revision", "selectedBills", "workLines",
                  "paymentEvidenceRows", "certifiedBills", "legacyOpenReviews"}
CURRENT_COUNTS = ("selectedBills", "workLines", "paymentEvidenceRows", "certifiedBills", "legacyOpenReviews")


def valid_current(payload):
    if set(payload) != CURRENT_FIELDS or payload["schema"] != "jp.contractor-bills-current.v1":
        raise ValueError("CURRENT_PUBLIC_SCHEMA")
    if payload["sourceMode"] not in ("VERIFIED_SNAPSHOT", "MANUAL_AUTHENTICATED_READ"):
        raise ValueError("CURRENT_PUBLIC_MODE")
    if not re.fullmatch(r"V[0-9]{6}", payload["revision"]):
        raise ValueError("CURRENT_PUBLIC_VERSION")
    if any(type(payload[k]) is not int or payload[k] < 0 for k in CURRENT_COUNTS):
        raise ValueError("CURRENT_PUBLIC_COUNT")
    if payload["certifiedBills"] > payload["selectedBills"] or payload["workLines"] < payload["selectedBills"]:
        raise ValueError("CURRENT_PUBLIC_GRAIN")
    return payload


def derive_current(sheets, legacy):
    manifest = {r[0]: r[1] for r in sheets["00_MANIFEST"][1:] if len(r) > 1 and r[0]}
    revision = manifest.get("CURRENT_SELECTION_REVISION")
    if not revision or revision != manifest.get("CONTROL_VERSION"):
        raise ValueError("CURRENT_SELECTION_VERSION")
    bills = populated(sheets["CT_CURRENT_BILLS"], "Assignment key")
    payments = populated(sheets["CT_PAYMENT_EVIDENCE"], "Evidence ID")
    if not bills or any(len(r) < 12 or not all(r[j] for j in (1,2,4,7,8,9,10,11)) for r in bills):
        raise ValueError("CURRENT_BILL_FIELDS")
    if len({(r[1], r[2]) for r in bills}) != len(bills):
        raise ValueError("CURRENT_DUPLICATE_ASSIGNMENT")
    if any(type(r[5]) not in (int, float) or r[5] < 1 or int(r[5]) != r[5]
           or not amount(r[6]).is_finite() or amount(r[6]) <= 0
           or r[9] != "NOT_CERTIFIED" for r in bills):
        raise ValueError("CURRENT_BILL_VALUE_OR_CERTIFICATE")
    if any(len(r) < 9 or not all(r[j] for j in (1,2,3,6,7,8))
           or r[6] not in ("RECORDED_NOT_CERTIFIED", "PAYMENT_ONLY_NO_BILL_MATCH")
           or not amount(r[4]).is_finite() or amount(r[4]) <= 0 for r in payments):
        raise ValueError("CURRENT_PAYMENT_FIELDS")
    if len({(r[1],r[2],r[3]) for r in payments}) != len(payments):
        raise ValueError("CURRENT_PAYMENT_DUPLICATE")
    detail = populated([row[10:19] for row in sheets["CT_PAYMENT_EVIDENCE"]], "Detail ID")
    totals = {r[0]: Decimal("0") for r in payments}
    counts = {r[0]: 0 for r in payments}
    if len(detail) != int(manifest.get("CURRENT_PAYMENT_DETAIL", -1)):
        raise ValueError("PAYMENT_DETAIL_COUNT")
    for row in detail:
        if len(row) < 9 or row[1] not in totals or not row[2] or not row[6] or row[7] != "RECORDED_NOT_CERTIFIED" or not amount(row[4]).is_finite() or amount(row[4]) <= 0:
            raise ValueError("PAYMENT_DETAIL_FIELDS")
        totals[row[1]] += amount(row[4])
        counts[row[1]] += 1
    if any(not counts[r[0]] or totals[r[0]].quantize(Decimal("0.01")) != amount(r[4]).quantize(Decimal("0.01")) for r in payments):
        raise ValueError("PAYMENT_DETAIL_SUM")
    # The two intra-workbook selections must reconcile to their actual source formulas.
    # External native workbooks are dated, owner-read source snapshots in the master,
    # never claimed to be a separately authenticated read or a certified balance.
    by_id = {r[0]:r for r in bills}
    source = sheets["current_measurement_source"]
    if len(source) != 18 or len(source[17]) < 9:
        raise ValueError("CURRENT_BASANTA_RANGE")
    if (amount(by_id["CTB-001"][6]).quantize(Decimal("0.01")) !=
            amount(sheets["Hari_Chaudhari"][1][1]).quantize(Decimal("0.01"))
        or amount(by_id["CTB-002"][6]).quantize(Decimal("0.01")) !=
            amount(source[17][8]).quantize(Decimal("0.01"))
        or by_id["CTB-001"][5] != legacy["workRows"]
        or by_id["CTB-002"][5] != 8):
        raise ValueError("CURRENT_SOURCE_AMOUNT")
    if int(manifest.get("CURRENT_SELECTED_BILLS", -1)) != len(bills) or int(manifest.get("CURRENT_PAYMENT_EVIDENCE", -1)) != len(payments):
        raise ValueError("CURRENT_MANIFEST_COUNTS")
    return valid_current({
        "schema": "jp.contractor-bills-current.v1",
        "sourceMode": "MANUAL_AUTHENTICATED_READ",
        "revision": revision,
        "selectedBills": len(bills),
        "workLines": sum(int(r[5]) for r in bills),
        "paymentEvidenceRows": len(payments),
        "certifiedBills": 0,
        "legacyOpenReviews": legacy["reviewFlags"],
    })


LIVE_TITLE = "JP Cost Estimation — Bills — Contractors — LIVE"


def select_unique_source(payload):
    """Accept exactly one non-trashed source with the governed LIVE title."""
    files = payload.get("files", [])
    if payload.get("nextPageToken") or len(files) != 1:
        raise ValueError("SOURCE_DISCOVERY_NONUNIQUE")
    entry = files[0]
    source_id = entry.get("id", "")
    if (entry.get("name") != LIVE_TITLE or
            entry.get("mimeType") != "application/vnd.google-apps.spreadsheet" or
            entry.get("trashed") is True or
            not re.fullmatch(r"[A-Za-z0-9_-]{20,}", source_id)):
        raise ValueError("SOURCE_DISCOVERY_MISMATCH")
    return source_id


def discover_source_id():
    """Use the existing Google publishing identity; no public Sheet ID or new secret."""
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    creds, _ = google.auth.default(scopes=[
        "https://www.googleapis.com/auth/drive.metadata.readonly",
        "https://www.googleapis.com/auth/spreadsheets.readonly",
    ])
    # Escape the exact known name using Drive's query grammar.
    name = LIVE_TITLE.replace("\\", "\\\\").replace("'", "\\'")
    query = (f"name = '{name}' and mimeType = "
             "'application/vnd.google-apps.spreadsheet' and trashed = false")
    reply = AuthorizedSession(creds).get(
        "https://www.googleapis.com/drive/v3/files",
        params={"q": query, "pageSize": 100,
                "fields": "nextPageToken,files(id,name,mimeType,trashed)"},
        timeout=30,
    )
    if not reply.ok:
        raise RuntimeError("SOURCE_DISCOVERY_PERMISSION")
    return select_unique_source(reply.json())


PACKAGE_SNAPSHOT = ROOT / "data/contractor-packages-status.v1.json"
PACKAGE_KEYS = ("packages", "registeredIdentities", "selectedPricedSources",
                "partitionBaselines", "intakeHolds", "codeLinks")

def valid_packages(data):
    if set(data) != {"schema", "sourceMode", "revision", *PACKAGE_KEYS} or data["schema"] != "jp.contractor-packages-status.v1":
        raise ValueError("PACKAGE_PUBLIC_SCHEMA")
    if data["sourceMode"] not in ("VERIFIED_SNAPSHOT", "MANUAL_AUTHENTICATED_READ") or not re.fullmatch(r"V[0-9]{6}", data["revision"]):
        raise ValueError("PACKAGE_PUBLIC_REVISION")
    if any(type(data[k]) is not int or data[k] < 0 for k in PACKAGE_KEYS):
        raise ValueError("PACKAGE_COUNTS")
    if data["packages"] != sum(data[k] for k in ("selectedPricedSources", "partitionBaselines", "intakeHolds")) or data["codeLinks"] != data["packages"] or data["registeredIdentities"] > data["packages"]:
        raise ValueError("PACKAGE_GRAIN")
    return data

def derive_packages(sheets):
    manifest = {row[0]: row[1] for row in sheets["00_MANIFEST"][1:] if len(row)>1 and row[0]}
    rows = populated(sheets["CT_CONTRACTOR_PACKAGES"], "Package key")
    states = {"PARTITION_BASELINE", "SELECTED_PRICED_SOURCE", "INTAKE_HOLD", "PAYMENT_ONLY_HOLD", "IDENTITY_HOLD"}
    if len(rows) != int(manifest.get("CONTRACTOR_PACKAGES", -1)):
        raise ValueError("PACKAGE_MANIFEST_COUNT")
    if any(len(row)!=10 or not all(row) or row[7] not in states or row[9]!="NOT_CERTIFIED" for row in rows):
        raise ValueError("PACKAGE_FIELDS")
    registered = [row[2] for row in rows if re.fullmatch(r"PERS-\d{6}",row[2])]
    if len(registered) != len(set(registered)) or any(row[2]!="UNRESOLVED" and not re.fullmatch(r"PERS-\d{6}",row[2]) for row in rows):
        raise ValueError("PACKAGE_IDENTITY")
    return valid_packages({
        "schema":"jp.contractor-packages-status.v1", "sourceMode":"MANUAL_AUTHENTICATED_READ",
        "revision":manifest.get("CONTRACTOR_PACKAGE_REVISION"),
        "packages":len(rows), "registeredIdentities":len(registered),
        "selectedPricedSources":sum(row[7]=="SELECTED_PRICED_SOURCE" for row in rows),
        "partitionBaselines":sum(row[7]=="PARTITION_BASELINE" for row in rows),
        "intakeHolds":sum(row[7].endswith("_HOLD") for row in rows),
        "codeLinks":sum(bool(row[6]) for row in rows)
    })


def read_live(source_id):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{source_id}/values:batchGet"
    params = [("ranges", f"'{name}'!{bounds}") for name, bounds in READ_RANGES.items()]
    params.append(("valueRenderOption", "UNFORMATTED_VALUE"))
    session = AuthorizedSession(credentials)
    reply = session.get(url, params=params, timeout=30)
    if not reply.ok:
        raise RuntimeError("SHEETS_READ_UNAVAILABLE")
    values = reply.json().get("valueRanges", [])
    if len(values) != len(READ_RANGES):
        raise ValueError("SOURCE_TAB_COUNT")
    result = {name: v.get("values", []) for name, v in zip(READ_RANGES, values)}
    manifest = {r[0]: r[1] for r in result["00_MANIFEST"][1:] if len(r) > 1 and r[0]}
    tab = manifest.get("PROVISIONAL_MEASUREMENT_TAB")
    if not isinstance(tab, str) or not tab or tab in READ_RANGES:
        raise ValueError("CURRENT_MEASUREMENT_TAB")
    escaped = tab.replace("'", "''")
    source_reply = session.get(url, params=[("ranges", f"'{escaped}'!A9:K26"),
                                            ("valueRenderOption", "UNFORMATTED_VALUE")], timeout=30)
    if not source_reply.ok:
        raise RuntimeError("CURRENT_MEASUREMENT_READ")
    source_values = source_reply.json().get("valueRanges", [])
    if len(source_values) != 1:
        raise ValueError("CURRENT_MEASUREMENT_RANGE")
    result["current_measurement_source"] = source_values[0].get("values", [])
    return result


def self_test():
    packages = valid_packages(json.loads(PACKAGE_SNAPSHOT.read_text()))
    if packages['sourceMode'] != 'VERIFIED_SNAPSHOT' or packages['revision'] != 'V000010':
        raise ValueError('PACKAGE_STATIC_REVISION')
    sample = json.loads(SNAPSHOT.read_text())
    valid(sample)
    current = valid_current(json.loads(CURRENT_SNAPSHOT.read_text()))
    if current['sourceMode'] != 'VERIFIED_SNAPSHOT' or current['revision'] != 'V000009':
        raise ValueError('CURRENT_STATIC_VERSION')
    if [current[k] for k in CURRENT_COUNTS] != [4, 182, 6, 0, 10]:
        raise ValueError('CURRENT_STATIC_COUNTS')
    if sample["sourceMode"] != "VERIFIED_SNAPSHOT":
        raise ValueError("UNSAFE_STATIC_SOURCE")
    if sample["revision"] != "V000002" or sample["normalizedDataRevision"] != "V000001":
        raise ValueError("STATIC_VERSION")
    expected = dict(sourceTabs=6, sourceRows=80, claimRows=2, workRows=33,
                    historicalRows=34, comparisonRows=5, reviewFlags=16, approvedClaims=0)
    if any(sample.get(key) != value for key, value in expected.items()):
        raise ValueError("STATIC_COUNTS")
    valid_source = {"files": [{"id": "Aa0Bc1De2Fg3Hi4Jk5Lm6No7Pq8Rs9Tu",
                               "name": LIVE_TITLE,
                               "mimeType": "application/vnd.google-apps.spreadsheet",
                               "trashed": False}]}
    if select_unique_source(valid_source) != valid_source["files"][0]["id"]:
        raise ValueError("SOURCE_DISCOVERY_TEST")
    for invalid_source in ({}, {"files": []}, {"files": valid_source["files"] * 2},
                           {"files": valid_source["files"], "nextPageToken": "more"},
                           {"files": [dict(valid_source["files"][0], name="Wrong source")]}):
        try:
            select_unique_source(invalid_source)
        except ValueError:
            continue
        raise ValueError("SOURCE_DISCOVERY_FAILCLOSED_TEST")
    for malformed in (dict(sample, privatePaymentId="PRIVATE"), dict(sample, reviewFlags=True),
                      dict(sample, sourceRows=0)):
        try:
            valid(malformed)
        except ValueError:
            pass
        else:
            raise ValueError("TEST_EXPECTED_FAILURE")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    self_test()
    if args.check:
        valid(json.loads(SNAPSHOT.read_text()))
    if args.output:
        source_id = os.environ.get("JP_CONTRACTOR_BILLS_SHEET_ID", "").strip()
        if source_id:
            if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", source_id):
                raise ValueError("SOURCE_CONFIGURATION")
        else:
            source_id = discover_source_id()
        sheets = read_live(source_id)
        data = derive(sheets)
        current = derive_current(sheets, data)
        packages = derive_packages(sheets)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        args.output.with_name("contractor-bills-current.v1.json").write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        args.output.with_name("contractor-packages-status.v1.json").write_text(json.dumps(packages, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print provider URLs, spreadsheet IDs, private rows or financial amounts.
        print(f"Contractor Bills validation failed ({type(exc).__name__}).", file=sys.stderr)
        sys.exit(1)
