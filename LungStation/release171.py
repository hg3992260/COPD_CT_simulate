"""Build and stage the Windows installer after the fresh-profile integration checks."""
from pathlib import Path
import subprocess,sys,hashlib,json,tempfile,os,time
import build_offline as build

root=Path(__file__).resolve().parent
app=build.appdir
exe=app.with_name(app.name+'.exe')
proof=root/'build/offline'
logs=root/'logs'

def digest(file):
    with file.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def package(profile):
    result=json.loads((proof/profile/'verified.json').read_text(encoding='utf8'))
    assert result['verified'] and len(result['devices'])==3 and result['measured']>100
    assert json.loads((app/'resources/app/offline.json').read_text())['version']=='1.7.1'
    for f in (app/'resources/app').rglob('*'):
        local=root/f.relative_to(app/'resources/app')
        if f.is_file() and local.is_file() and f.name not in ('package.json','config.json','models.json','LICENSE'):
            assert digest(f)==digest(local),local
    print('Staged program verified',time.ctime(),flush=True)
    with (logs/'iscc171.log').open('w') as f:
        subprocess.run([sys.executable,'-X','utf8','build_offline.py','--installer'],stdout=f,check=True)
    print('Installer built',exe.stat().st_size,time.ctime(),flush=True)
    checksum=digest(exe)
    Path(str(exe)+'.sha256').write_text(checksum+'  '+exe.name+'\n',encoding='ascii')

def install(base):
    where=Path(tempfile.mkdtemp(prefix='LungStation171-',dir=base)).resolve()
    print('Verification directory',where,flush=True)
    (proof/'installed171.txt').write_text(str(where),encoding='utf8')
    subprocess.run([exe,'/VERYSILENT','/SUPPRESSMSGBOXES','/SP-','/NORESTART','/VerifyPayload=1',
        '/DIR='+str(where),'/LOG='+str(logs/'install171.log')],check=True)
    files=[f.relative_to(app) for f in app.rglob('*') if f.is_file()]
    for name in files:assert digest(app/name)==digest(where/name),name
    data=dict(version='1.7.1',files=len(files),sha256=digest(exe),bytes=exe.stat().st_size)
    assert data['sha256']==Path(str(exe)+'.sha256').read_text().split()[0]
    (proof/'release171.json').write_text(json.dumps(data,indent=2),encoding='utf8')
    print('PASS',data,time.ctime(),flush=True)

if __name__=='__main__':
    os.chdir(root)
    logs.mkdir(exist_ok=True)
    if sys.argv[1]=='package':package(sys.argv[2])
    elif sys.argv[1]=='install':install(sys.argv[2])
    else:raise SystemExit('Specify package PROFILE or install TEMP_DIRECTORY')
