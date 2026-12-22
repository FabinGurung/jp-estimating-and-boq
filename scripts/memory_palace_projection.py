#!/usr/bin/env python3
"""Memory Palace: reviewed native Google Docs -> deterministic publication inputs.

Export the owning private LIVE document as plain UTF-8 text with a trusted
authorized reader. The export is intentionally not stored in Git. Review the
public contents and existing owner rules, then use:
  python scripts/memory_palace_projection.py checksum /private/export.txt
  python scripts/memory_palace_projection.py import /private/export.txt --approved-sha256 HASH
  python scripts/memory_palace_projection.py verify

The owner then follows the existing PR/CI/Pages procedure. This is a manual
authenticated source transfer, not an unattended Drive reader.
"""
import argparse, hashlib, json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
RECEIPT=ROOT/'docs/MEMORY_PALACE_PROJECTION.json'
def sha(data): return hashlib.sha256(data).hexdigest()
def git_hash(data): return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def read_receipt(): return json.loads(RECEIPT.read_text(encoding='utf-8'))
def checked_path(rel):
    p=(ROOT/rel).resolve()
    if ROOT not in p.parents or not p.is_file(): raise ValueError("Unexpected output path")
    return p
def parse(source, receipt):
    expected=receipt["files"]
    # Only registered, exact delimiters; private notes outside blocks never reach output.
    blocks={}
    lines=source.split("\n"); i=0
    while i<len(lines):
        if not lines[i].startswith("BEGIN SOURCE "): i+=1; continue
        p=lines[i][13:]
        if p not in expected or p in blocks: raise ValueError("Unregistered or duplicate source block")
        if i+1>=len(lines) or not re.fullmatch(r"PRE GIT BLOB [0-9a-f]{40}",lines[i+1]): raise ValueError("Invalid baseline marker")
        i+=2; start=i
        while i<len(lines) and lines[i]!="END SOURCE "+p:
            if lines[i].startswith(("BEGIN SOURCE ","END SOURCE ")): raise ValueError("Nested or mismatched block")
            i+=1
        if i==len(lines): raise ValueError("Unterminated block")
        text="\n".join(lines[start:i])+("\n" if expected[p]["final_newline"] else "")
        blocks[p]=text.encode('utf-8'); i+=1
    if set(blocks)!=set(expected): raise ValueError("Missing source blocks")
    return blocks

def verify(receipt):
    for rel, item in receipt["files"].items():
        data=checked_path(rel).read_bytes()
        if git_hash(data)!=item["git_blob_sha"]: raise ValueError("Projection drift: "+rel)
        if item.get("sha256") and sha(data)!=item["sha256"]: raise ValueError("Digest mismatch")
    print("Memory Palace: all registered projection files match the reviewed source receipt.")

def main():
    p=argparse.ArgumentParser(description=__doc__); subs=p.add_subparsers(dest='mode',required=True)
    sub=subs.add_parser('checksum'); sub.add_argument('source',type=Path)
    sub=subs.add_parser('import'); sub.add_argument('source',type=Path); sub.add_argument('--approved-sha256',required=True)
    subs.add_parser('verify'); a=p.parse_args()
    if a.mode=='checksum': print(sha(a.source.read_bytes())); return
    receipt=read_receipt()
    if a.mode=='verify': verify(receipt); return
    verify(receipt)
    raw=a.source.read_bytes()
    if sha(raw)!=a.approved_sha256: raise ValueError("Review checksum mismatch")
    source=raw.decode('utf-8-sig').replace('\r\n','\n')
    if not source.startswith(receipt["document_title_prefix"]+"\n"): raise ValueError("Wrong source document")
    blocks=parse(source,receipt)
    # Existing public URLs are retained, but new private Google provider URLs
    # and obvious credential patterns are forbidden by default.
    google=re.compile(rb'https?://(?:docs|drive)\.google\.com/[^\s<>"\']+',re.I)
    secret=re.compile(rb'(-----BEGIN (?:RSA |EC )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|AIza[A-Za-z0-9_-]{30,})')
    for rel,data in blocks.items():
        old=checked_path(rel).read_bytes()
        if set(google.findall(data))-set(google.findall(old)): raise ValueError("New Google source URLs need separate publication review")
        if secret.search(data): raise ValueError("Credential-like content is not publishable")
        if rel.endswith('.json'): json.loads(data)
    # Validate all blocks before the first write. Review Git diff and run owner QA before release.
    for rel,data in blocks.items():
        checked_path(rel).write_bytes(data)
        receipt["files"][rel].update(git_blob_sha=git_hash(data),sha256=sha(data))
    receipt["approved_export_sha256"]=sha(raw)
    RECEIPT.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+"\n",encoding='utf-8')
    verify(receipt)
if __name__=='__main__': main()
