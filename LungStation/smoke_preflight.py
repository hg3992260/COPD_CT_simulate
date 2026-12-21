from cohort import cohort,qct
import json,sys
import numpy as np
base=cohort.parent/'preflight'
name,mode=sys.argv[1:3]
p=cohort/name
params=json.loads((p/'input.json').read_text())
params.update(profile='standard',mode=mode,policy='audit')
res=qct.run(params,prepared=p if mode=='compare' else None)
q=res['qc']['insp']
assert q['outputSize']==[448,448,416] and len(q['comparison'])==8
assert np.isclose(res['data']['whole_lung']['LAA'],q['comparison']['whole_lung']['native' if mode!='normalized' else 'processed']['LAA'])
if mode=='mapped':
    baseline=qct.sample(name,'mapped')
    assert abs(res['data']['whole_lung']['LAA']-q['labelAudit']['mappedLAA'])<1e-6
    print('cache repeat LAA difference pp',q['labelAudit']['mappedLAA']-baseline['data']['whole_lung']['LAA'])
    for r,d in res['data'].items():
        assert d.keys()==baseline['data'][r].keys()
        assert np.isfinite(list(d.values())).all()
        print(r,'LAA delta pp',d['LAA']-baseline['data'][r]['LAA'])
    print('verified mapped',sum(len(d) for d in res['data'].values()))
if mode=='compare':
    independent=json.loads((base/(name+'.json')).read_text(encoding='utf8'))
    assert np.isclose(independent['standard']['LAA'],q['comparison']['whole_lung']['processed']['LAA'])
(base/(name+'_'+mode+'.json')).write_text(json.dumps(res,default=float,ensure_ascii=False,allow_nan=False),encoding='utf8')
print(q['comparison']['whole_lung'])
