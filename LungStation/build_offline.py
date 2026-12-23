"""Windows x64 offline distribution. Never include user results or model caches."""
from pathlib import Path
import sys,json,shutil,os,subprocess
from build_windows import root,out,find
out=Path(os.environ.get('LS_BUILD_ROOT',out)).resolve()
appdir=out/'LungStation-Offline-1.8.1-x64'
res=appdir/'resources'
target=res/'app'
def gui():
    appdir.mkdir(parents=True,exist_ok=True)
    shutil.copytree('node_modules/electron/dist',appdir,ignore=shutil.ignore_patterns('default_app.asar'),dirs_exist_ok=True)
    exe=appdir/'LungStation.exe'
    (appdir/'electron.exe').replace(exe)
    icon=root/'build/icon.ico'
    if not icon.exists():
        from PIL import Image
        icon.parent.mkdir(exist_ok=True)
        Image.open(root.parent/'logo.png').convert('RGBA').resize((256,256)).save(icon)
    subprocess.run([find('rcedit-x64.exe'),str(exe),'--set-icon',str(icon),'--set-version-string','ProductName','LungStation Offline',
        '--set-version-string','FileDescription','LungStation Offline CT Workstation','--set-version-string','OriginalFilename','LungStation.exe',
        '--set-file-version','1.8.1','--set-product-version','1.8.1'],check=True)
    for name in ('renderer','engine/faceatlas','node_modules/xel'):
        shutil.copytree(name,target/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'),dirs_exist_ok=True)
    (target/'build').mkdir(exist_ok=True)
    shutil.copy2(icon,target/'build/icon.ico')
    for name in ('main.js archive_index.js preload.js LICENSE frequency_reference.json qct.py ct_routes.py automatic.py segment.py gpu_runtime.py airway.py vessels.py trees.py registration.py pipeline_qc.py preprocess.py source_qc.py dicom_input.py density_protocol.py lobe_refine.py boundary_analysis.py contour_edits.py slice_cache.py').split():
        shutil.copy2('node_modules/electron/LICENSE' if name=='LICENSE' else name,target/name)
    for name,obj in {'package':dict(name='lungstation-offline',productName='LungStation Offline',main='main.js',version='1.8.1'),
        'config':dict(dataRoot=''),'offline':dict(version='1.8.1'),
        'models':dict(device='auto',python='../runtime/python.exe',weights='../weights')}.items():
        (target/(name+'.json')).write_text(json.dumps(obj),encoding='utf8')
    if (root/'OFFLINE.md').exists():shutil.copy2(root/'OFFLINE.md',appdir/'README.txt')

def check():
    assert (res/'runtime/python.exe').exists()
    for model in (117,291,297):
        file,=(res/'weights').glob(f'Dataset{model}_*/*/fold_0/checkpoint_final.pth')
        if file.stat().st_size<100_000_000:raise ValueError(f'模型文件不完整 {model}')
        for name in ('dataset.json','plans.json','dataset_fingerprint.json'):
            json.loads((file.parents[1]/name).read_text(encoding='utf8'))
    for file in ('torch_cpu.dll','torch_cuda.dll','cudart64_12.dll','cudnn64_9.dll','cublas64_12.dll'):
        assert (res/'runtime/Lib/site-packages/torch/lib'/file).exists()
    assert not any((target/f).exists() for f in ('results','cache','logs','legacy-source'))
    assert not list(appdir.rglob('input.json'))
    for f in ['models.json','config.json']:
        assert ':' not in ''.join(json.loads((target/f).read_text()).values())
    forbidden=[p for p in appdir.rglob('*') if p.is_file() and p.name.lower().endswith(('.dcm','.nii','.nii.gz','.dicom'))]
    if forbidden:raise RuntimeError(forbidden[:4])
    cmd="import torch,torchvision,gpu_runtime;assert torch.__version__=='2.11.0+cu128' and torchvision.__version__=='0.26.0+cu128';print(gpu_runtime.release_check(torch))"
    subprocess.run([res/'runtime/python.exe','-B','-X','utf8','-c',cmd],check=True)
    print('Private runtime, CUDA, model and privacy checks passed',flush=True)

if __name__=='__main__':
    os.chdir(root)
    if '--gui' in sys.argv:gui()
    elif '--installer' in sys.argv:
        check()
        compiler=Path('build/offline/compiler/tools/ISCC.exe').resolve()
        if not compiler.exists():subprocess.run([sys.executable,'build_compiler.py'],check=True)
        subprocess.run([compiler,'/Qp','/DBuildRoot='+str(out),'offline.iss'],check=True)
    else:
        py=json.loads(Path('models.json').read_text())['python']
        if not Path('build/offline/override/SimpleITK').is_dir():
            subprocess.run([py,'-m','pip','install','--no-compile','--only-binary=:all:','--no-deps','--target','build/offline/override','SimpleITK==2.5.5'],check=True)
        subprocess.run([py,'-X','utf8','prepare_rtx.py'],check=True)
        subprocess.run([py,'-X','utf8','bundle_runtime.py'],check=True)
        gui()
        subprocess.run([sys.executable,'build_offline.py','--installer'],check=True)
