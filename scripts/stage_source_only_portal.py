#!/usr/bin/env python3
"""Produce only the user-approved working-source portal; preserve historic code in Git."""
import argparse
import html
import json
from pathlib import Path
import re
import shutil
import tempfile
from calculation_studio_theme import EXTRA_CSS, MASCOT, HOME_JS, RATE_JS
from measurement_portal import MEASUREMENT_CSS, coverage_snapshot, memory_rule, projection_receipt, render, search_link, workbook_galleries

ROOT=Path(__file__).resolve().parents[1]
NAV=[('index.html','Home'),('rate-sources.html','Rates'),('projects.html','Project accounts'),
     ('quantity-workbooks.html','Quantity workbooks'),('vendors.html','Vendors'),('contractors.html','Contractors'),('finance.html','Registers'),('memory-posters.html','Memory Wall')]
ESC=html.escape
CSS="""
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f6f7f3;color:#183b31;font:16px/1.5 system-ui,-apple-system,sans-serif}a{color:#146344}header{background:#17382f;color:white;padding:14px max(16px,calc((100vw - 1100px)/2));position:sticky;top:0;z-index:200}header strong{font-size:1.05rem;letter-spacing:.06em}nav{display:flex;gap:6px;overflow-x:auto;white-space:nowrap;margin-top:10px;scrollbar-width:thin}nav a{color:#fff;padding:9px 12px;border-radius:8px;text-decoration:none;font-size:.88rem;font-weight:650}nav a[aria-current=page]{background:#e5e9d8;color:#17382f}main{max-width:1100px;margin:auto;padding:24px 16px 40px;min-width:0}h1{font-size:clamp(1.65rem,4vw,2.4rem);margin:0 0 7px;line-height:1.2}h2{font-size:1.2rem;margin:0 0 10px}.sub{color:#586d61;margin:0 0 18px}.org{margin:20px 0}.project-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,265px),1fr));gap:12px}.project{background:white;border:1px solid #d3ddd5;border-radius:13px;padding:16px;min-width:0}.project h3{margin:0 0 10px;font-size:1.08rem}.source-row{padding:10px 0;border-top:1px solid #e3e9e4;font-size:.9rem}.source-row a{font-weight:650}.source-row strong{display:block;font-variant-numeric:tabular-nums;margin:3px 0}.source-row small{display:block;color:#647568}.caption{font-size:.85rem;color:#607166}.footer{margin-top:18px;border-top:1px solid #d4ddd4;padding-top:14px;font-size:.85rem}button,a{touch-action:manipulation}a:focus-visible,button:focus-visible{outline:3px solid #558f75;outline-offset:3px}
@media(max-width:600px){header{position:static;padding:12px 14px}main{padding:20px 12px}nav{gap:3px}nav a{padding:8px 10px}}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""
PROJECTS_JS=r"""
(() => {
 const root=document.getElementById('projectDirectory');
 if(!root)return;
 const add=(tag,p,t,c)=>{const e=document.createElement(tag);if(t)e.textContent=t;if(c)e.className=c;p.append(e);return e;};
 const npr=new Intl.NumberFormat('en-IN',{style:'currency',currency:'NPR',minimumFractionDigits:0,maximumFractionDigits:2});
 const labels={'Fabin Gurung payments':'finance-4','Krishna Kumar Gupta payments':'finance-5','Vendor Bills':'finance-3','Contractor Bills':'finance-2'};
 Promise.all(['data/estimating-project-directory.json','data/estimating-workbook-links.json'].map(url=>fetch(url,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}))).then(([data,links])=>{
  if(data.schema!=='jp.estimating.project-directory.v1'||!Array.isArray(data.groups))throw Error();
  const urls=new Map(links.groups.flatMap(g=>g.cards.map(c=>[c.key,c.url])));
  root.replaceChildren();
  add('p',root,'Source read: '+new Date(data.readAtUtc).toLocaleString('en-GB',{timeZone:'Asia/Kathmandu'})+' NPT','caption');
  for(const group of data.groups){
   if(!group.projects.length)continue;
   const section=add('section',root,null,'org');add('h2',section,group.organization);
   const grid=add('div',section,null,'project-grid');
   for(const p of group.projects){
    if(!p.sources.length)continue;
    const card=add('details',grid,null,'project');const summary=add('summary',card,p.name+' · '+p.sources.length+' source summaries');summary.style.fontWeight='700';summary.style.cursor='pointer';
    for(const src of p.sources){
     const row=add('div',card,null,'source-row');
     const link=add('a',row,src.source);link.href=urls.get(labels[src.source]);link.target='_blank';link.rel='noopener noreferrer';
     if(src.detail?.metrics){for(const [label,value] of Object.entries(src.detail.metrics)){if(typeof value==='number'&&Number.isFinite(value))add('p',row,label+': '+(/NPR|QR/.test(label)?npr.format(value):new Intl.NumberFormat('en-IN',{maximumFractionDigits:4}).format(value)));}}else if(typeof src.detail?.recordedNpr==='number'&&Number.isFinite(src.detail.recordedNpr))add('strong',row,npr.format(src.detail.recordedNpr));if(src.detail?.range)add('small',row,'Source: '+src.detail.range);
     if(src.detail?.state)add('small',row,src.detail.state);
    }
   }
  }
 }).catch(()=>{root.textContent='Project source directory unavailable. Open the original working registers.';});
})();
"""
def read(path):
    return json.loads(path.read_text(encoding='utf-8'))
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def cabinet_navigation():
    """Render only the reviewed, non-sensitive block read from the native Memory Palace."""
    data=read(ROOT/'data/estimation-cabinet-public.v1.json')
    assert set(data)=={'schema','reviewed_date','title','intro','sections','notice'}
    assert data['schema']=='jp.estimation.cabinet.public.v1'
    assert re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', data['reviewed_date'])
    assert len(data['sections'])==6
    # No source IDs, direct private URLs, account identifiers, financial or worker specifics.
    assert not re.search(r'https?://|@|[A-Za-z0-9_-]{28,}', json.dumps(data, ensure_ascii=False))
    cards=[]
    for item in data['sections']:
        assert set(item)=={'title','description','search'}
        assert all(isinstance(v,str) and v.strip() for v in item.values())
        cards.append(f'<article class="project"><h3>{ESC(item["title"])}</h3><p>{ESC(item["description"])}</p><p>{search_link(item["search"], "Find in Google Drive")}</p></article>')
    return (f'<section class="section-card" id="drive-cabinet"><h2>{ESC(data["title"])}</h2>'
            f'<p>{ESC(data["intro"])}</p><div class="project-grid">{"".join(cards)}</div>'
            f'<p>{ESC(data["notice"])}</p><p class="caption">Reviewed native Memory Palace projection: {ESC(data["reviewed_date"])}</p></section>')

def page(path,title,subtitle,body):
    nav=''.join(f'<a href="{u}"'+(' aria-current="page"' if u==path else '')+f'>{ESC(label)}</a>' for u,label in NAV)
    measurement = path == 'quantity-workbooks.html'
    body_class = ' class="measurement-route"' if measurement else ''
    footer = (search_link('JP Estimating and BOQ Source Index', 'Find the Source Index in Drive') if measurement else
              search_link('JP Estimating and BOQ Source Index', 'Source Index in Drive')+' · <a href="memory-posters.html#drive-cabinet">Drive cabinet and resume</a>')
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{ESC(title)} | JP Cost &amp; Quantity Studio</title><link rel="stylesheet" href="portal.css"><script defer src="portal-carousels.js"></script><script defer src="portal-projects.js"></script><script defer src="portal-directory.js?v=20261228-m04"></script><script defer src="portal-rate-evidence.js"></script></head><body{body_class}><header><div class="brand-line"><span class="brand-mark" aria-hidden="true">Σ</span><strong>JP COST &amp; QUANTITY STUDIO</strong><button type="button" class="motion-toggle" aria-pressed="false">Pause mascot</button></div><nav aria-label="Main navigation">{nav}</nav></header><main><h1>{ESC(title)}</h1><p class="sub">{ESC(subtitle)}</p>{body}<p class="footer">{footer}</p></main>{MASCOT}</body></html>'
def redirect(target, label):
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta http-equiv="refresh" content="0;url={target}"><link rel="canonical" href="{target}">'
            f'<title>{label}</title></head><body><a href="{target}">{label}</a></body></html>')


def stage(site):
    directory=read(site/'data/estimating-workbook-links.json')
    quantity=read(site/'data/quantity-workbook-links.json')
    project=read(site/'data/estimating-project-directory.json')
    receipt=read(site/'data/estimating-source-receipt.json')
    groups=directory['groups']+quantity['groups']
    assert [len(g['cards']) for g in groups]==[7,4,21,7,7,2]
    cards=[c for g in groups for c in g['cards']]
    assert len({c['key'] for c in cards})==48 and len({c['url'] for c in cards})==48
    assert all(re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]{20,160}/edit',c['url']) for c in cards)
    assert all(set(c)=={'key','title','detail','url'} for c in cards)
    assert all(re.fullmatch(r'W(?:0[1-9]|1[0-9]|2[01])',c['title']) for c in groups[2]['cards'])
    statuses={r['item']:r['sourceRead'] for r in receipt['reinforcement']}
    for c in groups[3]['cards']:
        item=c['title'].replace(' BBS','')
        flag=statuses.get(item) if item!='Shear Wall' else statuses.get('Shear wall')
        c['detail']='Source read verified; engineering approval separate' if flag is True else 'Registered original; source read not confirmed'
        if c['key'] == 'bbs-water-tank':
            c['detail'] += '; preliminary only, no purchase release'
        if c['key'] in ('bbs-footing','bbs-column'):
            c['detail'] += '; open workbook for procurement readiness'
    def select(key,title,cards):
        return {'key':key,'title':title,'cards':cards}
    core=groups[0]['cards']
    rates=select('rates','Rate workbooks',core[:2])
    finance=select('finance','Payments and bills',core[2:])
    variants={'home':[groups[0]],'rates':[rates],'registers':[finance],
              'quantity':workbook_galleries(*groups[3:5])}
    oldjs=(ROOT/'estimating-workbook-carousels.js').read_text()
    js=oldjs.replace("const expected = [['core',8],['wages',4],['workforce',21]];",
      "const expected = JSON.parse(root.dataset.expected);")
    js=js.replace("data.groups.length!==3","data.groups.length!==expected.length")
    js=js.replace("fetch('data/estimating-workbook-links.json',{cache:'no-store'})","fetch(root.dataset.json,{cache:'no-store'})")
    # All workbook groups use the established cylindrical arc.
    assert 'root.dataset.json' in js and 'root.dataset.expected' in js
    def gallery(key):
        expected=json.dumps([[g['key'],len(g['cards'])] for g in variants[key]],separators=(',',':'))
        return f'<section id="registeredWorkbookLinks"><div id="approvedWorkbookGalleries" data-json="data/{key}-links.json" data-expected="{ESC(expected,quote=True)}"><p data-workbook-loading>Loading working Google Sheets…</p></div></section>'
    hero = '<section class="studio-hero" aria-label="Calculation studio"><div class="math-grid"></div><h2>Measure. Calculate. Verify.</h2><div class="equation">Σ (quantity × rate) = cost<br>Steel mass (kg) ≈ L × d² / 162<br><small>L in metres · d in millimetres</small></div></section>'

    def business_page(kind):
        data=read(site/f'data/{kind}-directory.json')
        assert data['schema']=='jp.business-directory.v1' and data['kind']==kind and data['source']=='AUTHENTICATED_SHEET_READ'
        def link_ok(url):
            return re.fullmatch(r'https://docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]{20,160}/edit(?:#gid=\d+)?',url)
        assert link_ok(data['registerUrl'])
        records=data['records']
        assert records and all(set(r)==({'name','url'} if kind=='vendors' else {'name','project','url'}) and link_ok(r['url']) for r in records)
        items=[]
        for r in records:
            project=f'<p class="caption">{ESC(r["project"])}</p>' if 'project' in r else ''
            items.append(f'<article class="project"><h3>{ESC(r["name"])}</h3>{project}<a href="{ESC(r["url"],quote=True)}" target="_blank" rel="noopener noreferrer">Open original worksheet ↗</a></article>')
        return f'<section class="section-card"><p><a href="{ESC(data["registerUrl"],quote=True)}" target="_blank" rel="noopener noreferrer">Open LIVE working register ↗</a></p><p class="caption">{len(records)} source entries · read {ESC(data["readAtUtc"][:10])} · original Google Sheet permissions apply</p><div class="project-grid">{"".join(items)}</div></section>'
    # Contractor package status contains aggregate counts only; use the existing
    # access-controlled register to resolve each private contractor's three sources.
    pkg = read(site/'data/contractor-packages-status.v1.json')
    assert pkg['schema']=='jp.contractor-packages-status.v1'
    assert pkg['sourceMode'] in ('VERIFIED_SNAPSHOT','MANUAL_AUTHENTICATED_READ')
    assert re.fullmatch(r'V[0-9]{6}',pkg['revision'])
    for k in ('packages','registeredIdentities','selectedPricedSources','partitionBaselines','intakeHolds','codeLinks'):
        assert type(pkg[k]) is int and pkg[k]>=0
    assert pkg['packages']==pkg['selectedPricedSources']+pkg['partitionBaselines']+pkg['intakeHolds']
    assert pkg['codeLinks']==pkg['packages']
    assert pkg['registeredIdentities']<=pkg['packages']
    cb = read(site/'data/contractor-bills-current.v1.json')
    assert cb['schema']=='jp.contractor-bills-current.v1'
    assert cb['sourceMode'] in ('VERIFIED_SNAPSHOT','MANUAL_AUTHENTICATED_READ')
    for k in ('selectedBills','workLines','paymentEvidenceRows','certifiedBills','legacyOpenReviews'):
        assert type(cb[k]) is int and cb[k]>=0
    package_mode = 'Authenticated master-index read' if pkg['sourceMode']=='MANUAL_AUTHENTICATED_READ' else 'Verified dated snapshot'
    contractor_rule = (
        '<section class="section-card" id="contractor-bills-intake"><p class="caption">JP-CB-01 · '
        + ESC(pkg['revision']) + ' · ' + package_mode + '</p><h2>One contractor, three source documents</h2>'
        + '<p>Estimation owns contractor work measurements, rates and bills. A7 governs identities, source ownership and revision preflight. The private master register is a routing and reconciliation index.</p>'
        + '<div class="project-grid"><article class="project"><h3>Google Sheet</h3><p>Editable measurements, rates, bill items and separate payment evidence. One selected basis per project assignment.</p></article>'
        + '<article class="project"><h3>Methods Google Doc</h3><p>Scope, evidence, assumptions, review decisions and handover.</p></article>'
        + '<article class="project"><h3>Executable-source Google Doc</h3><p>Readable code is source, not a native Python runtime. An authorized external runner must fetch the approved revision, verify the fingerprint and validate the workbook adapter before execution.</p></article>'
        + '<article class="project"><h3>Client PDF and Pages</h3><p>Derive one monochrome manuscript per project from admitted rows. Public Pages link to the restricted source navigator; no private contractor names, amounts or document identifiers are exposed in the package projection.</p></article></div>'
        + f'<p><strong>{pkg["packages"]}</strong> private packages · {pkg["registeredIdentities"]} registered identities · {pkg["selectedPricedSources"]} established selected sources · {pkg["partitionBaselines"]} partition baseline · {pkg["intakeHolds"]} intake/payment/identity holds · {pkg["codeLinks"]} indexed code links.</p>'
        + f'<p class="caption">Financial selection {ESC(cb["revision"])}: {cb["selectedBills"]} selected bills, {cb["workLines"]} source lines, {cb["paymentEvidenceRows"]} payment evidence summaries, {cb["certifiedBills"]} certified bills, {cb["legacyOpenReviews"]} unresolved legacy reviews. Package partition does not change bill amounts or certify payment. Live per-owner Doc-to-runner binding is not yet certified.</p>'
        + '<p><a href="contractors.html">Contractor workspace ↗</a> · <a href="https://drive.google.com/drive/u/0/search?q=JP-CB-01%20Contractor%20Source%20Authority%20and%20Handover" target="_blank" rel="noopener noreferrer">Find the private rule and handovers ↗</a></p></section>'
    )
    # KKG person/work navigation: the Sheet URL comes from the approved live Source Index.
    # Private Docs are resolved in the signed-in Drive account, never by private IDs in Git.
    kkg_sheet = next(c['url'] for c in cards if c['key']=='finance-5')
    kkg_navigation = (
        '<section class="section-card" id="kkg-project-payments"><h2>Krishna Kumar Gupta — Project payments</h2>'
        '<p>Rohini Engineering and Builders · Payer-wide payments across all projects. Current captured evidence covers two selected channels; current register coverage is limited to its existing project entries.</p>'
        '<p><a href="https://drive.google.com/drive/u/0/search?q=00%20READ%20FIRST%20Krishna%20Kumar%20Gupta%20Project%20Payments" target="_blank" rel="noopener noreferrer">Start here — all four direct working links ↗</a></p>'
        '<div class="project-grid">'
        '<article class="project"><h3>01 Extract</h3><p>Run the Google Colab notebook to capture Discord messages and attachments.</p><a href="https://drive.google.com/drive/u/0/search?q=KKG_DISCORD_FINANCE_INTAKE_LIVE.ipynb" target="_blank" rel="noopener noreferrer">Find extraction notebook ↗</a></article>'
        '<article class="project"><h3>02 Review — individual channel Docs</h3><p>Open each captured channel, use its linked thread contents and add review remarks. Owner verification required before preparing the clean statement.</p><a href="https://drive.google.com/drive/u/0/search?q=00%20READ%20FIRST%20Krishna%20Kumar%20Gupta%20Project%20Payments" target="_blank" rel="noopener noreferrer">Open private review navigator ↗</a></article>'
        '<article class="project"><h3>03 Prepare — Google Doc 2</h3><p>On hold until the owner verifies channel evidence; existing baseline remains unchanged.</p><a href="https://drive.google.com/drive/u/0/search?q=KKG%20Clean%20Project%20Payment%20Statement%20LIVE" target="_blank" rel="noopener noreferrer">Find clean payment statement ↗</a></article>'
        '<article class="project"><h3>04 Register — Google Sheet</h3><p>Open the existing financial register and check reconciled payments.</p><a href="'+ESC(kkg_sheet,quote=True)+'" target="_blank" rel="noopener noreferrer">Open editable payment register ↗</a></article>'
        '</div><p><a href="https://drive.google.com/drive/u/0/search?q=00%20Discord%20Category%20Krishna%20Kumar%20Gupta%20Payment%20to%20Project" target="_blank" rel="noopener noreferrer">Channel hierarchy — private workspace ↗</a></p><p class="caption">Manual static snapshots of selected channels only. Person-wide payments and individual project bills are separate modules; overlapping evidence copies are allowed, duplicate financial postings are not. Use the individual channel review Docs; consolidated original preserved as reference. Verify each channel before AI prepares the clean statement. No automatic posting or server-wide extraction.</p></section>'
    )

    sharada_navigation = (
        "<section class=\"section-card\" id=\"sharada-project-expenditure\"><h2>31 Sharada Adhikari Bill and Fabin Payment</h2><p>Fishtail Builders · Project bills and payments made by Fabin Gurung; evidence reconciliation pending.</p>"
        "<p><a href=\"https://drive.google.com/drive/u/0/search?q=00%20READ%20FIRST%20%E2%80%94%2031%20Sharada%20Adhikari%20Bill%20and%20Fabin%20Payment\">Start here — project finance navigator ↗</a></p>"
        "<div class=\"project-grid\">"
        "<article class=\"project\"><h3>01 Extract</h3><p>Separate project notebook.</p><a href=\"https://drive.google.com/drive/u/0/search?q=Sharada_Adhikari_Bill_and_Fabin_Payment_LIVE.ipynb\">Open Colab source ↗</a></article>"
        "<article class=\"project\"><h3>02 Review</h3><p>Original evidence, separated by source.</p><a href=\"https://drive.google.com/drive/u/0/search?q=31%20Sharada%20Adhikari%20Bill%20and%20Fabin%20Payment\">Find channel review documents ↗</a></article>"
        "<article class=\"project\"><h3>03 Prepare</h3><p>Individual clean statements for Fabin payments, Rajesh Hardware, Suvakamana Traders and P Raj Trade Concern.</p><a href=\"https://drive.google.com/drive/u/0/search?q=00%20READ%20FIRST%20%E2%80%94%2031%20Sharada%20Adhikari%20Bill%20and%20Fabin%20Payment\">Find clean statements via navigator ↗</a></article>"
        "<article class=\"project\"><h3>04 Reconcile and register</h3><p>Use the existing finance registers; no automatic posting.</p><a href=\"https://drive.google.com/drive/u/0/search?q=00%20READ%20FIRST%20%E2%80%94%2031%20Sharada%20Adhikari%20Bill%20and%20Fabin%20Payment\">Open register links via navigator ↗</a></article>"
        "</div><p class=\"caption\">Sign in with the authorized Google account. Raw Discord evidence and unverified figures are not published.</p></section>"
    )
    def comparison_page():
        data=read(site/'data/plumbing-comparison.json')
        assert data['schema']=='jp.plumbing-comparison.v2' and data['source']=='REVIEWED_SHEET_SNAPSHOT'
        assert re.fullmatch(r'https://docs[.]google[.]com/spreadsheets/d/[A-Za-z0-9_-]{20,160}/edit',data['url'])
        def n(v):
            s=f'{v:.2f}'.rstrip('0').rstrip('.')
            whole,sep,frac=s.partition('.')
            if len(whole)>3:
                lead,tail=whole[:-3],whole[-3:]
                parts=[]
                while lead:
                    parts.insert(0,lead[-2:]);lead=lead[:-2]
                whole=','.join(parts+[tail])
            return whole+sep+frac
        cards=[]
        for name,total,discount,basket,scope in data['vendors']:
            cards.append(f'<article class="project"><h3>{ESC(name)}</h3><div class="source-row">Written quote / partial<strong>NPR {n(total)}</strong></div><div class="source-row">Same 27 items<strong>NPR {n(basket)}</strong></div><p class="caption">{ESC(discount)} · {ESC(scope)}</p></article>')
        strategies=[]
        for name,cost,scope in data['strategies']:
            strategies.append(f'<article class="project"><h3>{ESC(name)}</h3><p><strong>NPR {n(cost)}</strong></p><p class="caption">{ESC(scope)}</p></article>')
        return f'<p><a href="rate-sources.html">Back to Rates</a> · <a href="{ESC(data["url"],quote=True)}" target="_blank" rel="noopener noreferrer">Open four-vendor comparison Google Sheet ↗</a></p><section class="section-card"><h2>{ESC(data["title"])}</h2><p class="caption">Independent analysis only. Incomplete quotations are not ranked as full offers. 27 matching descriptions exclude estimates, unknown pipe lengths, solvents and unmatched accessories.</p><div class="project-grid">{"".join(cards)}</div></section><section class="section-card"><h2>Conditional procurement scenarios</h2><p class="caption">Verify specifications, VAT, delivery and partial-order discount eligibility before ordering.</p><div class="project-grid">{"".join(strategies)}</div></section>'
    measurement = read(site/'data/measurement-publication.json')
    assert measurement['schema']=='jp.measurement.publication.v1'
    assert measurement['headers']==['Project','Level / scope','Module · measure · scenario','Reported quantity','Status']
    coverage_path = site/'data/measurement-coverage.json'
    coverage = coverage_snapshot(read(coverage_path if coverage_path.is_file() else ROOT/'data/measurement-coverage-snapshot.json'))
    measurement_receipt = projection_receipt(measurement, coverage)
    normalization_rule = memory_rule(read(ROOT/'memory-posters.json'))
    source_memory = (
        '<section class="section-card" id="google-sheets-fetched"><h2>Google Sheets used by Estimation</h2>'
        '<p>Each owning register retains its original Google Sheet. The receipt for each public view records the source '
        'read and publication date.</p>'
        '<ul><li><a href="quantity-workbooks.html#measurement-control">Measurement Master and source receipt</a></li>'
        '<li><a href="rate-sources.html">Rate workbook directory</a></li>'
        '<li><a href="finance.html#registerDirectory">Working finance registers</a></li></ul></section>'
    )
    pages={
      'index.html':page('index.html','Cost & quantity dashboard','Working source directory. Payroll records are restricted.',hero+'<section class="section-card"><h2>Working file cabinet</h2><p>Use the Drive-backed directory and Memory Palace to find the current sources and archives.</p><p><a href="memory-posters.html#drive-cabinet">Open the Drive cabinet and resume instructions</a></p></section><div id="homeOverview"><p>Loading overview…</p></div><details class="source-group" open><summary>Interactive calculation sculpture — touch or hover</summary><iframe title="Particle dissolution — mathematics sculpture" loading="lazy" src="particle-study.html" style="width:100%;height:320px;border:0;border-radius:12px"></iframe></details>'),
      'rate-sources.html':page('rate-sources.html','Rates','Working rate libraries and source-derived handbook references.',gallery('rates')+(ROOT/'scripts/vendor-quotation-static.html').read_text(encoding='utf-8')+'<section class="section-card"><h2>Extracted rate handbook</h2><p class="caption">Browse original work-item descriptions, units, provisional values and source pages. Select an illustrated item to see its original scan.</p><div id="rateEvidence">Loading source evidence…</div></section>'),
      'quantity-workbooks.html':page('quantity-workbooks.html','Quantity workbooks','Browse measurement specialists and the latest published project quantities.',render(measurement, variants['quantity'], coverage)),
      'rate-comparisons.html':page('rate-comparisons.html','Rate comparisons','Independent quotation analysis from reviewed source Sheets.',comparison_page()),
      'vendors.html':page('vendors.html','Vendors','Supplier identities from the live Vendor Bills register. Quotation rates remain separate.',business_page('vendors')),
      'contractors.html':page('contractors.html','Contractors','Contractor-wise source packages and selected project bill views. A recorded claim is not a certified payment.',contractor_rule+business_page('contractors')),
      'finance.html':page('finance.html','Working registers','Company and project registers. Search or open the restricted payroll cabinet.','<div id="registerDirectory"><p>Loading registers…</p></div>'+kkg_navigation+sharada_navigation+'<section class="section-card" id="vendor-contractor-business-records"><h2>Business records</h2><p><a href="vendors.html">Vendors</a> · <a href="contractors.html">Contractors</a></p></section>'+'<section class="section-card" id="workforce-payroll"><h2>Workforce payroll — restricted</h2><p>Find the approved payroll cabinet in Drive. Current statements, source evidence and archived reports are separated by report type and release date. Sign in with an authorized Google account; no worker identities, wage totals or individual reports are published on this site.</p><p>'+search_link('00 START HERE — M04 Workforce Payroll','Open the restricted payroll file cabinet')+'</p></section>'),
      'projects.html':page('projects.html','Project accounts by organization','Existing payment and bill summaries, read directly from the working Sheets. Expand a project to view each source separately.','<div id="projectDirectory"><p>Loading project records…</p></div>'),
      'memory-posters.html':page('memory-posters.html','Memory Wall','Decisions and working principles to remember.',cabinet_navigation()+'<section class="section-card" id="static-modular-discord-20261130"><p class="caption">30 November 2026 · User-approved operating decision</p><h2>Static modules first. Normalize later.</h2><div class="project-grid"><article class="project"><h3>Person-wide payments</h3><p>Maintain each payer’s payments across all projects as a separate workstream.</p></article><article class="project"><h3>Project accounts</h3><p>Maintain project bills, payments and liabilities independently. Same Discord evidence may appear in multiple static snapshots.</p></article><article class="project"><h3>Selected channels only</h3><p>Manually run the relevant notebook. No whole-server message capture, scheduled ingestion or mandatory shared evidence database.</p></article><article class="project"><h3>One accounting authority</h3><p>Preserve source links and capture dates. Reconcile before posting; never double count the same payment within a register. Defer relational normalization.</p></article><article class="project"><h3>One channel, one review document</h3><p>Keep threads inside the channel Doc, with linked contents at the top. Share the original evidence links for human verification first. Only after explicit owner approval may AI prepare the clean statement and reconcile the register. Uncaptured channels remain clearly marked.</p></article></div><p><a href="finance.html#kkg-project-payments">Krishna Kumar Gupta payment workspace ↗</a></p></section>'+source_memory+normalization_rule+contractor_rule),
      'source-sheets.html':redirect('memory-posters.html#drive-cabinet','Open the Drive-backed working source directory'),
      'measurements-boq.html':redirect('quantity-workbooks.html#measurement-control','Open the measurement directory'),
    }
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)
        for path,body in pages.items():
            (out/path).write_text(body,encoding='utf-8')
        (out/'portal.css').write_text(CSS+EXTRA_CSS+'\n.measurement-table th,.measurement-table td{padding:8px;text-align:left;vertical-align:top;border-bottom:1px solid #000}\n'+MEASUREMENT_CSS,encoding='utf-8')
        public_directory_js=HOME_JS.replace('groups[0].cards.length-2+groups[1].cards.length+groups[2].cards.length','groups[0].cards.length-2')
        public_directory_js=public_directory_js.replace("fetch('data/'+(root?'home':'registers')+'-links.json')", "fetch('data/'+(root?'home':'registers')+'-links.json?v=20261228-m04',{cache:'no-store'})")
        public_directory_js=public_directory_js.replace('const groups=d.groups;',"const groups=Array.isArray(d.groups)?d.groups.filter(g=>g.key===(root?'core':'finance')):[];")
        assert '20261228-m04' in public_directory_js and 'd.groups.filter' in public_directory_js
        assert public_directory_js != HOME_JS
        (out/'portal-directory.js').write_text(public_directory_js,encoding='utf-8')
        (out/'portal-rate-evidence.js').write_text(RATE_JS,encoding='utf-8')
        (out/'portal-carousels.js').write_text(js,encoding='utf-8')
        (out/'portal-projects.js').write_text(PROJECTS_JS,encoding='utf-8')
        (out/'portal-wages.js').write_text('// Payroll is restricted; retained empty for deploy QA compatibility.\n',encoding='utf-8')
        shutil.copy2(ROOT/'scripts/measurement-projects.js',out/'measurement-projects.js')
        shutil.copy2(ROOT/'scripts/particle-study.html',out/'particle-study.html')
        # Do not stage historic wage summaries or worker workbook links on public Pages.
        restricted_ids={c['url'].split('/d/')[1].split('/')[0] for g in groups[1:3] for c in g['cards']}
        for key,variant in variants.items():
            write(out/'data'/f'{key}-links.json',{'schema':directory['schema'],'groups':variant})
        write(out/'data/estimating-workbook-links.json',dict(directory,groups=[groups[0]]))
        write(out/'data/estimating-project-directory.json',project)
        write(out/'data/measurement-source-receipt.json',measurement_receipt)
        write(out/'data/measurement-publication.json',measurement)
        write(out/'data/measurement-coverage.json',coverage)
        # Restore the previously published PDF evidence, not the old knowledge pages.
        rate_manifest = read(ROOT/'data/rate-source-derived.v0.5.15.json')
        road_manifest = read(ROOT/'data/contractor-work-items.v0.1.json')
        rate_paths = {'data/rate-source-derived.v0.5.15.json','data/contractor-work-items.v0.1.json',
                      'data/contractor-short-labels.v0.1.json',road_manifest['summary_pdf']}
        for source in rate_manifest['sources']:
            for key in ('entries','candidates','pages'):
                rate_paths.update(source[key])
        for number in road_manifest['summary_pages']:
            rate_paths.add(road_manifest['page_image_pattern'].replace('{page}',str(number).zfill(3)))
        for rel in sorted(rate_paths):
            assert rel.startswith('data/') and '..' not in Path(rel).parts
            source = site/rel
            if not source.is_file():
                source = ROOT/rel
            assert source.is_file(), 'Missing reviewed rate asset: '+rel
            destination=out/rel
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,destination)
        # Preserve only the previously approved manual-source receipt files for future manual refreshes.
        for name in ('vendor-bills-status.v1.json','vendor-bills-status.v2.json','contractor-bills-status.v1.json','contractor-bills-current.v1.json','contractor-packages-status.v1.json','income-register-status.v1.json'):
            p=site/'data'/name
            if p.is_file():
                shutil.copy2(p,out/'data'/name)
        # Fail closed if a restricted payroll workbook URL or old wage snapshot enters public routes.
        assert not (out/'data/clean-wage-summaries.json').exists()
        for p in list(out.glob('*.html'))+list(out.glob('*.js'))+list((out/'data').rglob('*.json')):
            public_text=p.read_text(encoding='utf-8')
            assert not any(file_id in public_text for file_id in restricted_ids), 'Restricted payroll URL in '+p.name
        # Strict allowlist: the old 72-page website and all legacy knowledge assets are NOT published.
        for child in site.iterdir():
            if child.is_dir():shutil.rmtree(child)
            else:child.unlink()
        shutil.copytree(out,site,dirs_exist_ok=True)
    assert sorted(p.name for p in site.glob('*.html'))==sorted(list(pages)+['particle-study.html'])
    assert not (site/'projects').exists()
    assert len(list(site.rglob('*.html'))) == len(pages) + 1
    print('CALCULATION STUDIO PASS: canonical measurement route, source receipt and legacy measurement redirect.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--site',required=True,type=Path);stage(p.parse_args().site)
