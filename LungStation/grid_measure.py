"""Quantify verified, independently generated fixed-grid masks."""
from grid_run import *
import qct,csv,traceback

def loader(path):
    def load(img,a,_):
        meta=json.loads((path/'grid.json').read_text(encoding='utf8'))
        if hashlib.sha256(np.ascontiguousarray(a)).hexdigest()!=meta['sha256']:
            raise ValueError('The regenerated grid voxels differ from the segmentation input')
        return automatic.model(img,a,path)
    return load

def save(path,res):
    path.mkdir(exist_ok=True,parents=True)
    for name,rows in [('regions',[dict(region=k,**v) for k,v in res['data'].items()]),('branches',res['branches'])]:
        if not rows:continue
        with (path/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    tmp=path/'result.tmp'
    tmp.write_text(json.dumps(res,ensure_ascii=False,allow_nan=False,default=float),encoding='utf8')
    tmp.replace(path/'result.json')

def run_one(p):
    task=base/p.name
    params=json.loads((p/'input.json').read_text())
    start=time.time()
    res=qct.run(dict(params,mode='normalized',profile='standard',policy='audit'),model_loader=loader(task))
    assert len(res['data'])==8
    res.update(batch=True,note=p.name+' · '+res['note'])
    save(task,res)
    d=res['data']['whole_lung']
    print(p.name,len(d),d['LAA'],d.get('Pi10'),round(time.time()-start),flush=True)
if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_??')):
        if len(sys.argv)>1 and p.name not in sys.argv[1:]:continue
        stop=time.time()+850
        while not (base/p.name/'tree.nii.gz').is_file() and time.time()<stop:time.sleep(2)
        try:run_one(p)
        except Exception:traceback.print_exc()
