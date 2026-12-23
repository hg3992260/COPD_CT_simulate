"""Create the private Windows x64 Python runtime from the validated model environment."""
import os,sys,json,os,shutil,hashlib,re,subprocess
from pathlib import Path
import importlib.metadata as meta
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name as norm
import pefile

ROOT=Path(__file__).resolve().parent
SRC=Path(sys.base_prefix)
SITE=SRC/'Lib/site-packages'
DEST=Path(os.environ.get('LS_BUILD_ROOT',ROOT.parent/'dist'))/'LungStation-Offline-1.8.1-x64/resources'
RT=DEST/'runtime'
LIB=RT/'Lib/site-packages'
WEIGHTS=DEST/'weights'
CFG=json.loads((ROOT/'models.json').read_text())
PATCH=ROOT/'build/offline/override'
def cp(src,to):
    if to.is_file() and src.stat().st_size==to.stat().st_size and src.stat().st_mtime_ns==to.stat().st_mtime_ns:return
    to.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,to)

def runtime():
    assert sys.version_info[:2]==(3,11) and SRC.resolve()==Path(CFG['python']).parent.resolve()
    assert (PATCH/'SimpleITK').is_dir()
    RT.mkdir(exist_ok=True,parents=True)
    (RT/'python311._pth').write_text('.\nDLLs\nLib\nLib/site-packages\n../app\n../app/engine\n',encoding='ascii')
    for name in ['python.exe','python311.dll','python3.dll','LICENSE_PYTHON.txt','zlib.dll']:
        cp(SRC/name,RT/name)
    for f in SRC.glob('*.dll'):
        if f.name.startswith(('vcruntime','msvcp','concrt','vcomp')):cp(f,RT/f.name)
    for f in (SRC/'DLLs').glob('*.pyd'):
        if not f.name.startswith(('_test','_tk','xx','_ctypes_test')):cp(f,RT/'DLLs'/f.name)
    for folder,dirs,files in os.walk(SRC/'Lib'):
        dirs[:]=[s for s in dirs if s not in {'__pycache__','site-packages','test','tests','idlelib','turtledemo','ensurepip','tkinter'}]
        for name in files:
            f=Path(folder)/name
            if f.suffix in {'.py','.pem','.txt','.cfg'}:cp(f,RT/f.relative_to(SRC))
    # Include conda DLLs referenced by the standard library.
    todo=[*RT.glob('*.dll'),*(RT/'DLLs').glob('*.pyd')]
    seen=set()
    while todo:
        f=todo.pop()
        if f in seen:continue
        seen.add(f)
        with pefile.PE(str(f),fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
            for dep in getattr(pe,'DIRECTORY_ENTRY_IMPORT',[]):
                name=dep.dll.decode()
                origin=SRC/'Library/bin'/name
                if origin.exists() and not (RT/name).exists():cp(origin,RT/name)
                if (RT/name).exists():todo.append(RT/name)
    metadata={norm(d.name):d for d in meta.distributions(path=[str(SITE)])}
    metadata.update({norm(d.name):d for d in meta.distributions(path=[str(PATCH)])})
    overlay=ROOT/'build/rtx14/override'
    metadata.update({norm(d.name):d for d in meta.distributions(path=[str(overlay)])})
    for name,version in [('torch','2.11.0+cu128'),('torchvision','0.26.0+cu128'),('sympy','1.14.0')]:
        if metadata[name].version!=version:raise RuntimeError('Run prepare_rtx.py before building '+name)
    todo='nnunetv2 totalsegmentator vtk pydicom SimpleITK numpy scipy Pillow scikit-image scikit-learn nibabel matplotlib psutil threadpoolctl torchvision setuptools packaging'.lower().split()
    pkgs={}
    while todo:
        name=norm(todo.pop())
        if name in pkgs:continue
        d=metadata[name]
        pkgs[name]=d.version
        for spec in (d.requires or []):
            req=Requirement(spec)
            if not req.marker or req.marker.evaluate({'extra':''}):todo.append(req.name)
    print('dependencies',len(pkgs),sorted(pkgs),flush=True)
    for name in sorted(pkgs):
        d=metadata[name]
        for rel in d.files or []:
            if '..' in rel.parts or '__pycache__' in rel.parts or rel.suffix in {'.pyc','.pyo','.lib','.pdb'}:continue
            if rel.name.lower().endswith(('.nii','.nii.gz','.dcm','.dicom')):continue
            if rel.name in ('direct_url.json','RECORD') or rel.parts[0].endswith('.pth'):continue
            if len(rel.parts)>1 and rel.parts[0]=='torch' and rel.parts[1] in {'test','include','share'}:continue
            if 'tests' in rel.parts and rel.parts[0] in {'pandas','scipy','numpy','nibabel','matplotlib','sklearn','skimage','pydicom'}:continue
            src=d.locate_file(rel)
            if src.is_file():cp(src,LIB/rel)
        print('copied',name,flush=True)
    (RT/'versions.json').write_text(json.dumps(pkgs,indent=2,sort_keys=True))
    for task in (117,291,297):
        model,=Path(CFG['weights']).glob('Dataset%d_*'%task)
        checkpoint,=model.glob('*/fold_0/checkpoint_final.pth')
        folder=checkpoint.parent.parent
        for f in [checkpoint,folder/'dataset.json',folder/'plans.json',folder/'dataset_fingerprint.json']:
            cp(f,WEIGHTS/f.relative_to(model.parent))
    print('runtime ready',RT,flush=True)
if __name__=='__main__':runtime()
