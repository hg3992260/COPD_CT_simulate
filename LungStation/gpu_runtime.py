"""Offline CUDA diagnostics shared by segmentation, packaging and the UI."""
import json

TARGETS={'RTX 30':(8,6),'RTX 40':(8,9),'RTX 50':(12,0)}

def compatible(arches,cap):
    # NVIDIA cubins are forward compatible within a compute capability major.
    major,minor=cap
    for n in range(minor,-1,-1):
        flag=f'sm_{major}{n}'
        if flag in arches:return flag
    return None

def compiled(torch):
    # Public get_arch_list() can return [] when the driver is absent.
    flags=getattr(torch._C,'_cuda_getArchFlags',lambda:None)()
    return flags.split() if isinstance(flags,str) and flags else list(torch.cuda.get_arch_list())

def release_check(torch):
    flags=compiled(torch)
    mapping={name:compatible(flags,cc) for name,cc in TARGETS.items()}
    if not all(mapping.values()) or 'sm_120' not in flags or 'sm_86' not in flags:
        raise RuntimeError(f'PyTorch 缺少目标架构 {flags}')
    return mapping

def exercise(torch,index):
    dev=f'cuda:{index}'
    # Exercise nnU-Net operations in both inference precisions.
    with torch.cuda.device(index),torch.inference_mode():
        for dtype in (torch.float32,torch.float16):
            x=torch.ones((1,4,12,12,12),device=dev,dtype=dtype)
            w=torch.ones((8,4,3,3,3),device=dev,dtype=dtype)
            y=torch.nn.functional.conv3d(x,w)
            z=torch.nn.functional.max_pool3d(y,2)
            if z.shape!=(1,8,5,5,5) or not (z==108).all().item():
                raise RuntimeError('CUDA 三维卷积自检数值不一致')
        torch.cuda.synchronize(index)

def probe(torch,requested='auto',*,check=exercise):
    out=dict(device='cpu',torch=str(torch.__version__),cuda=torch.version.cuda,adapters=[],reason='',archList=[])
    if requested=='cpu':
        out['reason']='已指定仅 CPU'
        return out
    try:
        out['archList']=compiled(torch)
        if not torch.cuda.is_available():
            out['reason']='未发现可用 CUDA 设备，请检查 NVIDIA 驱动或继续使用 CPU'
            return out
        for i in range(torch.cuda.device_count()):
            card=dict(index=i,name='GPU '+str(i),status='未测试')
            out['adapters'].append(card)
            try:
                props=torch.cuda.get_device_properties(i)
                cc=props.major,props.minor
                match=compatible(out['archList'],cc)
                card.update(name=props.name,capability=f'{cc[0]}.{cc[1]}',arch=match,
                            memoryGB=round(props.total_memory/1024**3,1))
                if not match:
                    card['status']='架构不受当前 PyTorch 支持'
                    continue
                check(torch,i)
                card['status']='FP32 / FP16 三维卷积通过'
                out.update(device='gpu',index=i,name=props.name,arch=match,capability=card['capability'])
                return out
            except (RuntimeError,AssertionError,OSError,ValueError) as exc:
                card['status']='GPU 自检失败 · '+str(exc).split('\n')[0][:180]
        out['reason']='未找到通过自检的 GPU，使用 CPU'
    except (RuntimeError,AssertionError,OSError,ValueError) as exc:
        out['reason']='CUDA 初始化失败 · '+str(exc).split('\n')[0][:180]
    return out

def diagnostics():
    import os,torch
    result=probe(torch,os.environ.get('LUNG_DEVICE','auto'))
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':diagnostics()
