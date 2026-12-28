"""Run from this project after building the profiling targets."""
import csv
import hashlib
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / 'build'
CONFIG = HERE.parent / 'openmp'
SECTIONS = 'total cvode snapshot profiles observe lu solve matrix jac rhs jac_rhs'.split()
CASES = [
    ('V2.1', 100, 'dense', 'OFF', 5),
    ('V2.1', 100, 'band', 'OFF', 5),
    ('V2.1', 100, 'band', 'row', 5),
    ('V2.1', 100, 'band', 'OFF', 3600),
    ('V2.1', 100, 'band', 'ON', 3600),
    ('V2.1', 600, 'band', 'OFF', 3600),
    ('V2.1', 600, 'band', 'ON', 3600),
    ('V2.1', 1600, 'band', 'OFF', 3600),
    ('V2.1', 1600, 'band', 'ON', 3600),
    ('V2.1', 3200, 'band', 'OFF', 3600),
    ('V2.1', 3200, 'band', 'ON', 3600),
    ('V1', 100, 'dense', 'OFF', 5),
    ('V1', 100, 'band', 'OFF', 5),
    ('V1', 100, 'band', 'row', 5),
]


def run(case, out, plain=False):
    model, n, solver, mode, interval = case
    suffix = '.exe' if os.name == 'nt' else ''
    exe = BUILD / ('hpc-OFF' if plain else 'prof-'+mode) / ('hydroiso_v1'+suffix)
    env = dict(os.environ, OMP_NUM_THREADS='4', OMP_DYNAMIC='FALSE',
               OPENBLAS_NUM_THREADS='1', OMP_WAIT_POLICY='ACTIVE')
    cmd = [exe, 'simulate', '--config', CONFIG/(model+'.nml'), '--output', out,
           '--radial-cells', str(n), '--linear-solver', solver, '--output-interval', str(interval)]
    t = perf_counter()
    p = subprocess.run(cmd, env=env, text=True, capture_output=True)
    wall = round(perf_counter()-t, 7)
    if p.returncode:
        raise RuntimeError(f'{case} {p.stdout} {p.stderr}')
    timers = {k: (float(s), int(c)) for k, s, c in re.findall(r'timer (\w+) ([\d.]+) (\d+)', p.stdout)}
    if not plain:
        if set(timers) != set(SECTIONS) or timers['snapshot'][1] != 3600//interval+1:
            raise ValueError(timers)
        for key, subset in [('total', ['cvode','observe','snapshot']), ('snapshot', ['profiles']),
                            ('cvode', ['lu','solve','matrix','jac','rhs']), ('jac', ['jac_rhs'])]:
            if timers[key][0] < sum(timers[s][0] for s in subset):
                raise ValueError('Timer nesting error')
    digest = hashlib.sha256()
    for path in sorted(out.glob('*.csv')):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return wall, timers, digest.hexdigest(), (out/'profiles.csv').stat().st_size


def main():
    directory = Path(sys.argv[1])
    directory.mkdir(exist_ok=True, parents=True)
    refs = {}
    rng = random.Random(631)
    with (directory/'runs.csv').open('x', newline='') as f, tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['model','cells','solver','mode','interval','rep','wall_s','bytes','digest'] +
                        [k+'_s' for k in SECTIONS] + [k+'_calls' for k in SECTIONS])
        def record(case, rep, plain=False):
            model, n, solver, mode, interval = case
            out = Path(tmp)/model
            out.mkdir(exist_ok=True)
            wall, timers, digest, size = run(case, out, plain)
            key = model, n, solver, interval
            if refs.setdefault(key, digest) != digest:
                raise ValueError(f'CSV mismatch {case}')
            tag = 'plain' if plain else mode
            writer.writerow([model,n,solver,tag,interval,rep,wall,size,digest] +
                            [timers.get(k, ('',''))[i] for i in [0,1] for k in SECTIONS])
            f.flush()
            print(rep, key, tag, wall, timers.get('cvode'), flush=True)

        for mode in ('ON', 'OFF', 'row'):
            warm = Path(tmp)/'warm'
            warm.mkdir(exist_ok=True)
            run(('V2.1',100,'band',mode,3600), warm)
        for rep in range(1,4):
            order = CASES.copy()
            rng.shuffle(order)
            for case in order:
                record(case, rep)
        for i in (0,1,7,11,12):
            record(CASES[i], 0, plain=True)


if __name__ == '__main__':
    main()
