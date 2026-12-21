"""Render and edit real data locally with the isolated Atlas service."""
from pathlib import Path
import os,sys,subprocess,json
from PIL import Image
root=Path(__file__).resolve().parent
target=Path((root/'build/offline/release.txt').read_text(encoding='utf8')) if '--installed' in sys.argv else root.parent/'dist/LungStation-Offline-x64'
rt=target/'resources/runtime'
out=root/'build/offline'/('atlasInstalled' if '--installed' in sys.argv else 'atlasPortable')
out.mkdir(exist_ok=True)
p=json.loads((root/'results/JNDX/CASE_06/input.json').read_text())
os.environ['PATH']=os.pathsep.join([str(rt),str(rt/'DLLs'),os.environ['SystemRoot']+'/System32',os.environ['SystemRoot']])
args=[str(rt/'python.exe'),'-B','-X','utf8','-u','-m','faceatlas','--selftest','--root',p['insp'],'--cache',str(out/'cache'),'--out',str(out),'--vr-dim','384','--max-dim','512']
if '--source' in sys.argv:
    args[5:7]=['-c',"import sys,runpy;sys.path.insert(0,"+repr(str(root/'engine'))+");runpy.run_module('faceatlas',run_name='__main__')"]
with (out/'atlas.log').open('w',encoding='utf8') as log:
    subprocess.run(args,cwd=target,stdout=log,stderr=subprocess.STDOUT,check=True)
for k in ['vr','axial','coronal','sagittal','vr_cut','vr_undo']:
    im=Image.open(out/(k+'.jpg'))
    assert im.width>=600 and im.height>=600 and max(hi-lo for lo,hi in im.getextrema())>20
    print(k,im.size,'OK')
assert (out/'vr_cut.jpg').read_bytes()!=(out/'vr.jpg').read_bytes()
print('Atlas passed')
