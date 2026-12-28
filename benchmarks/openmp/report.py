"""Check sweep integrity and create summary.csv and the scientific figure."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent


def summarize(files):
    groups = defaultdict(list)
    for path in files:
        paired = defaultdict(dict)
        with path.open() as f:
            for r in csv.DictReader(f):
                key = (r['model'], int(r['cells']), int(r['rep']))
                t = int(r['threads'])
                if t in paired[key]:
                    raise ValueError(f'{path} duplicate: {key}, {t}')
                paired[key][t] = r
        for (model, cells, _), runs in paired.items():
            baseline = runs[0]
            for t, r in runs.items():
                groups[model, cells, t].append((r, baseline))
    digest = {}
    for (model, cells, threads), records in sorted(groups.items()):
        for r, ref in records:
            key = model, cells
            if digest.setdefault(key, ref['digest']) != r['digest'] or ref['steps'] != r['steps']:
                raise ValueError(f'Result mismatch for {key} at {threads} threads')
        result = dict(model=model, cells=cells, threads=threads, repeats=len(records))
        for field in ('solve_s', 'rhs_us'):
            times = [float(r[field]) for r, _ in records]
            base = [float(ref[field]) for _, ref in records]
            ratios = [a/b for a, b in zip(base, times)]
            result[field] = round(median(times), 7)
            result[field+'_base'] = round(median(base), 7)
            result[field+'_speedup'] = round(median(base)/median(times), 5)
            result[field+'_paired_median'] = round(median(ratios), 5)
            result[field+'_wins'] = sum(x > 1 for x in ratios)
        yield result


def figure(rows, path):
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), layout='constrained')
    for ax, metric, title in zip(axes, ('solve_s', 'rhs_us'),
                                 ('Интегрирование CVODE', 'Один вызов pellet_rhs на конечном состоянии')):
        ax.axhline(1, ls='--', color='#526274', lw=1.3, label='Без OpenMP')
        for t, color, marker in [(2, '#9270ba', 's'), (4, '#1263aa', 'o'), (6, '#ce5729', '^')]:
            values = [r for r in rows if r['model'] == 'V2.1' and r['threads'] == t]
            if values:
                ax.plot([r['cells'] for r in values], [r[metric+'_speedup'] for r in values],
                        marker=marker, lw=2, color=color, label=f'{t} '+('потока' if t < 5 else 'потоков'))
        ax.spines[['top', 'right']].set_visible(False)
        ax.set_xscale('log', base=2)
        ax.set_xticks([100, 200, 300, 400, 500, 600, 800, 1200, 1600, 3200],
                      labels='100 200 300 400 500 600 800 1200 1600 3200'.split())
        ax.set_ylabel('Ускорение, раз')
        ax.set_title(title, loc='left', weight='bold')
        ax.grid(axis='y', alpha=.18)
        ax.set_axisbelow(True)
    axes[0].legend(ncol=4, frameon=False, loc='lower right')
    axes[1].set_xlabel('Число радиальных ячеек')
    fig.suptitle('V2.1  /  Ленточный решатель  /  Intel Core i5-11260H', weight='bold', fontsize=15)
    fig.savefig(path, dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', nargs='?', type=Path, default=HERE / 'measured')
    folder = parser.parse_args().directory
    rows = list(summarize([folder / name for name in ('grid.csv', 'refine.csv', 'v1.csv')]))
    with (folder / 'summary.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    figure(rows, folder / 'speedup.png')
