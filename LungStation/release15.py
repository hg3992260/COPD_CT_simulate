"""Validate and package the RTX offline edition, verifying fresh profiles and installed hashes."""
from pathlib import Path
import subprocess,time,sys,os,hashlib,json,tempfile
root=Path(__file__).resolve().parent
os.chdir(root)
logs=root/'logs'
out=root/'results/v15'
out.mkdir(exist_ok=True,parents=True)
app=root.parent/'dist/LungStation-Offline-1.5.0-x64'
exe=app.with_name(app.name+'.exe')
def run(*args):
    subprocess.run(args,check=True)
def tests(where,tag,jobs):
    procs=[]
    for i,job in enumerate(jobs):
        name=tag+job
        with (logs/(name+'.txt')).open('w') as f,(logs/(name+'.err')).open('w') as e:
            if job=='core':cmd=[where/'resources/runtime/python.exe','-B','-X','utf8','test_packaged_core.py']
            else:cmd=[sys.executable,'-X','utf8','-u','test_gui15.py',where,job,str(19520+i),name]
            procs.append(subprocess.Popen(cmd,stdout=f,stderr=e,creationflags=subprocess.CREATE_NO_WINDOW))
    for p in procs:
        if p.wait():raise RuntimeError('Failed '+str(p.args))
    for job in jobs:
        if job!='core':
            r=(root/'build/offline'/(tag+job)/'rtx.json').read_text(encoding='utf8')
            (out/(tag+job+'.json')).write_text(r,encoding='utf8')
def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def stage():
    run(sys.executable,'-X','utf8','build_offline.py','--gui')
    print('Testing staged application',time.ctime())
    tests(app,'v15a',['gpu','core'])
    print('Tests passed',time.ctime())
def package():
    with (logs/'v15compiler.log').open('w') as f:subprocess.run([sys.executable,'-X','utf8','build_offline.py','--installer'],stdout=f,check=True)
    print('Installer built',time.ctime())
def install():
    where=Path(tempfile.mkdtemp(prefix='LungStation-RTX-',dir='D:/'))
    (out/'installed.txt').write_text(str(where),encoding='utf8')
    run(exe,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/DIR='+str(where),'/LOG='+str(logs/'v15Install.log'))
    print('Installed',time.ctime())
    files=sorted(f.relative_to(app) for f in app.rglob('*') if f.is_file())
    for f in files:assert digest(app/f)==digest(where/f),f
    sha=digest(exe)
    Path(str(exe)+'.sha256').write_text(sha+'  '+exe.name+'\n',encoding='ascii')
    print('All files verified',len(files),sha,time.ctime())
    tests(where,'v15b',['gpu','core'])
    info=dict(version='1.5.0',bytes=exe.stat().st_size,files=len(files),sha256=sha)
    (out/'release.json').write_text(json.dumps(info,indent=2))
    print('PASS',time.ctime())
if __name__=='__main__':
    for job in sys.argv[1:]:{'stage':stage,'package':package,'install':install}[job]()
