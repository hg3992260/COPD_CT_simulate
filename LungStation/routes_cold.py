"""Compare independent segmentation runs on identical CT inputs. Recount original HU."""
import numpy as np,SimpleITK as s,hashlib,json,sys
from pathlib import Path
import automatic,preprocess as pp,density_protocol
root=Path(__file__).resolve().parent
raw,_,q=pp.read_series(str(root.parent/'吸气'))
grid,valid=pp.normalize(raw,q,'standard')
native,ok=pp.normalize(raw,dict(q),'native')
def directory(base,g,cpu):
    h=hashlib.sha256(automatic.affine(g).tobytes())
    if cpu:h.update(b'cpu')
    h.update(b'lungstation-1.2')
    h.update(s.GetArrayViewFromImage(g))
    return base/'qct'/h.hexdigest()
def read(base,cpu=False):
    atlas=automatic.read_mask(directory(base,grid,cpu)/'anatomy.nii.gz',grid)
    lab=density_protocol.transfer(native,grid,atlas,valid,ok)
    tree=automatic.read_mask(directory(base,native,cpu)/'tree.nii.gz',native)
    return lab>0,tree
a=s.GetArrayViewFromImage(native)
def count(m):
    n=int(m.sum())
    z=int(np.count_nonzero(a[m]<-950))
    return dict(n=n,low=z,LAA=100*z/n,TLV=n*np.prod(native.GetSpacing())/1000)
base=root/'build/phase_testing/cache'
ref,t=read(base)
vals=count(ref)
summary={'baseline':vals}
prior=json.loads((root/'results/phase_testing/IN.json').read_text(encoding='utf8'))['data']['whole_lung']
assert abs(prior['LAA']-vals['LAA'])<1.e-7
print('baseline',vals)
for key,profile,cpu in [('gpu1','installed13-9692',False),('cpu','gui13cpu',True),('gpu2','installed13-b',False)]:
    if key=='gpu2' and '--partial' in sys.argv:continue
    cache=root/'build/offline'/profile/'offline-cache'
    m,tr=read(cache,cpu)
    info=count(m)
    info.update(dice=2*np.count_nonzero(m&ref)/(int(ref.sum())+int(m.sum())),changed=int((ref!=m).sum()),
                changed_low=int(((ref!=m)&(a<-950)).sum()),tree_changed=int((tr!=t).sum()),
                delta_pp=info['LAA']-vals['LAA'])
    assert abs(info['delta_pp'])<.1
    logname={'gpu1':'riapp-first','gpu2':'riapp','cpu':'rcpu'}[key]
    text=(root/'logs'/(logname+'.txt')).read_text(encoding='utf8')
    import re
    ui=re.search(r'肺容积\s+([0-9,.]+) mL\s+LAA−950\s+([0-9.]+) %',text)
    assert ui and abs(float(ui[2])-info['LAA'])<=.0005 and abs(float(ui[1].replace(',',''))-info['TLV'])<=.0005,info
    print(key,info)
    summary[key]=info
if not '--partial' in sys.argv:(root/'results/routes13/cold.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
