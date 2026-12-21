"""Install and run fresh EXE tests in a disposable directory on a second drive."""
import subprocess,sys,time,pathlib,os,json,tempfile,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
os.chdir(root)
exe=root.parent/'dist/LungStation-Offline-1.2.0-x64.exe'
def main():
    if not exe.exists() or exe.stat().st_size<2100000000:raise RuntimeError('Incomplete installer')
    final='--release' in sys.argv
    prefix='release' if final else 'installed'
    target=Path(tempfile.mkdtemp(prefix='LungStation-离线-',dir='D:/'))
    (root/'build/offline'/(prefix+'.txt')).write_text(str(target),encoding='utf8')
    log=root/'logs'/(prefix+'.log')
    print('Install start',time.ctime(),target,flush=True)
    subprocess.run([str(exe),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/DIR='+str(target),'/LOG='+str(log)],check=True)
    print('Installed',time.ctime(),flush=True)
    runs=[]
    for device,port,cases in ([('gpu',19641,['CASE_%02d'%i for i in (5,4,3,2,1,6)])] if final else [('gpu',19635,['CASE_%02d'%i for i in (6,1,2,3,4,5)]),('cpu',19636,['CASE_06'])]):
        tag=prefix+device.upper()
        start=subprocess.STARTUPINFO();start.dwFlags|=subprocess.STARTF_USESHOWWINDOW;start.wShowWindow=0
        with open('logs/'+tag+'.txt','w') as f,open('logs/'+tag+'.err','w') as e:
            runs.append(subprocess.Popen([sys.executable,'-X','utf8','-u','test_offline.py',str(target),device,str(port),tag,*cases],stdout=f,stderr=e,startupinfo=start))
    print('Testing started',time.ctime(),flush=True)
    src=exe.parent/'LungStation-Offline-x64'
    def digest(f):
        with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
    count=size=0
    for p in target.rglob('*'):
        if not p.is_file() or p.name.startswith('unins000'):continue
        source=src/p.relative_to(target)
        assert source.exists() and p.stat().st_size==source.stat().st_size,p
        if p.suffix in {'.dll','.exe','.pth','.pyd'}:assert digest(source)==digest(p),p
        count+=1;size+=p.stat().st_size
    assert count==sum(f.is_file() for f in src.rglob('*'))
    audit=dict(files=count,installed_bytes=size,installer_bytes=exe.stat().st_size,sha256=digest(exe))
    print(audit,flush=True)
    (root/'logs'/(prefix+'-audit.json')).write_text(json.dumps(audit,indent=2))
    codes=[p.wait() for p in runs]
    print('Exit',codes,flush=True)
    assert not any(codes)
if __name__=='__main__':main()
