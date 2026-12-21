"""Re-read raw series and quantify the geometry-matched model results."""
import json,sys,time,traceback,csv
from cohort import cohort,qct
def compute(path):
    params=json.loads((path/'input.json').read_text())
    start=time.time()
    result=qct.run(dict(params,auto=True),prepared=path)
    result['note']=path.name+' · JNDX 重算 · '+result['note']
    result['batch']=True
    for name,rows in [('branches',result['branches']),('regions',[{'region':k,**v} for k,v in result['data'].items()])]:
        if rows:
            with (path/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0]))
                w.writeheader();w.writerows(rows)
    tmp=path/'result.tmp'
    tmp.write_text(json.dumps(result,default=float,allow_nan=False,ensure_ascii=False),encoding='utf8')
    tmp.replace(path/'result.json')
    print(path.name,round(time.time()-start,2),len(result['data']['whole_lung']),len(result['branches']),flush=True)
if __name__=='__main__':
    for path in sorted(cohort.glob('CASE_*')):
        if len(sys.argv)>1 and path.name not in sys.argv[1:]:continue
        deadline=time.monotonic()+720
        while not (path/'tree.nii.gz').exists() and time.monotonic()<deadline:time.sleep(2)
        try:compute(path)
        except Exception:traceback.print_exc()
