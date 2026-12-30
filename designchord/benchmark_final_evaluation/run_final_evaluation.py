#!/usr/bin/env python3
"""Preflight, create and optionally submit the CPU-only final scoring job."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def absolute(root, value):
    p = Path(value).expanduser()
    return (p if p.is_absolute() else root / p).resolve()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', default='.')
    p.add_argument('--output', default='final_evaluation')
    p.add_argument('--workers', type=int, default=10)
    p.add_argument('--mem', type=int, default=16000)
    p.add_argument('--job', help='CPU job script path; default <output>_cpu.dsub')
    p.add_argument('--account')
    p.add_argument('--prepare-only', action='store_true', help='preflight and write job script, but do not submit')
    a = p.parse_args()
    root = Path(a.root).expanduser().resolve()
    if not root.is_dir() or a.workers < 1 or a.mem < 1:
        p.error('valid project root and positive CPU/memory requests required')
    output = absolute(root, a.output)
    job = absolute(root, a.job) if a.job else output.with_name(output.name + '_cpu.dsub')
    receipt = job.with_suffix(job.suffix + '.submit.json')
    for f in (output, job, receipt):
        if f.exists() or f.is_symlink():
            p.error(f'refusing to reuse an existing output/job/receipt: {f}')
    scorer = Path(__file__).resolve().with_name('005_final_score.py')
    if not scorer.is_file():
        p.error(f'missing scoring code: {scorer}')
    dsub = None if a.prepare_only else shutil.which('dsub')
    if not a.prepare_only and not dsub:
        p.error('dsub unavailable; use --prepare-only or run the scorer on a CPU node')
    cmd = [sys.executable, '-u', str(scorer), '--root', str(root),
           '--output', str(output), '--workers', str(a.workers), '--mem', str(a.mem),
           '--write-job', str(job)]
    if a.account:
        cmd += ['--account', a.account]
    # The validated v4 preflight checks actual archives, task identities and AF3 files.
    subprocess.run(cmd, cwd=root, check=True)
    if a.prepare_only:
        return 0
    if not job.is_file():
        raise RuntimeError(f'preflight did not create the expected job script: {job}')
    # Record an intent before submission; an ambiguous response must never trigger a retry.
    submit_cmd = [dsub, '-s', str(job)]
    with receipt.open('x', encoding='utf-8') as f:
        json.dump({'status': 'SUBMITTING', 'command': submit_cmd, 'output': str(output)}, f, indent=2)
    result = subprocess.run(submit_cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout, end='', flush=True)
    found = re.search(r'^\s*(\d+)\s+submit job successfully', result.stdout, re.M | re.I)
    jobid = found.group(1) if found and result.returncode == 0 else None
    record = {'status': 'SUBMITTED' if jobid else 'UNCONFIRMED', 'job_id': jobid,
              'command': submit_cmd, 'output': str(output), 'returncode': result.returncode,
              'scheduler_response': result.stdout}
    tmp = receipt.with_name(receipt.name + '.tmp')
    with tmp.open('x', encoding='utf-8') as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    os.replace(tmp, receipt)
    if not jobid:
        print(f'Submission not confirmed. Inspect djob and {receipt}; do not submit again blindly.', file=sys.stderr)
        return 2
    print(f'JOBID: {jobid}\nSubmission receipt: {receipt}\nOutput after completion: {output}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
