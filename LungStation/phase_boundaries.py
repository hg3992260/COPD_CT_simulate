"""Boundary tests using shipped functions and synthetic values only."""
import qct, numpy as np, json,itertools
from pathlib import Path
from pydicom.dataset import Dataset
def sample(n):
    d=Dataset()
    d.PatientID='TEST'
    d.StudyInstanceUID='2.25.1'
    d.SeriesInstanceUID='2.25.'+str(n)
    d.AcquisitionTime='11000'+str(n)
    return d
tests=[]
for field,value,should in [('PatientID','OTHER',False),('PatientID','',False),('StudyInstanceUID','2.25.77',False),('SeriesInstanceUID','2.25.2',False),('AcquisitionTime','',False),('AcquisitionTime','110002',False),('AcquisitionTime','110003',True)]:
    first,second=sample(2),sample(3)
    setattr(second,field,value)
    try:qct.check_pair(first,second);allowed=True
    except ValueError:allowed=False
    assert allowed==should
    tests.append(dict(field=field,allow=allowed))
cases=[]
for a,b in itertools.product([-951,-950,-949],[-857,-856,-855]):
    result=int(qct.prm(np.array([a]),np.array([b]))[0])
    assert result=={(False,False):1,(False,True):2,(True,True):3,(True,False):4}[a<-950,b<-856]
    cases.append(dict(inspiration=a,expiration=b,code=result))
p=Path(__file__).resolve().parent/'results/phase_testing/boundaries.json'
p.write_text(json.dumps(dict(pair=tests,prm=cases)),encoding='utf8')
print(qct.__file__,len(tests),len(cases))
