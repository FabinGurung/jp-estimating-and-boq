"""JP-CB-01 / V000001 — shared contractor bill manuscript core.
Run only in an authorized external Python environment, not in Sheets or Docs.
Input is a private, owner-validated JSON export for exactly one assignment.
No network access, payment deduction, certification, or email transmission.
Requires reportlab for PDF output. Python 3.10+.
"""
import argparse
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape
CENT = Decimal("0.01")
def money(value):
    d = Decimal(str(value))
    if not d.is_finite() or d < 0:
        raise ValueError("Non-finite or negative financial value")
    return d
def validate(payload):
    for key in ("contractor", "contractor_key", "project_id", "assignment_id",
                "company", "project", "revision", "source_digest", "issue_status"):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            raise ValueError("Missing source field: " + key)
    digest = payload["source_digest"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Expected SHA-256 source digest")
    if payload["issue_status"] not in ("REVIEW_ONLY", "APPROVED_FOR_ISSUE"):
        raise ValueError("Unrecognized issue status")
    if payload["issue_status"] == "APPROVED_FOR_ISSUE" and not payload.get("approval_reference"):
        raise ValueError("Missing explicit approval reference")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("No admitted bill items")
    ids = set()
    total = Decimal(0)
    for row in items:
        for k in ("work_id", "description", "source_ref", "basis", "status"):
            if not isinstance(row.get(k), str) or not row[k].strip():
                raise ValueError("Missing item field: " + k)
        if row["work_id"] in ids or row["status"] != "ADMITTED":
            raise ValueError("Duplicate or held work item")
        ids.add(row["work_id"])
        amount = money(row["gross_npr"])
        if row["basis"] == "QUANTITY_RATE":
            if not row.get("unit"):
                raise ValueError("Missing unit")
            expected = money(row["quantity"]) * money(row["rate_npr"])
            if abs(expected - amount) > CENT:
                raise ValueError("Quantity-rate mismatch")
        elif row["basis"] != "SOURCE_REPORTED":
            raise ValueError("Unknown calculation basis")
        total += amount
    reported = money(payload["gross_npr"])
    if abs(total - reported) > CENT:
        raise ValueError("Gross source mismatch")
    return total.quantize(CENT, rounding=ROUND_HALF_UP)
def render(payload, output):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    gross = validate(payload)
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = "Times-Roman"
        style.textColor = colors.black
    styles["Title"].fontName = "Times-Bold"
    p = lambda value: Paragraph(escape(str(value)), styles["BodyText"])
    story = [Paragraph("Contractor work bill", styles["Title"]),
             p(payload["company"]), p(payload["project"]),
             p(payload["contractor"]), p("Revision: " + payload["revision"]),
             p("Review only — not a certified payable" if payload["issue_status"] == "REVIEW_ONLY"
               else "Approved for issue — gross measured work"),
             Spacer(1, 12)]
    rows = [["No.", "Description", "Gross NPR"]]
    for i, item in enumerate(payload["items"], 1):
        rows.append([str(i), p(item["description"]),
                     f'{money(item["gross_npr"]):,.2f}'])
    rows.append(["", "Gross bill", f"{gross:,.2f}"])
    table = Table(rows, colWidths=[35, 345, 115], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Times-Roman"),
        ("FONTNAME", (0, 0), (-1, 0), "Times-Bold"),
        ("FONTNAME", (0, -1), (-1, -1), "Times-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (2, 1), (2, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [table, Spacer(1, 10), p("Previous payments, advances and deductions are excluded unless separately certified.")]
    SimpleDocTemplate(str(output), pagesize=A4, leftMargin=45, rightMargin=45,
                      topMargin=45, bottomMargin=45).build(story)
    return gross
def self_test():
    payload = {"contractor":"Test", "contractor_key":"TEST", "project_id":"TEST-P",
               "assignment_id":"TEST-A", "company":"Test", "project":"Test",
               "revision":"V000001", "source_digest":"0"*64, "issue_status":"REVIEW_ONLY",
               "gross_npr":"12.00", "items":[{"work_id":"W1", "description":"Test",
               "source_ref":"test", "basis":"QUANTITY_RATE", "status":"ADMITTED",
               "quantity":"3", "unit":"kg", "rate_npr":"4", "gross_npr":"12"}]}
    assert validate(payload) == Decimal("12.00")
    payload["items"].append(payload["items"][0])
    try:
        validate(payload)
    except ValueError:
        return
    raise AssertionError("Duplicate not rejected")
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("PASS: arithmetic and duplicate guard")
        return
    if not args.input or not args.output:
        parser.error("--input and --output required")
    raw = args.input.read_bytes()
    payload = json.loads(raw, parse_float=Decimal)
    gross = render(payload, args.output)
    print(json.dumps({"gross_npr": str(gross), "input_sha256": hashlib.sha256(raw).hexdigest(),
                      "pdf_sha256": hashlib.sha256(args.output.read_bytes()).hexdigest()}))
if __name__ == "__main__":
    main()
