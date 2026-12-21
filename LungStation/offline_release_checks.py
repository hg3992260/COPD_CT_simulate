"""Additional independent tests against a clean installation of the shipping artifact."""
from pathlib import Path
import json,sys,subprocess,time,hashlib,os
root=Path(__file__).resolve().parent
os.chdir(root)
logs=root/'logs'
target=Path((root/'build/offline/release.txt').read_text(encoding='utf8'))
rt=target/'resources/runtime'
def wait_for(path,part,seconds=1800):
    deadline=time.time()+seconds
    while time.time()<deadline:
        if path.exists() and part in path.read_text(encoding='utf8',errors='replace'):return
        time.sleep(4)
    raise TimeoutError(path)
def test(name,args):
    with open(logs/(name+'.txt'),'w') as o,open(logs/(name+'.err'),'w') as e:
        p=subprocess.run(args,stdout=o,stderr=e)
        print(name,p.returncode,time.ctime(),flush=True)
        if p.returncode:raise RuntimeError(name)
wait_for(logs/'finalcheck.txt','Testing started')
os.environ['PATH']=os.pathsep.join([str(rt),str(rt/'DLLs'),os.environ['SystemRoot']+'/System32',os.environ['SystemRoot']])
os.environ.update(PYTHONHOME='X:/missing',PYTHONPATH='X:/missing')
test('releaseCore',[rt/'python.exe','-B','-X','utf8','-u','test_packaged_core.py'])
os.environ.pop('PYTHONHOME');os.environ.pop('PYTHONPATH')
test('releaseAtlas',[sys.executable,'-X','utf8','-u','test_offline_atlas.py','--installed'])
def digest(f):
    with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
src=root.parent/'dist/LungStation-Offline-x64'
version=json.loads((target/'resources/runtime/versions.json').read_text())
manifest={str(p.relative_to(src)):digest(p) for p in src.rglob('*') if p.is_file()}
print('Verifying',len(manifest),'installed files',flush=True)
for name,sha in manifest.items():
    if sha!=digest(target/name):raise ValueError(name)
(logs/'release-manifest.json').write_text(json.dumps(manifest,indent=1))
print('File verification complete',time.ctime(),flush=True)
wait_for(logs/'installedCPU.txt','Clean exit OK')
test('releaseCPU',[sys.executable,'-X','utf8','-u','test_offline.py',str(target),'cpu','19642','releaseCPU','CASE_06'])
