// Workforce payroll normalization — candidate only, not a live database or release.
// Generic schema and synthetic tests only. Do not commit real records, source IDs,
// names, wages, contacts, authorization references, or payment history.
// Source ownership: A7 identities; operational attendance from Site Operations;
// restricted evidence from Field & Desk; planned allocations from Scheduling;
// earnings, transfers, settlements and reconciliation from Estimating & BOQ.
// Keep locked baseline rules and human-editable source workbooks unchanged.
// Employment intervals are half-open [start,end). Amounts use nonnegative exact
// decimal or rational strings. Original source formula and full provenance remain
// private. Distinct source-cell components need distinct canonical event keys;
// aliases are mapped before admission, not deduplicated by person/date/amount.
// Do not admit ambiguous identities or rates. Contractor and supplier accounts
// remain outside this payroll validator. Corrections/reversals, wage-rate matching,
// overtime calculation, salary periods, cross-company allocations, and opening
// balances require additional owner-approved contracts before production use.
// This candidate only validates a small normalized subset; it does not calculate
// payable balances or replace the existing ledgers. No publication or live reads.
// Run locally: node --input-type=module -e "import {selfTest} from './scripts/workforce-payroll-validation.mjs'; console.log(selfTest())"

export function validatePayroll(input) {
  // Candidate pre-admission checks. Never log records or private identifiers.
  const issues = [];
  const issue = code => issues.push(code);
  const list = key => Array.isArray(input[key]) ? input[key] : (issue("MISSING_TABLE_"+key), []);
  const ids = (rows, key) => {
    const seen = new Set();
    for (const row of rows) {
      const v = row[key];
      if (typeof v !== "string" || !v.trim()) issue("MISSING_KEY_"+key);
      else if (seen.has(v)) issue("DUPLICATE_KEY_"+key);
      else seen.add(v);
    }
    return seen;
  };
  const rational = value => {
    if (typeof value !== "string" || !/^\d+(?:\/[1-9]\d*|\.\d+)?$/.test(value)) return null;
    if (value.includes("/")) { const [n,d] = value.split("/"); return [BigInt(n),BigInt(d)]; }
    const [a,b=""] = value.split("."); return [BigInt(a+b),10n**BigInt(b.length)];
  };
  const add = (a,b) => [a[0]*b[1]+b[0]*a[1],a[1]*b[1]];
  const greater = (a,b) => a[0]*b[1]>b[0]*a[1];
  const date = x => typeof x==="string" && /^\d{4}-\d{2}-\d{2}$/.test(x) && !isNaN(Date.parse(x)) && new Date(x).toISOString().slice(0,10)===x;
  const people = ids(list("people"),"person_id");
  const orgs = ids(list("organizations"),"org_id");
  const projects = ids(list("projects"),"project_id");
  const employment = list("employment");
  const employmentIds = ids(employment,"employment_id");
  const employmentById = new Map(employment.map(r=>[r.employment_id,r]));
  for (const e of employment) {
    if(!people.has(e.person_id)||!orgs.has(e.org_id)) issue("EMPLOYMENT_FK");
    if(!date(e.start)|| (e.end!=null&&(!date(e.end)||e.end<=e.start))) issue("EMPLOYMENT_INTERVAL");
    if(!["daily_labour","professional_staff","salaried_employee"].includes(e.kind)) issue("EMPLOYMENT_KIND");
  }
  for (let i=0;i<employment.length;i++) for(let j=i+1;j<employment.length;j++){
    const a=employment[i], b=employment[j];
    if(a.person_id===b.person_id&&a.org_id===b.org_id&&a.kind===b.kind&&a.start<(b.end??"9999-12-31")&&b.start<(a.end??"9999-12-31")) issue("EMPLOYMENT_OVERLAP");
  }
  const earnings=list("earnings"), transfers=list("transfers"), allocations=list("allocations");
  const earningIds=ids(earnings,"earning_id"), transferIds=ids(transfers,"transfer_id");
  ids(allocations,"allocation_id");
  const earningById=new Map(earnings.map(r=>[r.earning_id,r]));
  const transferById=new Map(transfers.map(r=>[r.transfer_id,r]));
  const sourceKeys=new Set();
  for(const row of [...earnings,...transfers]){
    if(typeof row.source_event_key!=="string"||!row.source_event_key.trim()) issue("SOURCE_KEY_REQUIRED");
    else if(sourceKeys.has(row.source_event_key)) issue("DUPLICATE_SOURCE_EVENT");
    else sourceKeys.add(row.source_event_key);
    if(!people.has(row.person_id)||!orgs.has(row.org_id)) issue("EVENT_FK");
    if(row.project_id!=null&&!projects.has(row.project_id)) issue("PROJECT_FK");
    if(!date(row.date)) issue("EVENT_DATE");
    const amount=rational(row.amount);
    if(!amount||amount[0]<=0n) issue("INVALID_AMOUNT");
    if(typeof row.currency!=="string"||!/^[A-Z]{3}$/.test(row.currency)) issue("INVALID_CURRENCY");
  }
  for(const e of earnings){
    if(!employmentIds.has(e.employment_id)) {issue("EARNING_EMPLOYMENT_FK");continue;}
    const emp=employmentById.get(e.employment_id);
    if(emp.person_id!==e.person_id||emp.org_id!==e.org_id||e.date<emp.start||(emp.end!=null&&e.date>=emp.end)) issue("EARNING_EMPLOYMENT_MISMATCH");
    if(!["base","overtime","salary","approved_allowance"].includes(e.kind)) issue("EARNING_KIND");
  }
  for(const t of transfers){
    if(!["salary","advance","goods","reimbursement","other_cash"].includes(t.kind)) issue("TRANSFER_KIND");
    if(!t.payer_ref||!t.payer_basis) issue("PAYER_PROVENANCE_REQUIRED");
  }
  const usedTransfer=new Map(), usedEarning=new Map();
  for(const a of allocations){
    if(!transferIds.has(a.transfer_id)||!earningIds.has(a.earning_id)){issue("ALLOCATION_FK");continue;}
    const t=transferById.get(a.transfer_id), e=earningById.get(a.earning_id);
    if(!a.authorization_ref||a.status!=="authorized") issue("ALLOCATION_NOT_AUTHORIZED");
    if(t.person_id!==e.person_id||t.org_id!==e.org_id||t.currency!==e.currency) issue("ALLOCATION_SCOPE_MISMATCH");
    if(t.kind==="reimbursement") issue("REIMBURSEMENT_NOT_PAYROLL_SETTLEMENT");
    if(t.kind==="goods"&&a.goods_settlement_authorized!==true) issue("GOODS_SETTLEMENT_NOT_AUTHORIZED");
    const v=rational(a.amount);
    if(!v||v[0]<=0n){issue("INVALID_ALLOCATION_AMOUNT");continue;}
    usedTransfer.set(t.transfer_id,add(usedTransfer.get(t.transfer_id)??[0n,1n],v));
    usedEarning.set(e.earning_id,add(usedEarning.get(e.earning_id)??[0n,1n],v));
  }
  for(const [id,v] of usedTransfer){const max=rational(transferById.get(id).amount);if(max&&greater(v,max))issue("TRANSFER_OVERALLOCATED");}
  for(const [id,v] of usedEarning){const max=rational(earningById.get(id).amount);if(max&&greater(v,max))issue("EARNING_OVERALLOCATED");}
  return {valid:issues.length===0,issues};
}

export function selfTest() {
  const base = () => ({
    people:[{person_id:"SYN-P1"}],organizations:[{org_id:"SYN-O1"}],projects:[{project_id:"SYN-J1"}],
    employment:[{employment_id:"SYN-E1",person_id:"SYN-P1",org_id:"SYN-O1",kind:"daily_labour",start:"2026-01-01",end:null}],
    earnings:[{earning_id:"SYN-W1",employment_id:"SYN-E1",person_id:"SYN-P1",org_id:"SYN-O1",project_id:"SYN-J1",date:"2026-01-02",kind:"base",amount:"1",currency:"NPR",source_event_key:"SYN-S1"}],
    transfers:[{transfer_id:"SYN-T1",person_id:"SYN-P1",org_id:"SYN-O1",date:"2026-01-02",kind:"advance",amount:"1",currency:"NPR",source_event_key:"SYN-S2",payer_ref:"SYN-O1",payer_basis:"synthetic explicit"}],
    allocations:[1,2,3].map(i=>({allocation_id:"SYN-A"+i,transfer_id:"SYN-T1",earning_id:"SYN-W1",amount:"1/3",authorization_ref:"SYN-AUTH",status:"authorized"}))
  });
  const cases=[
    ["exact thirds",null,null],
    ["duplicate source",d=>d.transfers[0].source_event_key=d.earnings[0].source_event_key,"DUPLICATE_SOURCE_EVENT"],
    ["duplicate allocation",d=>d.allocations.push({...d.allocations[0]}),"DUPLICATE_KEY_allocation_id"],
    ["overallocation",d=>d.allocations[0].amount="1/2","TRANSFER_OVERALLOCATED"],
    ["goods authorization",d=>d.transfers[0].kind="goods","GOODS_SETTLEMENT_NOT_AUTHORIZED"],
    ["reimbursement",d=>d.transfers[0].kind="reimbursement","REIMBURSEMENT_NOT_PAYROLL_SETTLEMENT"],
    ["unauthorized allocation",d=>d.allocations[0].status="pending","ALLOCATION_NOT_AUTHORIZED"],
    ["expired employment",d=>d.employment[0].end="2026-01-02","EARNING_EMPLOYMENT_MISMATCH"],
    ["unknown person",d=>d.earnings[0].person_id="SYN-UNKNOWN","EVENT_FK"],
    ["invalid date",d=>d.transfers[0].date="2026-02-31","EVENT_DATE"],
    ["missing payer",d=>delete d.transfers[0].payer_basis,"PAYER_PROVENANCE_REQUIRED"],
    ["employment overlap",d=>d.employment.push({...d.employment[0],employment_id:"SYN-E2"}),"EMPLOYMENT_OVERLAP"]
  ];
  return cases.map(([name,mutate,expected])=>{const d=base();if(mutate)mutate(d);const r=validatePayroll(d);return {name,pass:expected?r.issues.includes(expected):r.valid};});
}
