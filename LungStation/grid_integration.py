"""Replay the production pipeline with the exact masks from the paired study."""
from grid_measure import base,cohort,qct,json,automatic,hashlib,np
import sys
def replay(p):
    task=base/p.name
    sha=json.loads((task/'grid.json').read_text(encoding='utf8'))['sha256']
    def load(im,a,prepared=None,*,anatomy_only=False):
        if anatomy_only:assert hashlib.sha256(a).hexdigest()==sha
        return automatic.model(im,a,task if anatomy_only else p,anatomy_only=anatomy_only)
    params=json.loads((p/'input.json').read_text())
    res=qct.run(dict(params,mode='mapped',policy='audit',profile='standard'),model_loader=load)
    exp=qct.sample(p.name,'mapped')
    assert len(res['data'])==len(exp['data'])==8
    for r,row in res['data'].items():
        assert row.keys()==exp['data'][r].keys()
        for k,v in row.items():np.testing.assert_allclose(v,exp['data'][r][k],err_msg=r+'/'+k,rtol=1e-7)
    assert res['branches']==exp['branches']
    count=sum(map(len,res['data'].values()))
    (task/'integration.json').write_text(json.dumps(dict(verified=count,branches=len(res['branches']),sha256=sha)))
    print(p.name,count,len(res['branches']),'OK',flush=True)
if __name__=='__main__':
    for p in sorted(cohort.glob('CASE_??')):
        if len(sys.argv)==1 or p.name in sys.argv[1:]:replay(p)
