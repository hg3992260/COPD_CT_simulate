"""Offline segmentation worker. Device selection and retries are local to this process."""
from pathlib import Path
import os,sys,json,time,gc,traceback
base=Path(__file__).resolve().parent

def pick_device(torch,requested,report=None):
    from gpu_runtime import probe
    result=probe(torch,requested)
    if report is not None:report.update(result)
    return result['device']

def infer(cases,anatomy_only=False,*,fine=False):
    cfg=json.loads((base/'models.json').read_text(encoding='utf8'))
    weights=(base/cfg['weights']).resolve()
    home=Path(os.environ.get('LUNG_CACHE',base/'cache'))/'modelhome'
    home.mkdir(exist_ok=True,parents=True)
    config=home/'config.json'
    if not config.exists():
        config.write_text(json.dumps(dict(totalseg_id='offline',send_usage_stats=False,prediction_counter=0,statistics_disclaimer_shown=True)))
    requested=os.environ.get('LUNG_DEVICE',cfg.get('device','auto'))
    if requested=='cpu':os.environ['CUDA_VISIBLE_DEVICES']='-1'
    os.environ.update(TOTALSEG_WEIGHTS_PATH=str(weights),TOTALSEG_HOME_DIR=str(home),nnUNet_compile='false',
        OMP_NUM_THREADS='6',OPENBLAS_NUM_THREADS='1',HF_HUB_OFFLINE='1',MPLBACKEND='Agg')
    import torch
    from totalsegmentator import python_api as api
    # nnU-Net updates its disabled tqdm counter after each sliding-window tile.
    from nnunetv2.inference import predict_from_raw_data as prediction
    class TileCounter(prediction.tqdm):
        def __init__(self,*args,**kwargs):
            self.tiles=kwargs.get('total') if not args and kwargs.get('desc') is None else None
            self.done=0
            super().__init__(*args,**kwargs)
        def update(self,n=1):
            if self.tiles:
                self.done+=n
                print('TILES',self.done,self.tiles,file=sys.__stdout__,flush=True)
            return super().update(n)
    prediction.tqdm=TileCounter
    if fine:
        # Only the full-field organ network contains the five lobe labels.
        # Avoid roi_subset, which would use a coarse localization mask.
        original_config=api.get_task_config
        def organs(*args,**kwargs):
            cfg=original_config(*args,**kwargs).copy()
            if 291 not in cfg['task_id']:raise RuntimeError('未找到 1.5 mm 器官模型')
            cfg['task_id']=[291]
            return cfg
        api.get_task_config=organs
    def require_local(task,*args,**kwargs):
        if int(task) not in ((291,) if fine else (117,297)) or not any(weights.glob(f'Dataset{int(task):03d}_*/*/fold_0/checkpoint_final.pth')):
            raise FileNotFoundError(f'缺少本地模型 {task}，请重新安装完整离线包')
    api.download_pretrained_weights=require_local
    api.send_usage_stats=lambda *args,**kw:None
    report={}
    device=pick_device(torch,requested,report)
    print('RUNTIME '+json.dumps(report,ensure_ascii=False),flush=True)
    if device=='gpu':torch.cuda.set_device(report['index'])
    print('DEVICE',device,flush=True)
    tasks=[('total','fine291')] if fine else [('total','anatomy'),('lung_vessels','tree')]
    for task,filename in tasks:
        if anatomy_only and task=='lung_vessels':continue
        for loc in cases:
            path=Path(loc)
            file=path/(filename+'.nii.gz')
            if file.exists():continue
            start=time.time()
            print(path.name,task,'start',device,flush=True)
            tmp=path/(filename+'.tmp.nii.gz')
            def predict():
                api.totalsegmentator(path/'image.nii.gz',tmp,task=task,ml=True,fast=task=='total' and not fine,quiet=True,
                    nr_thr_saving=1,nr_thr_resamp=1,device=('gpu:'+str(report['index'])) if device=='gpu' else 'cpu')
            try:predict()
            except (RuntimeError,AssertionError,OSError) as exc:
                if device!='gpu' or not any(x in str(exc).lower() for x in ('cuda','cudnn','cublas','nvrtc','nvidia','out of memory','driver','no kernel image','device kernel','unsupported toolchain','cufft','cusparse')):raise
                traceback.print_exc()
                device='cpu'
                print('DEVICE cpu fallback',flush=True)
            else:
                tmp.replace(file)
            if not file.exists():
                gc.collect()
                try:torch.cuda.empty_cache()
                except (AssertionError,OSError,RuntimeError):pass
                tmp.unlink(missing_ok=True)
                predict()
                tmp.replace(file)
            (path/(filename+'.device')).write_text(device,encoding='ascii')
            if device=='gpu':torch.cuda.empty_cache()
            print(path.name,task,round(time.time()-start,2),device,flush=True)
if __name__=='__main__':infer([x for x in sys.argv[1:] if x not in ('--anatomy-only','--fine')],'--anatomy-only' in sys.argv,fine='--fine' in sys.argv)
