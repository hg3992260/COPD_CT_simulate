"""Paired aggregation. Never replace an unmeasured field with zero."""
import csv,json,sys,collections
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parent
base=root/'results'/'grid_study'
cohort=root/'results'/'JNDX'
def read(path):return json.loads(path.read_text(encoding='utf8'))
def write(name,rows):
    with (base/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def delta(x,y):return None if x is None or y is None else y-x
def compare(c,r,k,values,meta):
    a,b,h=values
    group,label,u,reason=meta
    diff=delta(a,b);opt=delta(a,h)
    # HU do not have a meaningful ratio scale. Use percentage points for proportions.
    rel=diff/a*100 if a and a>0 and diff!=None and u not in ['%','HU','pp','层'] and k not in ('R2','Slope','Intercept') else None
    status='可配对' if diff!=None else '原始或标准无合格空气块' if k=='Noise' else reason
    if k=='ESMlevel':status='坐标索引，不能直接解释为解剖位移'
    if k=='Spacing':status='预处理设定'
    if k=='SliceThickness':status='原扫描标签'
    if k=='Noise' and diff!=None:status='固定像素窗，物理位置随网格改变'
    return dict(case=c,region=r,group=group,key=k,name=label,unit=u,native=a,standard=b,delta=diff,abs_delta=abs(diff) if diff!=None else None,relative_pct=rel,mapped=h,mapped_delta=opt,status=status)
def aggregate(rows):
    by=collections.defaultdict(list)
    for r in rows:by[r['key']].append(r)
    out=[]
    for k,rr in by.items():
        v=[r for r in rr if r['delta']!=None and r['mapped_delta']!=None]
        if not v:
            out.append(dict(key=k,name=rr[0]['name'],unit=rr[0]['unit'],n=0,status=rr[0]['status']))
            continue
        x,y,z=[np.array([r[key] for r in v]) for key in ('native','standard','mapped')]
        out.append(dict(key=k,name=v[0]['name'],unit=v[0]['unit'],n=len(v),native_mean=x.mean(),grid_mean=y.mean(),bias=(y-x).mean(),mae=abs(y-x).mean(),median_delta=np.median(y-x),max_abs=abs(y-x).max(),worst=v[int(abs(y-x).argmax())]['case'],mapped_mean=z.mean(),mapped_bias=(z-x).mean(),mapped_mae=abs(z-x).mean(),mapped_max_abs=abs(z-x).max(),status='全部可配对' if len(v)==len(rr) else '部分缺测'))
    return out
def collect(partial=False):
    with (cohort/'availability.csv').open(encoding='utf-8-sig') as f:
        md={(r['病例'],r['字段']):(r['组'],r['名称'],r['单位'],r['验证方式']) for r in csv.DictReader(f)}
    allrows=[];regional=[];factors=[];curves={};sensitivity=[];branches=[]
    for p in sorted(cohort.glob('CASE_??')):
        c=p.name;task=base/c
        if partial and not (task/'checks.json').exists():continue
        assert read(task/'checks.json')['valid']
        results=[read(folder/'result.json') for folder in [p,task,task/'mapped']]
        data=[r['data'] for r in results]
        reg='whole_lung'
        wh=[r[reg] for r in data]
        keys=[k for case,k in md if case==c]
        assert len(keys)==167 and not set().union(*(set(r) for r in wh))-set(keys)
        for k in keys:allrows.append(compare(c,reg,k,[r.get(k) for r in wh],md[c,k]))
        for region in data[0]:
            for k in data[0]['left_lung']:
                regional.append(compare(c,region,k,[r[region].get(k) for r in data],md[c,k]))
        for k in ('length','tortuosity','LA','WA','WApc','LD','Pi','BA','proximalLD','distalLD','sections'):
            row=dict(case=c,variable=k)
            for method,res in zip(['native','grid','mapped'],results):
                vals=[b[k] for b in res['branches'] if b.get(k)!=None]
                row[method+'_n']=len(vals)
                for percentile in [25,50,75]:row[method+'_p'+str(percentile)]=np.percentile(vals,percentile) if vals else None
            row['median_delta']=delta(row['native_p50'],row['grid_p50'])
            branches.append(row)
        f=read(task/'factors.json')
        a,b,h=[r['LAA'] for r in wh]
        z=f['combined']['laa']
        lab=results[2]['qc']['insp']['labelAudit']
        row=dict(case=c,native=a,nearest=f['nearest']['laa'],linear=f['linear']['laa'],gaussian_nn=f['filtered']['laa'],both=z,full=b,mapped=h,
                 grid_delta=b-a,mapped_delta=h-a,sampling=f['sampling'],filter=f['filter_effect'],interpolation=f['interpolation_effect'],segmentation=b-z,interaction=f['interaction'],up=f['exit_pp'],down=f['enter_pp'],lost_share=f['lost_share'],crossed_up=f['crossed_up'],crossed_down=f['crossed_down'],
                 near950=f['raw']['near'],native_pd15=f['raw']['pd15'],fixed_pd15=f['combined']['pd15'],native_mld=f['raw']['mean'],fixed_mld=f['combined']['mean'],lung_dice=lab['lungDice'],min_lobe_dice=min(lab['lobeDice']))
        assert abs(sum(row[k] for k in ('sampling','filter','interpolation','segmentation'))-row['grid_delta'])<1e-5
        factors.append(row)
        for threshold in f['raw']['thresholds']:
            sensitivity.append(dict(case=c,threshold_HU=threshold,**{m:f[m]['thresholds'][threshold] for m in ('raw','nearest','linear','filtered','combined')}))
        curves[c]={k:[v*100/f[k]['count'] for v in f[k]['bins']] for k in ['raw','linear','filtered','combined']}
        print(c,'LAA',*[round(row[x],4) for x in ('native','full','mapped','filter','interpolation','segmentation')])
    sums=aggregate(allrows)
    if not partial:
        assert len(allrows)==1002 and len(regional)==528
        for fname,rr in [('all_metrics',allrows),('regions',regional),('summary',sums),('laa_mechanisms',factors),('thresholds',sensitivity),('branches',branches)]:write(fname+'.csv',rr)
    return dict(rows=allrows,regional=regional,factors=factors,summary=sums,curves=curves)
if __name__=='__main__':
    result=collect('--partial' in sys.argv)
    for r in result['summary']:
        if r['key'] in ('TLV','LAA','LAAvol','MLD','PD15','Noise','TBV','TVC','TAC','Nbranch','BV5','Pi10','Clusters','WApc','LA'):
            print(r['key'],r['n'],*[round(r[x],4) for x in ['native_mean','grid_mean','mae','mapped_mae']])
