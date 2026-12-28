"""Numerical regression for both models, including transient samples and consumption."""
import csv
from math import isclose, isfinite
from pathlib import Path
import tempfile

from sweep import ROOT, run


def compare(first, second, name, skip, atol):
    with (first / name).open() as a, (second / name).open() as b:
        x, y = csv.reader(a), csv.reader(b)
        if next(x) != next(y):
            raise ValueError(f'{name} header mismatch')
        maximum = 0.0
        count = 0
        for row, other in zip(x, y, strict=True):
            count += 1
            if row[:skip] != other[:skip]:
                raise ValueError(f'{name} coordinates mismatch')
            end = 4 if name == 'performance.csv' else None
            for v, w in zip(row[skip:end], other[skip:end], strict=True):
                v, w = float(v), float(w)
                if not (isfinite(v) and isfinite(w) and isclose(v, w, abs_tol=atol, rel_tol=1e-7)):
                    raise ValueError(f'{name} row {count}: {v}, {w}')
                maximum = max(maximum, abs(v-w))
        if not count:
            raise ValueError(f'{name} empty')
    return maximum


def check():
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as tmp:
        dense, band, threaded = [Path(tmp) / s for s in ('dense', 'band', 'parallel')]
        for p in (dense, band, threaded):
            p.mkdir()
        for model in ('V1', 'V2.1'):
            for cells in (2, 100):
                run(model, cells, 0, dense, 'dense', 30)
                a = run(model, cells, 0, band, 'band', 30)
                b = run(model, cells, 4, threaded, 'band', 30)
                if a[-1] != b[-1] or a[2] != b[2]:
                    raise ValueError(f'{model}, {cells} cells: parallel result mismatch')
                print(model, cells, 'serial/parallel identical, max abs dense vs band:')
                for name, skip, tol in [('profiles', 3, 1e-7), ('averages', 1, 1e-7),
                                        ('surface_fluxes', 1, 1e-11), ('performance', 1, 1e-8)]:
                    diff = compare(dense, band, name+'.csv', skip, tol)
                    print(name, f'{diff:.4g}')


if __name__ == '__main__':
    check()
