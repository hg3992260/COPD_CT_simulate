"""Recompute using raw DICOM and verified, cached network output. Keep legacy results intact."""
import csv,json,time,traceback
from pathlib import Path
import qct,automatic,test_offline
out=Path('results/v15')
audits=json.loads((out/'refinement.json').read_text(encoding='utf8'))
with (out/'measurements.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=['case','region','key','reference','actual','delta'])
    writer.writeheader()
    for audit in audits:
        try:
            start=time.time()
            name=audit['case']
            native=Path('results/JNDX',name)
            grid=Path('results/grid_study',name)
            def cached(img,vol,prepared=None,anatomy_only=False):
                return automatic.model(img,vol,grid if anatomy_only else native,anatomy_only=anatomy_only)
            params=json.loads((native/'input.json').read_text())
            result=qct.run(dict(params,auto=True,mode='mapped',profile='standard',policy='audit',refineLobes=True),model_loader=cached)
            checks=test_offline.verify(result,name)
            assert abs(checks['LAA']-audit['refinement']['mappedLAA'])<1e-6
            writer.writerows(checks.pop('measurements'))
            f.flush()
            print(name,checks,round(time.time()-start))
            (out/(name+'.json')).write_text(json.dumps(dict(checks=checks,data=result['data'],refinement=result['qc']['insp']['refinement']),allow_nan=False,default=float),encoding='utf8')
            del result
        except Exception:traceback.print_exc()
