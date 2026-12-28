"""Run from the repository root after building build/hpc-{OFF,ON}. Python 3.10+."""
import argparse
import csv
import hashlib
import math
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIELDS = 'model cells rep threads solve_s rhs_us steps max_balance digest'.split()


def run(model, cells, threads, out, solver='band', interval=3600):
    exe = ROOT / 'build' / ('hpc-ON' if threads else 'hpc-OFF') / 'hydroiso_v1'
    if os.name == 'nt':
        exe = exe.with_suffix('.exe')
    env = dict(os.environ, OMP_DYNAMIC='FALSE', OMP_NUM_THREADS=str(threads or 1),
               OPENBLAS_NUM_THREADS='1', OMP_WAIT_POLICY='ACTIVE')
    cmd = [exe, 'simulate', '--config', HERE / f'{model}.nml', '--output', out,
           '--radial-cells', str(cells), '--output-interval', str(interval),
           '--linear-solver', solver, '--benchmark', 'on']
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if proc.returncode:
        raise RuntimeError(f'{cmd}\n{proc.stdout}\n{proc.stderr}')

    def get(label):
        return re.search(label + r'\s*([\d.]+)', proc.stdout)[1]

    if int(get('omp_threads=')) != threads:
        raise RuntimeError('Unexpected OpenMP team size or wrong build')
    digest = hashlib.sha256()
    for name in ['profiles', 'performance', 'averages', 'surface_fluxes', 'balance_residuals']:
        data = (out / f'{name}.csv').read_bytes()
        if re.search(rb'nan|inf', data, re.I):
            raise ArithmeticError(name)
        digest.update(data)
    with (out / 'balance_residuals.csv').open() as f:
        rows = csv.reader(f)
        next(rows)
        residual = max(abs(float(x)) for row in rows for x in row[1:])
    if not math.isfinite(residual) or residual > 1e-8:
        raise ArithmeticError(residual)
    return [get('solve_s='), get('rhs_us='), get('CVODE steps:'), residual, digest.hexdigest()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--models', nargs='+', default=['V2.1'], choices=['V1', 'V2.1'])
    parser.add_argument('--cells', nargs='+', type=int, default=[100, 200, 400, 800, 1600, 3200])
    parser.add_argument('--threads', nargs='+', type=int, default=[0, 1, 2, 4, 6])
    parser.add_argument('--reps', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT / 'build' / 'sweep.csv')
    args = parser.parse_args()
    rng = random.Random(631)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as tmp, args.output.open('x', newline='') as f:
        out = Path(tmp)
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(FIELDS)
        for threads in args.threads:
            run(args.models[0], 100, threads, out)
        for model in args.models:
            for cells in args.cells:
                for rep in range(1, args.reps+1):
                    order = args.threads.copy()
                    rng.shuffle(order)
                    for threads in order:
                        result = run(model, cells, threads, out)
                        writer.writerow([model, cells, rep, threads, *result])
                        f.flush()
                        print(model, cells, rep, threads, *result[:3], flush=True)


if __name__ == '__main__':
    main()
