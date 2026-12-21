"""Build only after passing real-case, routing, UI, isolated runtime and CPU checks."""
import hashlib,subprocess,os,sys,json,time,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
src=ROOT.parent/'dist/LungStation-Offline-1.3.0-x64'
setup=Path(str(src)+'.exe')
logs=ROOT/'logs'
def require(job,token,err=False):
    p=logs/(job+('.err' if err else '.txt'))
    assert token in p.read_text(encoding='utf8',errors='replace'),job
def call(*args):
    subprocess.run(list(args),check=True)
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify():
    for name in ['rsingle','rspec','renh','rrest','rmore','rnegative','rroot']:require(name,'PASS')
    for name in ['rcpu','rgui','rhead']:require(name,'Clean exit OK')
    require('rtest','OK',True)
    call(sys.executable,'-X','utf8','routes_report.py')
    call('node','test_metrics.mjs')
    call('node','test_routes_export.mjs','--all')
    call(src/'resources/runtime/python.exe','-B','-X','utf8','test_packaged_core.py')
    for p in (src/'resources/app').iterdir():
        if p.suffix in ('.py','.js'):assert digest(p)==digest(ROOT/p.name),p.name
    for p in (ROOT/'renderer').rglob('*'):
        if p.is_file() and p.suffix in ('.js','.css','.html'):assert digest(p)==digest(src/'resources/app'/p.relative_to(ROOT)),p.name
    print('PASS release gate',time.ctime(),flush=True)
def install():
    assert setup.stat().st_size>2*1024**3
    target=Path(tempfile.mkdtemp(prefix='LungStation-1.3-离线-',dir='D:/'))
    (ROOT/'build/routes13/installed.txt').write_text(str(target),encoding='utf8')
    print('setup',target,time.ctime(),flush=True)
    call(setup,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/DIR='+str(target),'/LOG='+str(logs/'install13.log'))
    print('Install complete',time.ctime(),flush=True)
    jobs=[]
    for job,cmd in [('riCore',[target/'resources/runtime/python.exe','-B','-X','utf8','test_packaged_core.py']),
                    ('riapp',[sys.executable,'-X','utf8','-u','regression_gui.py',target,'gpu','19756','installed13-'+str(os.getpid()),'installed'])]:
        with open(logs/(job+'.txt'),'w') as o,open(logs/(job+'.err'),'w') as e:
            jobs.append(subprocess.Popen(cmd,stdout=o,stderr=e,creationflags=subprocess.CREATE_NO_WINDOW))
    files=sorted(f.relative_to(src) for f in src.rglob('*') if f.is_file())
    total=0
    for f in files:
        assert digest(src/f)==digest(target/f),str(f)
        total+=(src/f).stat().st_size
    sha=digest(setup)
    Path(str(setup)+'.sha256').write_text(sha+'  '+setup.name+'\n',encoding='ascii')
    print('Verified',len(files),'files',total,sha,time.ctime(),flush=True)
    codes=[job.wait() for job in jobs]
    assert not any(codes),codes
    info=dict(version='1.3.0',files=len(files),bytes=total,setup_bytes=setup.stat().st_size,sha256=sha,installedFilesMatch=True,installedGui=True,cpuCold=True)
    (ROOT/'results/routes13/release.json').write_text(json.dumps(info,indent=2),encoding='utf8')
    call(sys.executable,'-X','utf8','routes_report.py','--release')
    print('PASS',time.ctime())
if __name__=='__main__':
    if 'install' in sys.argv:install()
    else:
        verify()
        if 'build' in sys.argv:call(sys.executable,'-X','utf8','build_offline.py','--installer')
