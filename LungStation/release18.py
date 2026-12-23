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

def package(profiles):
    if len(profiles)!=7 or len(set(profiles))!=7:raise ValueError("Specify seven different test profiles")
    seen=set()
    for profile in profiles:
        folder=proof/profile
        result=json.loads((folder/'verified.json').read_text(encoding='utf8'))
        assert result['measurements']>110 and result['edited']>0
        assert result['fast'] and result['fine'] and result['diffVoxels']>0
        assert len(result['devices'])==4 and result['slices']>0
        assert result['hashes']['main']!=result['hashes']['reference']
        assert (folder/'paired.csv').is_file()
        seen.add(result['hashes']['ct'])
    assert len(seen)==7,'Test inputs must be distinct'
    assert json.loads((app/'resources/app/offline.json').read_text())['version']=='1.8.1'
    for f in (app/'resources/app').rglob('*'):
        local=root/f.relative_to(app/'resources/app')
        if f.is_file() and local.is_file() and f.name not in ('package.json','config.json','models.json','LICENSE'):
            assert digest(f)==digest(local),local
    assert digest(app/'README.txt')==digest(root/'OFFLINE.md')
    for name in ('source_qc.py','preprocess.py','ct_routes.py','qct.py','slice_cache.py','automatic.py','segment.py','contour_edits.py','renderer/js/boundary.js','renderer/js/qct.js','renderer/js/preflight.js'):
        assert digest(root/name)==digest(app/'resources/app'/name)
    print('Staged program verified',time.ctime(),flush=True)
    with (logs/'iscc181.log').open('w') as f:
        subprocess.run([sys.executable,'-X','utf8','build_offline.py','--installer'],stdout=f,check=True)
    print('Installer built',exe.stat().st_size,time.ctime(),flush=True)
    checksum=digest(exe)
    Path(str(exe)+'.sha256').write_text(checksum+'  '+exe.name+'\n',encoding='ascii')

def install(base):
    where=Path(tempfile.mkdtemp(prefix='LungStation181-',dir=base)).resolve()
    print('Verification directory',where,flush=True)
    (proof/'installed181.txt').write_text(str(where),encoding='utf8')
    subprocess.run([exe,'/VERYSILENT','/SUPPRESSMSGBOXES','/SP-','/NORESTART','/VerifyPayload=1',
        '/DIR='+str(where),'/LOG='+str(logs/'install181.log')],check=True)
    files=[f.relative_to(app) for f in app.rglob('*') if f.is_file()]
    for name in files:assert digest(app/name)==digest(where/name),name
    data=dict(version='1.8.1',files=len(files),sha256=digest(exe),bytes=exe.stat().st_size)
    assert data['sha256']==Path(str(exe)+'.sha256').read_text().split()[0]
    (proof/'release181.json').write_text(json.dumps(data,indent=2),encoding='utf8')
    print('PASS',data,time.ctime(),flush=True)

if __name__=='__main__':
    os.chdir(root)
    logs.mkdir(exist_ok=True)
    if sys.argv[1]=='package':package(sys.argv[2:])
    elif sys.argv[1]=='install':install(sys.argv[2])
    else:raise SystemExit('Specify package PROFILE1 ... PROFILE7 or install TEMP_DIRECTORY')
