"""Package the local Windows x64 workstation with the installed Electron runtime."""
import os,shutil,subprocess,json,sys,hashlib
from pathlib import Path
from PIL import Image
root=Path(__file__).resolve().parent
out=root.parent/'dist'
folder=out/'LungStation-win-x64'
cache=Path(os.environ['LOCALAPPDATA'])/'electron-builder'/'Cache'
def find(tool):
    p=shutil.which(tool) or next(cache.rglob(tool),None)
    if not p:raise FileNotFoundError(tool)
    return str(p)
def build():
    os.chdir(root)
    cfg=json.loads(Path('config.json').read_text(encoding='utf-8-sig'))
    model=json.loads(Path('models.json').read_text(encoding='utf-8-sig'))
    for key in [cfg['python'],model['python'],model['weights']]:
        if not Path(key).exists():raise FileNotFoundError(key)
    cfg.update(resultsRoot=str(root/'results'),cacheDir=str(root/'cache'))
    rcedit=find('rcedit-x64.exe')
    nsis=find('makensis.exe')
    icon=root/'build'/'icon.ico'
    icon.parent.mkdir(exist_ok=True)
    Image.open(root.parent/'logo.png').convert('RGBA').resize((256,256)).save(icon,sizes=[(s,s) for s in (16,24,32,48,64,128,256)])
    # Stage an allowlisted app. No scan data, reports, caches or Python environments.
    out.mkdir(exist_ok=True)
    stage=out/'LungStation-staging'
    if stage.exists():raise RuntimeError('Existing staging directory: '+str(stage))
    shutil.copytree('node_modules/electron/dist',stage,ignore=shutil.ignore_patterns('default_app.asar'))
    exe=stage/'LungStation.exe'
    (stage/'electron.exe').rename(exe)
    subprocess.run([rcedit,str(exe),'--set-icon',str(icon),'--set-version-string','ProductName','LungStation',
        '--set-version-string','FileDescription','LungStation CT Workstation','--set-version-string','OriginalFilename','LungStation.exe',
        '--set-file-version','1.1.0','--set-product-version','1.1.0'],check=True)
    target=stage/'resources'/'app'
    target.mkdir()
    for name in ('renderer','engine/faceatlas','node_modules/xel'):
        shutil.copytree(name,target/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    (target/'build').mkdir()
    shutil.copy2(icon,target/'build/icon.ico')
    for name in ('main.js archive_index.js preload.js package.json LICENSE models.json frequency_reference.json qct.py ct_routes.py automatic.py segment.py gpu_runtime.py airway.py vessels.py trees.py registration.py pipeline_qc.py preprocess.py source_qc.py dicom_input.py density_protocol.py lobe_refine.py boundary_analysis.py contour_edits.py slice_cache.py').split():
        shutil.copy2('node_modules/electron/LICENSE' if name=='LICENSE' else name,target/name)
    (target/'config.json').write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf8')
    assert not list(stage.rglob('*.nii*')) and not list(stage.rglob('*.dcm'))
    if folder.exists():
        if not (folder/'LungStation.exe').exists() or folder.is_symlink() or folder.resolve().parent!=out.resolve():raise RuntimeError('Unexpected build folder')
        import time
        folder.rename(out/('LungStation-previous-'+str(time.time_ns())))
    stage.rename(folder)
    if '--dir' not in sys.argv:subprocess.run([nsis,'/V2','installer.nsi'],check=True)
    for path in [folder/'LungStation.exe',out/'LungStation-Setup-x64.exe']:
        if path.exists():print(path.name,path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())
if __name__=='__main__':build()
