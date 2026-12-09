#!/usr/bin/env python3
"""Rebuild or check a public ReflexBench release manifest without private tooling.

Each release has its own manifest (``release/v1-manifest.json`` describes the
``v1.0.0`` tag; ``release/v1.1-manifest.json`` describes ``v1.1.0``). Older
manifests are frozen. ``--check`` verifies a manifest against the current tree
and is meant to be run on the commit that will be tagged.
"""
from __future__ import annotations
import argparse,hashlib,json,sys
from pathlib import Path

SKIP_PARTS={'.git','__pycache__'}
MANIFEST=Path('release/v1-manifest.json')

def sha(path:Path)->str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def build(root:Path,manifest:Path,old:dict,release_candidate=None,visibility_target=None)->dict:
    entries=[]
    for p in sorted(root.rglob('*')):
        if not p.is_file(): continue
        rel=p.relative_to(root)
        if rel==manifest or any(part in SKIP_PARTS for part in rel.parts) or p.suffix in {'.pyc','.pyo'}: continue
        entries.append({'path':rel.as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)})
    return {
      'benchmark_version':old.get('benchmark_version','1.0.0'),
      'files':entries,
      'reflex_registry_sha_at_export':old.get('reflex_registry_sha_at_export'),
      'release_candidate':release_candidate or old.get('release_candidate'),
      'schema':'brida.reflexbench.public-release/v1',
      'source_private_monorepo_sha':old.get('source_private_monorepo_sha'),
      'visibility_target':visibility_target or old.get('visibility_target','private-rc-then-public'),
    }

def render(payload:dict)->str:
    return json.dumps(payload,indent=2,sort_keys=True)+'\n'

def main()->int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path('.'))
    ap.add_argument('--manifest',type=Path,default=MANIFEST,help='manifest path relative to root (default: %(default)s)')
    ap.add_argument('--release-candidate',help='Override release_candidate metadata, e.g. 1.0.0-rc.3 or 1.0.0')
    ap.add_argument('--visibility-target',help='Override visibility_target metadata, e.g. public')
    ap.add_argument('--check',action='store_true',help='verify the manifest matches the tree instead of writing it')
    args=ap.parse_args(); root=args.root.resolve(); path=root/args.manifest
    if args.check:
        if not path.is_file():
            print(f'{args.manifest}: missing',file=sys.stderr); return 1
        old=json.loads(path.read_text())
        if path.read_text()!=render(build(root,args.manifest,old)):
            print(f'{args.manifest}: does not match the tree; rebuild it on the release commit',file=sys.stderr); return 1
        print(f'{args.manifest}: matches {len(old["files"])} files'); return 0
    old=json.loads(path.read_text()) if path.exists() else {}
    payload=build(root,args.manifest,old,args.release_candidate,args.visibility_target)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(render(payload))
    print(f'{args.manifest}: {len(payload["files"])} files')
    return 0
if __name__=='__main__': raise SystemExit(main())
