# Measurement Control Tower

JP-MEAS-NORM-01 applies to the existing Estimating & BOQ measurement workstreams. JP-RESUME-01 requires a fresh read of the A7 governance register, source owners, checkpoint and publication evidence at each continuation.

Use the live Measurement Control Protocol for private source locations, revisions and engineering restrictions. Existing reinforcement and concrete workbooks retain their separate calculation authorities. The Measurement Master integrates facts and retains compatibility with its project views. Trade intake uses existing catalog and work-method identities. Historical rates and field records remain evidence until scope, unit, owner and acceptance are verified.

## Calculation and release

- Project and level identify the scope. A member or measured surface links its geometry and deductions to a scenario and an exact source revision. A quantity fact identifies one member or surface, scenario, measure and revision.
- Use `python3 scripts/trade_measurement.py inputs.json facts.json` for verified trade geometry. Input rows carry the module, project, level, member, scenario, measure and source identities, the selected geometry basis and its named millimetre dimensions, reviewed deductions and drawing or field basis. Gross, deducted and net values preserve decimal precision. All results carry HOLD pending the owning release gate.
- Use `python3 scripts/pcc_measurement_projection.py readback.json projection.json` for the PCC member bridge. The input contains the exact workbook revision, the sourced free-side projection and keyed tables from the existing workbook. The runner independently reproduces the footprint, applicable full-bed and per-scenario material calculations, preserving recorded precision and source-cell references. Keep lower, upper and full-bed scenarios separate.
- Use `python3 scripts/render_pcc_measurement.py projection.json project-names.json destination` in the authorized runtime with ReportLab to reproduce the vector review reports. The renderer uses reviewed relative grid stations and member dimensions from the projection.
- Engineers and project owners release quantities and approve overlaps, units and the BOQ work-item and rate crosswalk. Procurement, contractor claims and certified client billing remain independently controlled.

## Publication

The existing research Pages workflow stages the canonical `quantity-workbooks.html` from the approved display rows. Its source receipt identifies the checkpoint, read time, source mode, byte-independent display-row digest and build commit. An AI-read snapshot remains dated evidence when the publishing identity cannot read the Measurement Master. `measurements-boq.html` sends old links to the archived measurement section. Direct working-source IDs and historical nested project pages stay out of the new measurement projection. Use authenticated Drive search to reach the working sources.

Run `python3 scripts/test_source_only_portal.py` for the site fixture, privacy checks and calculation checks. Verify the source receipt, archive redirect and Memory Wall on the served site independently of Actions completion.

## Indexed quantity review

Use `python3 scripts/render_measurement_review.py reviews.private.json output` with the existing authorized runtime. The private input supplies each project's reviewed relative grid, revision, figure titles, basis, member marks, shape, source witness and five material values. For RCC, `material_quantities` applies the selected source mix coefficients to the owner volume and expresses cement in 50 kg bags. Preserve the Sheet's trial water basis and the HOLD state. PCC figures use the existing PCC fact projection and its separate allowance and water basis.

Use one clickable grid index for each project. Place quantities on detail figures where drawings would become crowded. Keep eccentric offsets and unverified intersections visible as unresolved scope. Check all PDF values against the keyed facts, verify vector paths and selectable units, and derive figure images from the same PDF pages. Keep drawings and private workbooks in the original Drive custody. The public coverage table uses aggregate project counts and records a separate dated coverage digest.

## Portfolio estimating issues

The normalized tabs in the original specialist workbooks keep project, member, scenario and source keys and link to the existing owner calculation. Record changes in the native version-history tab and retain Drive copies before and after a material change. Join the scope and quantity tabs in the Measurement Master by issue row key. A registered project with pending source measurements receives a scope sheet.

Use `python3 scripts/render_portfolio_measurement.py issue.private.json out` with ReportLab and Liberation fonts. The issue object carries `revision`, `file_revision`, `date` and `projects`. A project carries `id`, `name`, an optional measured `grid`, and distinct `concrete` and `bbs` figures. Each figure has a `ref`, `title`, `basis` and `rows`. Each row has a `mark`, optional `part`, five `values`, and optional grid marks or footprint dimensions. Concrete values record volume, 50 kg cement bags, sand, aggregate and total mixing water. Reinforcement values record diameter, pieces, length per piece, run and theoretical mass. Use JSON null for pending quantities.

Read concrete coefficients from the owner mix coefficient table with `portfolio_measurement.nominal_coefficients`. The separate ratio-input block is an input to the owner calculation. Use the actual design mix where available and carry unresolved material fields independently of measured geometry. Keep project assumptions and evidence in the companion Drive register. Publish the issue's aggregate coverage in Pages alongside the separate approved display snapshot.
