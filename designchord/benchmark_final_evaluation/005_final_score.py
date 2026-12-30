#!/usr/bin/env python3
"""Reweight benchmark v4: self-contained geometry; current archives only; CPU-only geometry.

Default: Log/<mode>/summary, and AF3 batches from Log/<mode>/run.json.
No recursive directory scanning, no prediction or inference, no changes to original
results. --check validates inputs; --write-job creates (does not submit) a DSUB
CPU job. The final output directory must not exist.
"""
import argparse
import copy
import csv
import json
import math
import os
import sys
import hashlib
import shlex
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from collections import defaultdict
from pathlib import Path

MODES = ('fixed_backbone', 'sequence_conditioned', 'sidechain_conditioned', 'partial_backbone')
WEIGHTS = {
    **{m: dict(structure=.30, motif=.30, sequence=.20, feasibility=.20) for m in MODES[:3]},
    MODES[3]: dict(structure=.20, motif=.20, af3_free=.20, native_free=.05,
                   self_consistency=.05, sequence=.15, feasibility=.15),
}
# Same backbone-only utilities and relative weights as the existing fixed-backbone
# focus geometry (0.30:0.20:0.25:0.10, normalized over available backbone axes).
BB_WEIGHTS = dict(fixed_bb_rmsd=.30, fixed_bb_global_rmsd=.20,
                  fixed_ca_lddt=.25, fixed_pair_distance_rmse=.10)
BB_SCALES = dict(fixed_bb_rmsd=1., fixed_bb_global_rmsd=2., fixed_pair_distance_rmse=1.)
GLOBAL_WEIGHTS = dict(caTM_fixed=.50, caRMSD=.20, ca_lDDT=.20, ca_pLDDT=.10)
PARTIAL_AXES = dict(free_anchor_rmsd=.40, free_tm=.35, free_lddt=.25)


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def number(x):
    try: v=float(x)
    except (TypeError,ValueError) as exc: raise RuntimeError(f'invalid numeric metric: {x!r}') from exc
    require(math.isfinite(v), f'non-finite metric: {x!r}')
    return v


def unit(x):
    return min(1., max(0., number(x)))


def distance(x, scale):
    return 1. / (1. + (number(x) / scale) ** 2)


def read_tsv(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def infer_mode(row):
    s = row.get('Score_basis', '').lower()
    for m in MODES[1:]:
        if m in s:
            return m
    if 'nativefreegeometry' in s:
        return MODES[3]
    if 'focusgeometry' in s or row.get('focus_residue_count') not in ('', None, '0'):
        return MODES[0]
    return None


def read_json(p):
    with Path(p).open(encoding='utf-8') as f:
        return json.load(f)


def manifest_for(root, mode, metrics):
    paths=list(dict.fromkeys([metrics.parent.parent/'run.json',root/'Log'/mode/'run.json']))
    for p in paths:
        if p.is_file():
            obj=read_json(p)
            cfg=obj.get('config')
            require(isinstance(cfg,dict),f'invalid run configuration: {p}')
            actual=cfg.get('design_task') or (('sequence_conditioned' if cfg['seq_constrain'] else 'fixed_backbone') if 'seq_constrain' in cfg else None)
            actual={'unconstrain':'fixed_backbone','seq_constrain':'sequence_conditioned'}.get(actual,actual)
            require(actual in (None,mode),f'manifest mode mismatch: {p}; expected {mode}, found {actual}')
            return p,obj
    raise RuntimeError(f'{mode}: current run.json not found. Expected '+', '.join(map(str,paths)))


def select_archives(root, explicit):
    out = {}
    for mode in MODES:
        p=Path(explicit.get(mode,root/'Log'/mode/'summary')).expanduser().resolve()
        if p.is_dir(): p/='candidate_metrics_full.tsv'
        require(p.is_file(),f'{mode}: current metrics not found: {p}. Use --summary {mode}=/path/to/summary')
        require((p.parent/'candidate_score_components.tsv').is_file(),f'Missing components beside {p}')
        rows=read_tsv(p)
        require(rows,f'{p}: metrics table is empty')
        needed={'task_id','Protein','Model','Sequence','Score','sample_id','condition','caTM_fixed','caRMSD','ca_lDDT','ca_pLDDT'}
        require(needed<=set(rows[0]),f'{p}: missing required columns {sorted(needed-set(rows[0]))}')
        ids=[r['task_id'] for r in rows]
        require(all(ids) and len(ids)==len(set(ids)),f'{p}: empty or duplicate task IDs')
        mp,manifest=manifest_for(root,mode,p)
        tasks=manifest.get('tasks')
        require(isinstance(tasks,list) and tasks,f'{mp}: missing task list')
        byid={str(t.get('id',t.get('task_id',''))):t for t in tasks}
        require(len(byid)==len(tasks) and '' not in byid,f'{mp}: invalid/duplicate manifest task IDs')
        missing=set(byid)-set(ids); extra=set(ids)-set(byid)
        require(not missing and not extra,f'{mode}: archive task IDs do not match {mp}: missing {len(missing)}, extra {len(extra)}; examples {sorted(missing)[:3]} / {sorted(extra)[:3]}')
        for r in rows:
            t=byid[r['task_id']]
            for field in ('sample_id','condition','model'):
                col='Model' if field=='model' else field
                if field in t:
                    require(str(t[field])==str(r[col]),f'{mode}: task metadata mismatch {r["task_id"]}/{field}: {t[field]} != {r[col]}')
        # Score_basis is explanatory text; it is NOT the identity of the mode.
        labels=sorted({r.get('Score_basis','') for r in rows})
        print(f'  {mode}: {len(rows)} task IDs matched {mp}',flush=True)
        for label in labels[:3]: print('    archived Score_basis:',label,flush=True)
        if len(labels)>3: print(f'    ... {len(labels)} distinct labels',flush=True)
        out[mode]=(p,rows)
    return out


def get_config(root,mode,metrics):
    return manifest_for(root,mode,metrics)[1]['config']


def group_components(p, rows):
    data = defaultdict(dict)
    for r in read_tsv(p.parent / 'candidate_score_components.tsv'):
        tid, name = r['task_id'], r['component']
        require(name not in data[tid], f'duplicate score component: {tid}/{name}')
        u, w = number(r['utility']), number(r['effective_weight'])
        require(-1e-8 <= u <= 1+1e-8 and w >= 0, f'invalid utility or weight: {tid}/{name}')
        data[tid][name] = (u, w)
    for r in rows:
        tid = r['task_id']
        require(tid in data, f'no archived components: {tid}')
        comp = data[tid]
        wsum = sum(w for u, w in comp.values())
        old = 100 * sum(u*w for u, w in comp.values())
        require(abs(wsum-1) < 1e-5 and abs(old-number(r['Score'])) < 2e-4,
                f'archive does not reproduce old Score for {r["Protein"]}: {old} vs {r["Score"]}')
    return data


def group_value(comp, group):
    pairs = [(u,w) for k,(u,w) in comp.items() if k.split('.',1)[0] == group]
    total = sum(w for u,w in pairs)
    require(total > 0, f'no archived utility for {group}')
    return sum(u*w for u,w in pairs)/total


def global_value(row):
    vals = dict(caTM_fixed=unit(row['caTM_fixed']), caRMSD=distance(row['caRMSD'],2.),
                ca_lDDT=unit(row['ca_lDDT']), ca_pLDDT=unit(number(row['ca_pLDDT'])/100.))
    return sum(GLOBAL_WEIGHTS[k]*vals[k] for k in GLOBAL_WEIGHTS)


def bb_value(row):
    vals = {k: distance(row[k], BB_SCALES[k]) if k in BB_SCALES else unit(row[k]) for k in BB_WEIGHTS}
    return sum(w*vals[k] for k,w in BB_WEIGHTS.items())/sum(BB_WEIGHTS.values())


def parse_plan(p):
    obj = read_json(p)
    return obj.get('entries', [])


def seq_of_entry(e):
    return ''.join(c['sequence'] for c in e['chains'])


@lru_cache(maxsize=None)
def reference_digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def target_of_entry(e):
    # Mode-specific staged copies are accepted only if their reference bytes match.
    path = Path(e['source']).expanduser().resolve()
    require(path.is_file(), f'missing reference: {path}')
    digest=reference_digest(str(path))
    require(not e.get('source_sha256') or digest==e['source_sha256'],f'reference digest mismatch: {path}')
    return (e['sample_id'],digest)


def payload_exists(folder, filename):
    return any((folder/(filename+s)).is_file() and (folder/(filename+s)).stat().st_size>0
               for s in ('','.zst','.zstd','.gz','.xz'))


def choose_plan(mode, rows, root, metrics, cfg, supplied):
    wanted = {r['task_id']:r for r in rows}
    diagnostic = metrics.parent/'af3_candidates.tsv'
    names = {}
    if diagnostic.is_file():
        for r in read_tsv(diagnostic):
            if r.get('task_id') in wanted and r.get('af3_name'):
                tid, name = r['task_id'], r['af3_name']
                require(tid not in names or names[tid]==name, f'ambiguous AF3 diagnostic: {tid}')
                names[tid] = name
    if supplied:
        p = Path(supplied).expanduser().resolve()
        if p.is_dir(): p /= 'plan.json'
        require(p.is_file(), f'missing AF3 plan: {p}')
        paths = [p]
    else:
        dirs = []
        if cfg.get('output'):
            dirs.append(Path(cfg['output']).expanduser().resolve()/'AF3')
        dirs += [root/'Result'/mode/'AF3', metrics.parent.parent/'AF3']
        # Exactly one level of digest directories, not recursive traversal.
        paths = sorted({p.resolve() for d in dirs if d.is_dir() for p in d.glob('*/plan.json') if p.is_file()})
    require(paths, f'{mode}: no AF3 plans in manifest output/AF3/*/plan.json; use --sequence-plan, --fixed-plan or --partial-plan')
    matches = []
    for p in paths:
        try:
            entries = parse_plan(p)
            byid = {e['task_id']:e for e in entries}
            if len(byid)!=len(entries) or set(wanted)!=set(byid):
                continue
            if not all(e.get('design_mode',mode) in (mode,{'fixed_backbone':'unconstrain','sequence_conditioned':'seq_constrain'}.get(mode,mode)) and len(e['chains'])==1 and seq_of_entry(e)==wanted[tid]['Sequence']
                       and (tid not in names or names[tid]==e['name']) for tid,e in byid.items()):
                continue
            if mode==MODES[1]:
                if not all(len(e.get('fixed_keys', []))==18 and not e.get('anchor_keys') for e in byid.values()):
                    continue
            if mode==MODES[0]:
                if not all(not e.get('anchor_keys') and not e.get('fixed_keys') for e in byid.values()):
                    continue
            if mode==MODES[3]:
                if not all(e.get('anchor_keys') and (not e.get('fixed_keys') or set(map(tuple,e['fixed_keys']))==set(map(tuple,e['anchor_keys']))) for e in byid.values()):
                    continue
            if mode in (MODES[0],MODES[3]):
                if not all(all(payload_exists(p.parent/'result'/e['name'], e['name']+suffix)
                               for suffix in ('_model.cif','_summary_confidences.json')) for e in byid.values()):
                    continue
            matches.append((p,byid))
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            continue
    if mode==MODES[1] and len(matches)>1:
        # Sequence plan supplies site metadata only. Identical definitions are safe.
        def signature(pair):
            return sorted((tid,target_of_entry(e),sorted(tuple(x) for x in e['fixed_keys']))
                          for tid,e in pair[1].items())
        first = signature(matches[0])
        if all(signature(m)==first for m in matches[1:]):
            matches=matches[:1]
    require(len(matches)==1, f'{mode}: found {len(matches)} matching AF3 plans. '
            'Specify --sequence-plan, --fixed-plan or --partial-plan explicitly. Checked:\n'+'\n'.join(str(p) for p in paths))
    return matches[0]


# Standalone readers for the archived, author-mapped AF3 outputs. No controller
# import, inference, scheduler calls or model dependencies.
BACKBONE = ('N','CA','C','O')
RES = dict(zip('ALA CYS ASP GLU PHE GLY HIS ILE LYS LEU MET ASN PRO GLN ARG SER THR VAL TRP TYR'.split(),
               'ACDEFGHIKLMNPQRSTVWY'))


def archived_text(path):
    import gzip, lzma, subprocess
    path = Path(path)
    for suffix in ('','.zst','.zstd','.gz','.xz'):
        p = Path(str(path)+suffix)
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == '.gz':
            with gzip.open(p,'rt',encoding='utf-8') as f: return f.read()
        if ext == '.xz':
            with lzma.open(p,'rt',encoding='utf-8') as f: return f.read()
        if ext in ('.zst','.zstd'):
            try:
                import zstandard
            except ImportError:
                exe=shutil.which('zstd')
                require(exe is not None, 'Zstandard input requires Python zstandard or zstd executable: '+str(p))
                return subprocess.check_output([exe,'-dc','--',str(p)]).decode('utf-8')
            with p.open('rb') as f, zstandard.ZstdDecompressor().stream_reader(f) as reader:
                return reader.read().decode('utf-8')
        return p.read_text(encoding='utf-8-sig')
    raise FileNotFoundError(str(path))


def alt_code(a):
    return str(a).replace('\x00','').strip().replace('.','').replace('?','')


@lru_cache(maxsize=16)
def reference_inventory(source):
    import gemmi
    source=Path(source)
    # Use the same author chain/residue/insertion numbering for PDB and mmCIF.
    try:
        st=gemmi.read_structure(str(source))
    except Exception:
        raw=archived_text(source)
        if raw.lstrip().startswith('data_'):
            st=gemmi.make_structure_from_block(gemmi.cif.read_string(raw).sole_block())
        elif raw.lstrip().startswith('{'):
            st=gemmi.make_structure_from_block(gemmi.cif.read_mmjson_string(raw).sole_block())
        else:
            st=gemmi.read_pdb_string(raw)
    require(len(st)>0, f'no model in reference: {source}')
    result={}
    for chain in st[0]:
        for residue in chain:
            # Ignore solvent/ligands. For noncanonical amino acids use only their
            # observed backbone coordinates; no sidechain atoms are invented.
            info=gemmi.find_tabulated_residue(residue.name)
            if residue.name.upper() not in RES and not info.is_amino_acid():
                continue
            k=(str(chain.name).strip(),int(residue.seqid.num),alt_code(residue.seqid.icode))
            atoms=defaultdict(list)
            for a in residue:
                name=str(a.name).strip()
                if name not in BACKBONE: continue
                xyz=(float(a.pos.x),float(a.pos.y),float(a.pos.z))
                require(all(math.isfinite(v) for v in xyz),f'invalid reference coordinate: {source}/{k}/{name}')
                atoms[name].append(dict(altloc=alt_code(a.altloc),xyz=xyz))
            if not atoms.get('CA'): continue
            require(k not in result,f'ambiguous reference residue: {source}/{k}')
            result[k]=dict(atoms=atoms)
    require(result,f'no amino-acid C-alpha coordinates in {source}')
    return result


def af3_ca_reference(source):
    inv=reference_inventory(Path(source).resolve())
    return {k:min(r['atoms']['CA'],key=lambda a:(a['altloc'] not in ('','A'),a['altloc']))['xyz'] for k,r in inv.items()}


def fixed_reference_atoms(source, fixed):
    inv=reference_inventory(Path(source).resolve()); result={}
    for k in fixed:
        require(k in inv,f'core residue absent from reference: {source}/{k}')
        atoms=inv[k]['atoms']
        ca=min(atoms['CA'],key=lambda a:(a['altloc'] not in ('','A'),a['altloc']))
        alts=sorted({a['altloc'] for vs in atoms.values() for a in vs if a['altloc']})
        alt=ca['altloc'] or ('A' if 'A' in alts else (alts[0] if alts else ''))
        selected={}
        for a in BACKBONE:
            possible=[x for x in atoms.get(a,[]) if x['altloc'] in ('',alt)]
            if possible: selected[a]=min(possible,key=lambda x:bool(x['altloc']))['xyz']
        require(all(a in selected for a in BACKBONE),f'incomplete observed reference backbone: {source}/{k}')
        result[k]=dict(atoms=selected)
    return result


def af3_read_prediction(output,e,with_fixed_atoms=False):
    import gemmi
    name=e['name']; folder=Path(output)/name
    summary=json.loads(archived_text(folder/(name+'_summary_confidences.json')))
    ptm=number(summary['ptm']); ranking=number(summary['ranking_score'])
    require(0<=ptm<=1,f'invalid AF3 pTM: {name}')
    block=gemmi.cif.read_string(archived_text(folder/(name+'_model.cif'))).sole_block()
    cols=['label_atom_id','auth_asym_id','label_seq_id','label_comp_id','Cartn_x','Cartn_y','Cartn_z','B_iso_or_equiv']
    values=block.find('_atom_site.',cols)
    require(len(values)>0,f'AF3 atom_site columns missing: {name}')
    expected={(c['id'],i+1):(tuple(k),a) for c in e['chains'] for i,(k,a) in enumerate(zip(c['keys'],c['sequence']))}
    require(len(expected)==sum(len(c['sequence']) for c in e['chains']),f'invalid AF3 chain mapping: {name}')
    fixed={tuple(k) for k in (e.get('fixed_keys',[]) or e.get('anchor_keys',[]))} if with_fixed_atoms else set()
    seen=set(); coords={}; conf={}; fixed_atoms={}
    for atom,ch,num,res,x,y,z,b in values:
        if not num.isdigit() or atom not in BACKBONE: continue
        key=(ch,int(num)); match=expected.get(key)
        if atom!='CA' and (not match or match[0] not in fixed): continue
        require(match is not None,f'unexpected AF3 CA: {name}/{key}')
        author,aa=match
        require(RES.get(res)==aa,f'AF3 output sequence mismatch: {name}/{key}: {res} vs {aa}')
        xyz=tuple(number(v) for v in (x,y,z))
        if atom=='CA':
            require(key not in seen,f'duplicate AF3 CA: {name}/{key}')
            plddt=number(b); require(0<=plddt<=100,f'invalid AF3 pLDDT: {name}/{key}')
            seen.add(key); coords[author]=xyz; conf[author]=plddt
        if author in fixed:
            atoms=fixed_atoms.setdefault(author,{})
            require(atom not in atoms,f'duplicate AF3 core atom: {name}/{author}/{atom}')
            atoms[atom]=xyz
    require(seen==set(expected),f'AF3 output does not cover input sequence: {name}')
    require(all(all(a in fixed_atoms.get(k,{}) for a in BACKBONE) for k in fixed),f'AF3 core backbone atoms missing: {name}')
    return coords,conf,ptm,summary.get('iptm'),ranking,fixed_atoms


def rigid_fit(reference,mobile):
    import numpy as np
    x=np.asarray(reference,dtype=float); y=np.asarray(mobile,dtype=float)
    require(x.shape==y.shape and x.ndim==2 and x.shape[1]==3 and len(x)>=3 and np.isfinite(x).all() and np.isfinite(y).all(),'invalid coordinates for rigid fit')
    a=x.mean(0); b=y.mean(0)
    require(min(np.linalg.matrix_rank(x-a),np.linalg.matrix_rank(y-b))>=2,'degenerate geometry for rigid fit')
    u,_,v=np.linalg.svd((y-b).T@(x-a)); u[:,-1]*=np.linalg.det(u@v)
    rot=u@v
    return rot,a-b@rot


def af3_ca_metrics(ref,pred,require_local=True):
    # Same deterministic fixed-correspondence TM and C-alpha lDDT formula
    # documented by the archived benchmark controller.
    import numpy as np
    x=np.asarray(ref,dtype=float); y=np.asarray(pred,dtype=float); n=len(x)
    require(n>=3 and x.shape==y.shape,'at least three corresponding C-alpha atoms required')
    def distances(idx):
        xx=x[idx]; yy=y[idx]; a=xx.mean(0); b=yy.mean(0)
        u,_,v=np.linalg.svd((yy-b).T@(xx-a)); u[:,-1]*=np.linalg.det(u@v)
        return np.linalg.norm((y-b)@(u@v)+a-x,axis=1)
    d=distances(np.arange(n)); rmsd=float(np.sqrt(np.mean(d*d)))
    d0=max(.5,1.24*max(n-15,0)**(1/3)-1.8)
    best=0.; starts=[np.arange(n)]
    for length in sorted({min(n,max(3,n//2)),min(n,max(3,n//4)),min(n,8)}):
        for start in sorted(set(np.linspace(0,n-length,min(8,n-length+1),dtype=int))): starts.append(np.arange(start,start+length))
    for idx in starts:
        for _ in range(8):
            dd=distances(idx); best=max(best,float(np.mean(1/(1+(dd/d0)**2))))
            new=np.flatnonzero(dd<max(3.,d0+1.)); new=new if len(new)>=3 else np.argsort(dd)[:3]
            if np.array_equal(idx,new): break
            idx=new
    local=[]
    for start in range(0,n,128):
        a=x[start:start+128]; b=y[start:start+128]
        dr=np.linalg.norm(a[:,None,:]-x[None,:,:],axis=-1); dp=np.linalg.norm(b[:,None,:]-y[None,:,:],axis=-1)
        mask=(dr<15)&(dr>0); count=mask.sum(1); delta=np.abs(dr-dp)
        hits=sum(((delta<t)&mask).sum(1) for t in (.5,1.,2.,4.))/4
        local.extend((hits[count>0]/count[count>0]).tolist())
    require(local or not require_local,'no local C-alpha distance pairs')
    return best,rmsd,float(np.mean(local)) if local else None


class StandaloneGeometry:
    af3_read_prediction=staticmethod(af3_read_prediction)
    af3_ca_reference=staticmethod(af3_ca_reference)
    fixed_reference_atoms=staticmethod(fixed_reference_atoms)
    rigid_fit=staticmethod(rigid_fit)
    af3_ca_metrics=staticmethod(af3_ca_metrics)


def load_helpers(script=None):
    # Kept as an internal adapter to minimize changes to the tested v2 pipeline.
    os.environ['CUDA_VISIBLE_DEVICES']=''
    for module in ('numpy','gemmi'):
        try: __import__(module)
        except ImportError as exc: raise RuntimeError(f'Missing {module} in current Python environment ({sys.executable}); use the Structure environment.') from exc
    return StandaloneGeometry()


def get_cores(seq_entries, partial_entries):
    cores = {}
    for e in seq_entries.values():
        k = target_of_entry(e)
        sites = tuple(tuple(x) for x in e['fixed_keys'])
        require(len(sites)==18 and len(set(sites))==18, f'invalid 18-site focus: {k}')
        require(k not in cores or set(cores[k])==set(sites), f'inconsistent core positions: {k}')
        cores[k] = sites
    for e in partial_entries.values():
        k = target_of_entry(e)
        require(k in cores, f'no matching sequence-conditioned core definition: {k}')
        keys = {tuple(x) for c in e['chains'] for x in c['keys']}
        require(set(cores[k]) <= keys, f'18-site core missing from partial AF3 input: {e["name"]}')
    return cores


def calculate_partial_core(helper, cores, partial_plan, partial_entries, rows):
    import numpy as np
    result = {}
    ref_cache = {}
    for r in rows:
        e = partial_entries[r['task_id']]
        k = target_of_entry(e)
        require(k in cores, f'no matching sequence-conditioned core definition: {k}')
        sites = list(cores[k])
        src = Path(e['source']).expanduser().resolve()
        if k not in ref_cache:
            ref_cache[k] = (helper.af3_ca_reference(src), helper.fixed_reference_atoms(src, sites))
        ref, ref_atoms = ref_cache[k]
        # Read the same archived AF3 prediction; the copied metadata selects
        # which heavy-atom coordinates to extract. No mutation of on-disk plan.
        entry = copy.deepcopy(e)
        entry['fixed_keys'] = [list(x) for x in sites]
        if 'focus_keys' in entry: entry['focus_keys'] = [list(x) for x in sites]
        coords, conf, _, _, _, atoms = helper.af3_read_prediction(partial_plan.parent/'result', entry, with_fixed_atoms=True)
        common = [tuple(x) for c in e['chains'] for x in c['keys'] if tuple(x) in ref]
        require(len(common)==int(number(r['af3_common_ca_n'])) and set(sites)<=set(common),
                f'core or AF3 residue mapping mismatch: {r["Protein"]}')
        require(len(set(common))==len(common) and all(x in coords for x in common), 'incomplete coordinate mapping')
        x = np.asarray([ref[i] for i in common], dtype=float)
        y = np.asarray([coords[i] for i in common], dtype=float)
        # Verify that this is the archived structure, not a different AF3 batch.
        tm, rmsd, lddt = helper.af3_ca_metrics(x,y)
        for name,value in [('caTM_fixed',tm),('caRMSD',rmsd),('ca_lDDT',lddt),
                           ('ca_pLDDT',float(np.mean([conf[i] for i in common])))]:
            require(abs(value-number(r[name]))<2e-4,
                    f'AF3 archive mismatch: {r["Protein"]}/{name}: {value} vs {r[name]}')
        bb = ('N','CA','C','O')
        X = np.asarray([ref_atoms[i]['atoms'][a] for i in sites for a in bb],float)
        Y = np.asarray([atoms[i][a] for i in sites for a in bb],float)
        def rms(d): return float(np.sqrt(np.mean(np.sum(d*d,axis=-1))))
        rg,tg = helper.rigid_fit(x,y)
        rl,tl = helper.rigid_fit(X,Y)
        pos = [common.index(i) for i in sites]
        xc,yc=x[pos],y[pos]
        upper=np.triu_indices(len(pos),1)
        dx=np.linalg.norm(xc[:,None,:]-xc[None,:,:],axis=-1)[upper]
        dy=np.linalg.norm(yc[:,None,:]-yc[None,:,:],axis=-1)[upper]
        local=[]
        for i in pos:
            dr=np.linalg.norm(x-x[i],axis=1); dp=np.linalg.norm(y-y[i],axis=1)
            mask=(dr<15)&(dr>0)
            delta=np.abs(dr[mask]-dp[mask])
            if len(delta): local.append(float(np.mean([np.mean(delta<t) for t in (.5,1.,2.,4.)])))
        require(local, f'no core lDDT neighbor pairs: {r["Protein"]}')
        v=dict(fixed_bb_rmsd=rms(Y@rl+tl-X),fixed_bb_global_rmsd=rms(Y@rg+tg-X),
               fixed_pair_distance_rmse=float(np.sqrt(np.mean((dx-dy)**2))),
               fixed_ca_lddt=float(np.mean(local)),fixed_ca_pLDDT=float(np.mean([conf[i] for i in sites])),
               focus_residue_count=len(sites))
        v['core_geometry_score']=100*bb_value(v)
        result[r['task_id']]=v
        print('Core geometry:',r['Protein'],f'{v["core_geometry_score"]:.3f}',flush=True)
    return result



def core_worker(args):
    helper_path, cores, partial_plan, partial_entries, rows = args
    return calculate_partial_core(load_helpers(helper_path),cores,partial_plan,partial_entries,rows)


def parallel_core(helper_path, cores, partial_plan, partial_entries, rows, workers):
    workers = min(workers, len(rows))
    require(workers>0,'no partial candidates')
    # Limit native BLAS threads: one process uses one allocated CPU.
    for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
        os.environ[k]='1'
    os.environ['CUDA_VISIBLE_DEVICES']=''
    print(f'[CORE] calculating {len(rows)} candidates, {workers} CPU worker(s)',flush=True)
    if workers==1:
        return core_worker((helper_path,cores,partial_plan,partial_entries,rows))
    tasks=[]
    for i in range(workers):
        chunk=rows[i::workers]
        tasks.append((helper_path,cores,partial_plan,{r['task_id']:partial_entries[r['task_id']] for r in chunk},chunk))
    result={}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(core_worker,tasks):
            result.update(part)
    require(len(result)==len(rows),'partial geometry incomplete')
    return result


def score_rows(mode, rows, comps, partial_core):
    weights=WEIGHTS[mode]
    require(abs(sum(weights.values())-1)<1e-12, 'weights must sum to one')
    scored=[]
    for src in rows:
        r=dict(src); comp=comps[r['task_id']]
        util={g:group_value(comp,g) for g in ('sequence','feasibility')}
        if mode==MODES[3]:
            util['structure']=global_value(r)
            v=partial_core[r['task_id']]
            util['motif']=v['core_geometry_score']/100
            for k,val in v.items(): r[k if k.startswith('core_') else 'core_'+k]=val
            for g in ('af3_free','native_free','self_consistency'):
                util[g]=group_value(comp,g)
        else:
            util['structure']=group_value(comp,'structure')
            if mode==MODES[0]:
                if r['task_id'] in partial_core:
                    v=partial_core[r['task_id']]
                    util['motif']=v['core_geometry_score']/100
                    for k,val in v.items(): r[k if k.startswith('core_') else 'core_'+k]=val
                else:
                    util['motif']=number(r['fixed_geometry_score'])/100
            else:
                util['motif']=group_value(comp,'motif')
        r['Old_Rank']=r.get('Rank',''); r['Old_Score']=number(r['Score']); r['Old_Score_basis']=r.get('Score_basis','')
        for g in weights:
            r['New_'+g+'_utility']=100*util[g]
            r['New_'+g+'_contribution']=100*weights[g]*util[g]
        r['Score']=sum(r['New_'+g+'_contribution'] for g in weights)
        r['Score_change']=r['Score']-r['Old_Score']
        r['Score_basis']='reweight-v4; archived utilities; AF3 global + 18-site geometry; heuristic'
        scored.append(r)
    # Score every candidate first. Rank and collapse identical sequences only
    # within the original target/condition cohort (single chain).
    def ranks(items):
        last=None; rank=None
        for i,r in enumerate(items,1):
            if r['Score']!=last: rank=i; last=r['Score']
            r['Rank']=rank
        return items
    by_target=defaultdict(list)
    for r in scored: by_target[(r['sample_id'],r['condition'])].append(r)
    allrows=[]; display=[]
    for key, candidates in sorted(by_target.items()):
        ordered=sorted(candidates,key=lambda r:(-r['Score'],r['Protein'],r['task_id']))
        ranks(ordered); allrows.extend(ordered)
        groups=defaultdict(list)
        for r in ordered: groups[r['Sequence']].append(r)
        retained=[]
        for members in groups.values():
            r=dict(members[0]); r['Model']=';'.join(dict.fromkeys(x['Model'] for x in members)); retained.append(r)
        display.extend(ranks(retained))
    return allrows,display


def write_tsv(p, rows):
    fields=list(dict.fromkeys(['Rank','Protein','Model','Sequence','Score','Old_Rank','Old_Score','Score_change'] + [k for r in rows for k in r]))
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fields,delimiter='\t',extrasaction='ignore');w.writeheader();w.writerows(rows)


def write_outputs(out, selected, scored, seqplan, pplan, fplan=None):
    report={}
    for mode,(allrows,display) in scored.items():
        write_tsv(out/f'{mode}_all_candidates.tsv',allrows)
        write_tsv(out/f'{mode}.tsv',display)
        bymodel=defaultdict(list)
        for r in allrows: bymodel[r['Model']].append(r['Score'])
        report[mode]=[dict(Model=m,n=len(v),mean_score=sum(v)/len(v),max_score=max(v)) for m,v in sorted(bymodel.items(),key=lambda p:-sum(p[1])/len(p[1]))]
    with (out/'reweight_audit.json').open('w',encoding='utf-8') as f:
        json.dump(dict(weights=WEIGHTS,global_weights=GLOBAL_WEIGHTS,core_backbone_weights=BB_WEIGHTS,
                       original_archives={m:str(p) for m,(p,_) in selected.items()},sequence_plan=str(seqplan),partial_plan=str(pplan),fixed_plan=str(fplan) if fplan else None,model_summary=report,scoring_version='reweight-v4',original_scores_verified=True,notes="Original available structure/motif/sequence/feasibility subweights preserved; missing fixed and partial 18-site backbone geometry recomputed; partial global uses documented default subweights."),f,ensure_ascii=False,indent=2)
    try:
        import pandas as pd
        with pd.ExcelWriter(out/'comparison_all_reweighted.xlsx',engine='openpyxl') as writer:
            for mode,(_,display) in scored.items():
                # Convert archived numeric columns from TSV strings to numbers.
                df=pd.DataFrame(display)
                for c in df.columns:
                    if c not in ('Protein','Sequence','Model','task_id','sample_id','condition','Score_basis','Old_Score_basis'):
                        nums=pd.to_numeric(df[c],errors='coerce')
                        if nums.notna().sum()==df[c].replace('',None).notna().sum(): df[c]=nums
                first=['Rank','Protein','Model','Sequence','Score','Old_Rank','Old_Score','Score_change']
                df=df[[*first,*[c for c in df if c not in first]]]
                df.to_excel(writer,sheet_name=mode,index=False)
            pd.DataFrame([dict(mode=m,**r) for m,rs in report.items() for r in rs]).to_excel(writer,sheet_name='model_summary',index=False)
    except ImportError as ex:
        print(f'Optional Excel export skipped ({ex}); full TSV files are available.',file=sys.stderr)
    for m,rs in report.items():
        print(m,[(r['Model'],round(r['mean_score'],2)) for r in rs])



def archived_fixed_core_available(rows):
    try:
        return all(int(number(r.get('focus_residue_count','')))==18 and
                   0<=number(r.get('fixed_geometry_score',''))<=100 and
                   abs(number(r['fixed_geometry_score'])/100-bb_value(r))<2e-5 for r in rows)
    except (ValueError,TypeError,KeyError,RuntimeError):
        return False


def validate_archived_groups(mode, rows, comps):
    for r in rows:
        c=comps[r['task_id']]
        for group in ('sequence','feasibility'): group_value(c,group)
        global_value(r)  # all four raw global metrics must be finite
        if mode==MODES[3]:
            for g in ('af3_free','native_free','self_consistency'): group_value(c,g)
        else:
            group_value(c,'structure')  # reuse archived subweights, rather than guess them
            if mode!=MODES[0]:
                motif=group_value(c,'motif')
                count=r.get('fixed_residue_count','')
                if count not in ('',None):
                    require(int(number(count))==18,f'wrong core count: {r["Protein"]}')
                reported=r.get('fixed_geometry_score','')
                if reported not in ('',None):
                    require(abs(number(reported)/100-motif)<2e-5,f'archived motif utility mismatch: {r["Protein"]}')


def write_job(path, root, args, selected, seqplan, pplan, cfg, fplan=None):
    account=args.account or cfg.get('account')
    require(isinstance(account,str) and account and not any(c.isspace() for c in account),
            'CPU DSUB account missing/invalid in partial run.json; specify --account ACCOUNT')
    path=path.expanduser().resolve()
    require(not path.exists(),f'job file already exists: {path}')
    logdir=root/'Log'/'reweight_cpu'; logdir.mkdir(parents=True,exist_ok=True)
    path.parent.mkdir(parents=True,exist_ok=True)
    cmd=[sys.executable,'-u',str(Path(__file__).resolve()),'--root',str(root),
         '--sequence-plan',str(seqplan),
         '--partial-plan',str(pplan),'--output',str(args.output.expanduser().resolve()),
         '--workers',str(args.workers)]
    if fplan: cmd += ['--fixed-plan',str(fplan)]
    for mode,(p,_) in selected.items(): cmd += ['--summary',mode+'='+str(p.parent)]
    lines=['#!/bin/bash','#DSUB -n B5_REWEIGHT_CPU','#DSUB -N 1','#DSUB -A '+account,
           f'#DSUB -R "cpu={args.workers};mem={args.mem}"',
           '#DSUB -oo '+str(logdir/'reweight_%J.out'),'#DSUB -eo '+str(logdir/'reweight_%J.err'),
           'set -euo pipefail','cd '+shlex.quote(str(root)),
           'export CUDA_VISIBLE_DEVICES=""',
           'export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1',
           'exec '+' '.join(shlex.quote(x) for x in cmd)]
    # Exclusive creation, never overwrite an earlier job script.
    with path.open('x',encoding='utf-8') as f: f.write('\n'.join(lines)+'\n')
    path.chmod(0o750)
    print('[CPU JOB READY]',path,flush=True)
    print('Submit manually: dsub -s '+shlex.quote(str(path)),flush=True)
    print('Scheduler logs:',logdir,flush=True)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--root',type=Path,default=Path('.'))
    a.add_argument('--helper',type=Path,help=argparse.SUPPRESS)  # accepted for old commands; unused
    a.add_argument('--summary',action='append',default=[],metavar='MODE=DIR')
    a.add_argument('--sequence-plan',type=Path)
    a.add_argument('--partial-plan',type=Path)
    a.add_argument('--fixed-plan',type=Path,help='override AF3 plan if fixed-backbone core needs calculation')
    a.add_argument('--output',type=Path,default=Path('reweighted_v4'))
    a.add_argument('--workers',type=int,default=1,help='CPU processes; request at least this many CPUs')
    a.add_argument('--mem',type=int,default=16000,help='DSUB mem allocation (as in project scheduler scripts)')
    a.add_argument('--account',help='override account from partial run.json for CPU job')
    opts=a.add_mutually_exclusive_group()
    opts.add_argument('--check',action='store_true',help='validate archives and AF3 plans; check one partial structure per model; no new prediction or output')
    opts.add_argument('--write-job',type=Path,metavar='JOB.dsub',help='preflight then write a CPU job, without submission')
    args=a.parse_args()
    root=args.root.expanduser().resolve(); require(root.is_dir(),f'project root not found: {root}'); os.chdir(root)
    require(args.workers>=1 and args.mem>0,'workers and mem must be positive')
    for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
        os.environ[k]='1'
    load_helpers()
    for module in ('pandas','openpyxl'):
        try: __import__(module)
        except ImportError as exc: raise RuntimeError(f'Missing {module} in {sys.executable}; Excel output requires it.') from exc
    explicit={}
    for item in args.summary:
        m,sep,p=item.partition('='); require(sep and m in MODES and p and m not in explicit,f'invalid or duplicate --summary: {item}'); explicit[m]=p
    out=args.output.expanduser().resolve()
    require(not out.exists(),f'output already exists; choose another --output: {out}')
    require(all(abs(sum(w.values())-1)<1e-12 for w in WEIGHTS.values()),'invalid weights')
    print('[1/4] Loading current archives (no recursive scan)',flush=True)
    selected=select_archives(root,explicit)
    groups={}; configs={}
    for mode,(p,rows) in selected.items():
        require(all(';' not in r['Sequence'] and ':' not in r['Sequence'] for r in rows),'expected single-chain sequences')
        groups[mode]=group_components(p,rows)
        validate_archived_groups(mode,rows,groups[mode])
        configs[mode]=get_config(root,mode,p)
        print(f'  {mode}: {len(rows)} candidates; archived score verified; {p}',flush=True)
    print('[2/4] Locating AF3 plans from current run manifests',flush=True)
    sp,srows=selected[MODES[1]]; pp,prows=selected[MODES[3]]
    seqplan,seqentries=choose_plan(MODES[1],srows,root,sp,configs[MODES[1]],args.sequence_plan)
    pplan,pentries=choose_plan(MODES[3],prows,root,pp,configs[MODES[3]],args.partial_plan)
    cores=get_cores(seqentries,pentries)
    # Check that the sequence-conditioned reference definition is the same as
    # the sidechain-conditioned one whenever it is recorded in the run manifest.
    restrictions=configs[MODES[2]].get('restrictions',{})
    for (sid,_),sites in cores.items():
        if sid in restrictions:
            require({tuple(x['key']) for x in restrictions[sid]}==set(sites),f'core site definitions differ in sidechain mode: {sid}')
    fp,frows=selected[MODES[0]]
    fplan=None; fentries=None; fcores=None
    if archived_fixed_core_available(frows):
        print('  fixed_backbone: reuse complete 18-site geometry',flush=True)
    else:
        print('  fixed_backbone: archived 18-site geometry incomplete; recomputing from existing AF3',flush=True)
        fplan,fentries=choose_plan(MODES[0],frows,root,fp,configs[MODES[0]],args.fixed_plan)
        fcores=get_cores(seqentries,fentries)
    print('  sequence plan:',seqplan,flush=True)
    print('  partial plan: ',pplan,flush=True)
    if fplan: print('  fixed plan:   ',fplan,flush=True)
    print('  verified core definitions:',len(cores),'target(s)',flush=True)
    todo={MODES[3]:(cores,pplan,pentries,prows)}
    if fplan: todo[MODES[0]]=(fcores,fplan,fentries,frows)
    if args.check or args.write_job:
        print('[PRECHECK] Reading an existing AF3 structure per model in each mode requiring core calculation',flush=True)
        for mode,(site_map,plan,entries,rows) in todo.items():
            examples={}
            for row in rows: examples.setdefault((row['sample_id'],row['Model']),row)
            calculate_partial_core(load_helpers(),site_map,plan,entries,list(examples.values()))
        print('[PRECHECK OK] archived scores and representative geometry verified; no predictions run',flush=True)
        if args.check: return
        write_job(args.write_job,root,args,selected,seqplan,pplan,configs[MODES[3]],fplan); return
    print('[3/4] Computing missing core geometry (CPU only)',flush=True)
    calculated={}
    for mode,(site_map,plan,entries,rows) in todo.items():
        print('  Mode:',mode,flush=True)
        calculated[mode]=parallel_core(None,site_map,plan,entries,rows,args.workers)
    scored={m:score_rows(m,selected[m][1],groups[m],calculated.get(m,{})) for m in MODES}
    print('[4/4] Writing new comparison tables',flush=True)
    out.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.'+out.name+'.tmp-',dir=out.parent))
    try:
        write_outputs(staging,selected,scored,seqplan,pplan,fplan)
        require(not out.exists(),f'output appeared during calculation: {out}')
        staging.rename(out)
    except BaseException:
        shutil.rmtree(staging,ignore_errors=True); raise
    print('Completed:',out,flush=True)


if __name__=='__main__':
    main()
