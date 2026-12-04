# Contractor bills and measured work

The existing Cost Estimation Contractor Bills LIVE workbook is the sole editable financial source. Contractor work measurement is a separate fact family from design BBS, concrete QTO, supplier invoices and payment transactions.

## Intake

- Preserve original field evidence in the restricted project site-records folder in Drive. Use one project-specific measurement tab per contractor/project when new source records require it; retain historical tab IDs and formulas.
- Record source ID, line, diameter, original length and unit, quantity, and review notes. Compute provisional length and nominal weight separately from certified quantities. Use d²/162 kg/m only as nominal theoretical mass.
- Multiple descriptions of the same work are non-additive until reconciled. Missing rates, rate units, measurement dates or approval remain blank, not zero. Keep raw evidence and unresolved differences visible.
- Preserve PRE/POST copies and log the change. Promote only reconciled, evidence-backed claims into the existing CT_* derived registers. Actual disbursements remain separately reconciled against payment proof.

## Publication

The existing research Pages branch contains the aggregate-only `scripts/build_contractor_bills_public.py` and `data/contractor-bills-status.v1.json`. Its manual authenticated read is separate from raw intake; a new provisional project tab does not change approved claims or financial totals. Do not publish client names, contractor names, source photos, private Drive IDs, rates or bill amounts in this public repository. No automatic sync or A7 changes are implied.
