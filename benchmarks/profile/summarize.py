"""Aggregate exclusive wall times. Subtract nested operations before aggregation."""
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

folder = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'measured'
groups = defaultdict(list)
fingerprints = {}
with (folder/'runs.csv').open() as f:
    for r in csv.DictReader(f):
        key = tuple(r[k] for k in ('model','cells','solver','interval'))
        if fingerprints.setdefault(key,r['digest']) != r['digest']:
            raise ValueError(f'Inconsistent output {key}')
        if r['mode']=='plain':
            continue
        d = {k:float(v) for k,v in r.items() if k.endswith('_s') or k.endswith('_calls')}
        d['other_cvode_s'] = d['cvode_s']-sum(d[k+'_s'] for k in ['rhs','jac','matrix','lu','solve'])
        d['other_snapshot_s'] = d['snapshot_s']-d['profiles_s']
        d['other_process_s'] = d['wall_s']-d['cvode_s']-d['snapshot_s']-d['observe_s']
        if min(d.values()) < 0:
            raise ValueError('Overlapping timers')
        groups[key+(r['mode'],)].append(d)

phases = ['profiles','other_snapshot','observe','cvode','other_process']
internal = ['solve','lu','matrix','jac','rhs','other_cvode']
summary = {}
for key, data in groups.items():
    if len(data)!=3:
        raise ValueError(f'Incomplete {key}')
    # Ratios of summed times make every stack add to exactly 100%.
    row = {k:round(median(x[k] for x in data),8) for k in data[0]}
    for names, denom in [(phases,'wall'),(internal,'cvode')]:
        for k in names:
            row[k+'_pct'] = round(100*sum(x[k+'_s'] for x in data)/sum(x[denom+'_s'] for x in data),3)
    summary[key] = row
with (folder/'summary.csv').open('w',newline='') as f:
    writer = csv.writer(f,lineterminator='\n')
    writer.writerow(['model','cells','solver','interval','mode',*row.keys()])
    for k,d in sorted(summary.items()):
        writer.writerow([*k,*d.values()])

with (folder/'kernels.csv').open() as f:
    kernels = defaultdict(list)
    for r in csv.DictReader(f):
        kernels[int(r['cells']),r['kernel']].append(float(r['us']))
with (folder/'kernel_summary.csv').open('w',newline='') as f:
    writer = csv.writer(f,lineterminator='\n')
    writer.writerow(['cells','kernel','median_us','min_us','max_us'])
    for k,a in sorted(kernels.items()):
        writer.writerow([*k, median(a), min(a), max(a)])

def get(n=100, solver='band', interval=3600, mode='OFF'):
    return summary['V2.1',str(n),solver,str(interval),mode]

fig, (a,b) = plt.subplots(2,1,figsize=(11,7.3),gridspec_kw={'height_ratios':[3,5]})
fig.subplots_adjust(left=.215,right=.958,top=.88,bottom=.19,hspace=.91)
fig.suptitle('V2.1    /    Профиль времени Fortran', x=.035, y=.985, ha='left', weight='bold', fontsize=17)
def stack(ax, data, labels, fields, legend, colors, unit, title, relative):
    ax.set_title(title,loc='left',fontsize=12,weight='bold',pad=11)
    pos = [0.]*len(data)
    for name,label,color in zip(fields,legend,colors,strict=True):
        widths = [r[name+('_pct' if relative else '_mean')] for r in data]
        ax.barh(range(len(data)),widths,left=pos,height=.64,color=color,label=label)
        for i,width in enumerate(widths):
            if (relative and width>=7.0) or (not relative and width>=.56):
                txt = f'{width:.0f}%' if relative else f'{width:.2f}'.replace('.',',')
                ax.text(pos[i]+width/2,i,txt,ha='center',va='center',fontsize=10,color='white',weight='bold')
            pos[i] += width
    ax.set_yticks(range(len(labels)),labels)
    ax.invert_yaxis()
    ax.set_xlim(0,max(pos)*1.01)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0,pad=6)
    ax.set_xlabel(unit,loc='right',labelpad=2)
    ax.legend(loc='upper left',bbox_to_anchor=(-.01,-.225 if relative else -.365),ncol=3,frameon=False,fontsize=9)
    ax.grid(axis='x',alpha=.15)
    ax.set_axisbelow(True)

data=[get(solver='dense',interval=5),get(interval=5),get(interval=5,mode='row')]
# Use arithmetic mean for absolute durations, not median total times times shares.
for k,v in summary.items():
    if v in data:
        for field in phases:
            v[field+'_mean'] = sum(d[field+'_s'] for d in groups[k])/len(groups[k])
stack(a,data,['Dense','Band','Band + запись строкой'],phases,
      ['Профили CSV','Прочие данные среза','Расчёт показателей','CVODE','Остальное'],
      ['#b95624','#d8934a','#5f9e9d','#23558a','#a2abba'],'с',
      'Весь запуск  ·  100 ячеек, 721 срез  ·  среднее время',False)
stack(b,[get(solver='dense',interval=5),get(interval=5),get(600),get(1600),get(3200),get(3200,mode='ON')],
      ['Dense  /  100','Band  /  100','Band  /  600','Band  /  1 600','Band  /  3 200','Band  /  3 200, 4 потока'],
      internal,['Решение по LU','LU-разложение','Операции с матрицей','Якобиан вместе с RHS','Прочие вызовы RHS','Остальное в CVODE'],
      ['#1e507e','#427dab','#8ab4cc','#9a4f90','#15756e','#637284'],'%',
      'Только интегрирование  ·  доля времени CVODE',True)
fig.savefig(folder/'profile.png',dpi=150)
