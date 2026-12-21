"""Validate and package the RTX offline edition, verifying fresh profiles and installed hashes."""
from pathlib import Path
import subprocess,time,sys,os,hashlib,json,tempfile
root=Path(__file__).resolve().parent
os.chdir(root)
logs=root/'logs'
out=root/'results/v16'
out.mkdir(exist_ok=True,parents=True)
app=root.parent/'dist/LungStation-Offline-1.6.0-x64'
exe=app.with_name(app.name+'.exe')
def run(*args):
    subprocess.run(args,check=True)
def tests(where,tag,jobs):
    procs=[]
    for i,job in enumerate(jobs):
        name=tag+job
        with (logs/(name+'.txt')).open('w') as f,(logs/(name+'.err')).open('w') as e:
            if job=='core':cmd=[where/'resources/runtime/python.exe','-B','-X','utf8','test_packaged_core.py']
            else:cmd=[sys.executable,'-X','utf8','-u','test_gui15.py',where,job,str(19820+i),name]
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
    print('Testing staged application',time.ctime())
    tests(app,'v16a',['core'])
    print('Tests passed',time.ctime())
def verify_cases():
    summaries={}
    for f in sorted(out.glob('new16_*/verified.json')):
        r=json.loads(f.read_text(encoding='utf8'))
        if r['emptyAtStart'] and r['device']=='gpu' and len(r['files'])==3:summaries[r['case']]=r
    assert sorted(summaries)==['CASE_0%d'%i for i in range(1,7)],summaries.keys()
    assert sum(x['slices'] for x in summaries.values())==2278
    assert sum(x['measured'] for x in summaries.values())==826
    assert all(abs(x['smooth']-x['LAA']-x['delta'])<1e-8 for x in summaries.values())
    for path in (app/'resources/app').rglob('*'):
        source=root/path.relative_to(app/'resources/app')
        if path.is_file() and source.is_file() and path.name not in ('package.json','config.json','models.json'):
            assert digest(source)==digest(path),source
    assert (logs/'v16acore.err').read_text(encoding='utf8').strip().endswith('OK')
    (out/'cohort.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf8')
    print('Six cases verified',time.ctime(),flush=True)
def package():
    verify_cases()
    with (logs/'v16compiler.log').open('w') as f:subprocess.run([sys.executable,'-X','utf8','build_offline.py','--installer'],stdout=f,check=True)
    print('Installer built',time.ctime())
def install():
    where=Path(tempfile.mkdtemp(prefix='LungStation-RTX-',dir='D:/'))
    (out/'installed.txt').write_text(str(where),encoding='utf8')
    run(exe,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/DIR='+str(where),'/LOG='+str(logs/'v16Install.log'))
    print('Installed',time.ctime())
    files=sorted(f.relative_to(app) for f in app.rglob('*') if f.is_file())
    for f in files:assert digest(app/f)==digest(where/f),f
    sha=digest(exe)
    Path(str(exe)+'.sha256').write_text(sha+'  '+exe.name+'\n',encoding='ascii')
    print('All files verified',len(files),sha,time.ctime())
    tests(where,'v16b',['gpu','cpu','core'])
    info=dict(version='1.6.0',bytes=exe.stat().st_size,files=len(files),sha256=sha)
    (out/'release.json').write_text(json.dumps(info,indent=2))
    print('PASS',time.ctime())
if __name__=='__main__':
    for job in sys.argv[1:]:{'stage':stage,'package':package,'install':install}[job]()
