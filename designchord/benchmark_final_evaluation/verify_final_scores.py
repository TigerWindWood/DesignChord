#!/usr/bin/env python3
"""Verify the final workbook's weights, row scores, ranking and model summaries."""
import argparse
import csv
import json
import math
from pathlib import Path
from collections import defaultdict

MODES=('fixed_backbone','sequence_conditioned','sidechain_conditioned','partial_backbone')
WEIGHTS={**{m:dict(structure=.30,motif=.30,sequence=.20,feasibility=.20) for m in MODES[:3]},
         MODES[3]:dict(structure=.20,motif=.20,af3_free=.20,native_free=.05,self_consistency=.05,sequence=.15,feasibility=.15)}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def val(x):
    v=float(x)
    require(math.isfinite(v),f'nonfinite value: {x!r}')
    return v


def check_rows(rows, mode):
    groups=defaultdict(list)
    maxerr=0.0
    for r in rows:
        score=val(r['Score'])
        terms=[]
        for k,w in WEIGHTS[mode].items():
            utility=val(r[f'New_{k}_utility'])
            contribution=val(r[f'New_{k}_contribution'])
            require(-1e-6 <= utility <= 100+1e-6, f'invalid utility: {mode}/{r["Protein"]}/{k}')
            err=abs(contribution-utility*w)
            require(err<1e-6, f'weight mismatch: {mode}/{r["Protein"]}/{k}: {err}')
            maxerr=max(maxerr,err)
            terms.append(contribution)
        err=abs(score-sum(terms)); maxerr=max(maxerr,err)
        require(err<1e-6, f'score mismatch: {mode}/{r["Protein"]}: {err}')
        groups[(r.get('sample_id'),r.get('condition'))].append(r)
    require(rows, f'empty sheet: {mode}')
    for key, cohort in groups.items():
        last=None; rank=None
        for i,r in enumerate(cohort,1):
            s=val(r['Score'])
            require(last is None or s<=last+1e-9,f'unsorted score: {mode}/{key}')
            if last is None or abs(s-last)>1e-10:
                rank=i
            require(val(r['Rank'])==rank or (last is not None and abs(s-last)<=1e-10 and val(r['Rank'])==i),f'rank mismatch: {mode}/{r["Protein"]}')
            last=s
    return maxerr


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dir',type=Path,default=Path('final_evaluation'))
    p.add_argument('--workbook',type=Path,help='verify a standalone workbook (without archived TSV and audit checks)')
    a=p.parse_args()
    from openpyxl import load_workbook
    book=a.workbook or a.dir/'comparison_all_reweighted.xlsx'
    if not a.workbook:
        audit=json.loads((a.dir/'reweight_audit.json').read_text(encoding='utf-8'))
        require(audit['weights']==WEIGHTS,'audit weights mismatch')
        require(audit['original_scores_verified'] is True,'original-score verification absent')
    wb=load_workbook(book, read_only=True, data_only=True)
    expected={}; total=0; maxerr=0.0
    try:
        for mode in MODES:
            rows=wb[mode].values; headers=next(rows); data=[dict(zip(headers,row)) for row in rows]
            error=check_rows(data,mode); total+=len(data); maxerr=max(maxerr,error)
            if a.workbook:
                # Workbook may have deduplicated rows; counts in model_summary refer to all original candidates.
                counts=defaultdict(list)
                for r in data:
                    counts[r['Model']].append(val(r['Score']))
                expected[mode]=counts
            else:
                with (a.dir/f'{mode}_all_candidates.tsv').open(encoding='utf-8-sig',newline='') as f:
                    allrows=list(csv.DictReader(f,delimiter='\t'))
                maxerr=max(maxerr,check_rows(allrows,mode))
                counts=defaultdict(list)
                for r in allrows:
                    counts[r['Model']].append(val(r['Score']))
                expected[mode]=counts
                with (a.dir/f'{mode}.tsv').open(encoding='utf-8-sig',newline='') as f:
                    display=list(csv.DictReader(f,delimiter='\t'))
                require(len(display)==len(data),'display TSV / workbook count mismatch: '+mode)
                for t,r in zip(display,data):
                    require(t['task_id']==str(r['task_id']) and abs(val(t['Score'])-val(r['Score']))<1e-8,'display TSV / workbook mismatch: '+mode)
            print(f'{mode}: {len(data)} displayed candidates; weights, scores and ranks OK; max error {error:.3g}')
        rows=wb['model_summary'].values; keys=next(rows); summary=[dict(zip(keys,row)) for row in rows]
        # Verify summary for modes without sequence collapse (or with complete all-candidate TSV).
        for mode in MODES:
            actual=[r for r in summary if r['mode']==mode]
            counts=expected[mode]
            if a.workbook and (any(';' in str(m) for m in counts) or sum(map(len,counts.values()))!=sum(int(r['n']) for r in actual)):
                print(f'{mode}: skipped independent model-summary check (display rows may be deduplicated)')
                continue
            require(set(counts)=={r['Model'] for r in actual},'model summary labels mismatch: '+mode)
            for r in actual:
                scores=counts[r['Model']]
                require(int(r['n'])==len(scores) and abs(val(r['mean_score'])-sum(scores)/len(scores))<1e-6 and abs(val(r['max_score'])-max(scores))<1e-6,'model summary mismatch: '+mode+'/'+r['Model'])
        print(f'PASS: {total} displayed candidates, maximum absolute score/contribution error {maxerr:.3g}')
    finally:
        wb.close()


if __name__=='__main__':
    main()
