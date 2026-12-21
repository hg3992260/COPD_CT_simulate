"""Prepare a wheel overlay without modifying the development Python installation."""
from pathlib import Path
import sys,subprocess,hashlib,os
root=Path(__file__).resolve().parent
base=root/'build/rtx14'
overlay=base/'override'
wheels={'torch-2.11.0+cu128-cp311-cp311-win_amd64.whl':'90ef0c2454e5296a9fb021ddd42252e4ce1abe2c0a4988a173ef90a6cded0bf5',
        'torchvision-0.26.0+cu128-cp311-cp311-win_amd64.whl':'d26091b15cd6e3c74c148d9b68c9a901ad6fb9b0f66fa3ea3ab09f04132a07d3'}
def prepare():
    base.mkdir(exist_ok=True,parents=True)
    assert sys.version_info[:2]==(3,11)
    cmd=[sys.executable,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:','--no-deps','--no-compile','--target',str(overlay)]
    if not (overlay/'sympy-1.14.0.dist-info').exists():
        subprocess.run(cmd+['sympy==1.14.0','--index-url','https://pypi.org/simple'],check=True)
    for name,sha in reversed(list(wheels.items())):
        if '--small' in sys.argv and name.startswith('torch-'):continue
        wheel=base/name
        if not wheel.exists():
            subprocess.run(['curl.exe','--retry','4','-fsSL','https://download-r2.pytorch.org/whl/cu128/'+name.replace('+','%2B'),'-o',str(wheel)],check=True)
        with wheel.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise RuntimeError('Wheel checksum mismatch: '+name)
        print('verified',name,flush=True)
        if not (overlay/(name.split('-cp311')[0]+'.dist-info')).exists():
            subprocess.run(cmd+[str(wheel),'--no-index'],check=True)
if __name__=='__main__':prepare()
