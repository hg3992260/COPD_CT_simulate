"""Use the same ROI and original HU on a second reconstruction. Requires physical alignment."""
from pathlib import Path
import numpy as np,hashlib,time,json,sys,traceback
import preprocess as pp,SimpleITK as s,density_protocol as dp,automatic as auto
root=Path(__file__).resolve().parent
work=root/'build/phase_testing'
out=root/'results/phase_testing'
targets={f'S{i:02}':((2,3) if 2<=i<=6 else (18,17) if i==9 else (7,6)) for i in range(1,10)}
def read(file):return json.loads(file.read_text(encoding='utf8'))
def run(k):
    j,b=targets[k]
    series={int(t['SeriesNumber']):t for t in read(work/(k+'-detail.json')) if t.get('byZ')}
    ref,alt=series[j],series[b]
    assert all(ref[v]==alt[v] for v in ('patient','study','frame','acqnum','date','time','z'))
    def load(r):return pp.read_series(r['parent'],r['uid'])
    report=read(out/f'{k}_{j}.json')
    if report['status']!='ok':raise ValueError('primary failed')
    original,_,q=load(ref);second,_,sq=load(alt)
    assert original.IsSameImageGeometryAs(second,1e-4,1e-6)
    raw,support=pp.normalize(original,dict(q),'native')
    other,ok=pp.normalize(second,dict(sq),'native')
    mapped=report['qc']['insp']['mode']=='mapped'
    grid,valid=pp.normalize(original,q,'standard') if mapped else (raw,support)
    h=hashlib.sha256(auto.affine(grid).tobytes());h.update(b'lungstation-1.2');h.update(s.GetArrayViewFromImage(grid))
    atlas=auto.read_mask(work/'cache/qct'/h.hexdigest()/'anatomy.nii.gz',grid)
    mask=dp.transfer(raw,grid,atlas,valid,support)>0
    assert not np.any(mask&(s.GetArrayViewFromImage(ok)==0))
    a=s.GetArrayViewFromImage(raw)[mask];z=s.GetArrayViewFromImage(other)[mask]
    d=report['data']['whole_lung']
    assert abs(np.count_nonzero(a<-950)*100/len(a)-d['LAA'])<1e-5
    assert abs(np.prod(raw.GetSpacing())*len(a)/1000-d['TLV'])<.01
    r=dict(case=k,primary=j,alternate=b,primaryType='Lung20' if j==2 else 'venous mixed 120 kVp',alternateType='F20' if j==2 else 'venous 140 kV',
           primary_LAA=d['LAA'],other_LAA=100*(z<-950).mean(),delta_pp=100*(z<-950).mean()-d['LAA'],
           primary_MLD=a.mean(dtype=float),other_MLD=z.mean(dtype=float),primary_PD15=np.percentile(a,15),other_PD15=np.percentile(z,15),
           exit_pp=100*((a<-950)&(z>=-950)).mean(),enter_pp=100*((a>=-950)&(z<-950)).mean(),n=len(a),
           edge_first=int(mask[0].sum()),edge_last=int(mask[-1].sum()),complete_geometry=True)
    (out/(k+'_fixed.json')).write_text(json.dumps(r,default=float),encoding='utf8')
    print(k,r['primary_LAA'],r['other_LAA'],r['edge_first'],r['edge_last'],flush=True)
if __name__=='__main__':
    deadline=time.time()+3000
    pending=set(sys.argv[1:] or targets.keys())
    while pending and time.time()<deadline:
        for k in sorted(pending.copy()):
            if (out/f'{k}_{targets[k][0]}.json').exists():
                try:run(k)
                except Exception:traceback.print_exc()
                pending.remove(k)
        if pending:time.sleep(5)
    if pending:raise TimeoutError(pending)
