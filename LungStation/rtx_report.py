"""Create a hardware validation record without image identifiers."""
from pathlib import Path
import json,sys,hashlib,subprocess
root=Path(__file__).resolve().parent
out=root/'results/rtx14'
def load(name):return json.loads((out/(name+'.json')).read_text(encoding='utf8'))
info=load('release')
target=Path((root/'build/rtx14/installed.txt').read_text(encoding='utf8'))
app=target/'resources/app'
python=target/'resources/runtime/python.exe'
cmd="import json,torch,torchvision,gpu_runtime as g;print(json.dumps(dict(torch=str(torch.__version__),vision=torchvision.__version__,cuda=torch.version.cuda,cudnn=torch.backends.cudnn.version(),arches=g.compiled(torch),mapping=g.release_check(torch),probe=g.probe(torch))))"
stats=json.loads(subprocess.check_output([python,'-B','-X','utf8','-c',cmd],cwd=app))
subprocess.run([sys.executable,root/'build/rtx14/binaries.py',target/'resources/runtime/Lib/site-packages'],cwd=root,check=True)
cubins=load('cubins')
assert stats['probe']['device']=='gpu'
(out/'gpu.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
exe=root.parent/'dist/LungStation-Offline-1.4.0-x64.exe'
with exe.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==info['sha256']
assert info['sha256']==Path(str(exe)+'.sha256').read_text().split()[0]
lines=['# LungStation Offline 1.4.0 显卡兼容性验证','',
'2026-12-21　·　Windows x64　·　离线发行版','',
f"内置 PyTorch {stats['torch']}、TorchVision {stats['vision']}、CUDA {stats['cuda']} 和 cuDNN（版本号 {stats['cudnn']}）。",
'','从安装目录内的 PyTorch 二进制读取到以下架构。','',
'`'+' '.join(stats['arches'])+'`','','| 显卡 | 计算能力 | 内核 | 证据 |','|---|---|---|---|',
'| GeForce RTX 30 | 8.6 | sm_86 | RTX 3080 实机三维卷积和 CT 分割 |',
'| GeForce RTX 40 | 8.9 | sm_86 | 同一主版本二进制兼容，未在 40 系实机推理 |',
'| GeForce RTX 50 | 12.0 | sm_120 | 已确认编译目标，未在 50 系实机推理 |','',
'使用 NVIDIA cuobjdump 检查安装目录内的二进制。以下是各架构的嵌入式 ELF 条目数。','',
'| 组件 | sm_86 | sm_120 |','|---|---|---|',
*[f"| {k} | {c['sm_86']} | {c['sm_120']} |" for k,c in cubins.items()],'',
'[NVIDIA 显卡计算能力](https://developer.nvidia.com/cuda/gpus) · [Ada 兼容说明](https://docs.nvidia.com/cuda/ada-compatibility-guide/index.html) · [PyTorch 官方发行组合](https://pytorch.org/get-started/previous-versions/)',
'','## 独立运行测试','',
'使用同一台电脑，每次使用空白用户目录，从原始 DICOM 运行，核验两个模型及标准网格分割任务的实际执行设备。CPU 测试通过隐藏 CUDA 设备并保留自动选择完成。测试为工程验证。','',
'| 测试环境 | 程序返回的全肺结果 | 实际设备 |','|---|---|---|']
for key,title in [('rtx14agpu','发行目录 GPU'),('rtx14acpu','发行目录 CPU 回退'),('rtx14bgpu','全新安装 GPU')]:
    r=load(key)
    lines.append('| '+title+' | '+r['summary']+' | '+', '.join(r['device'])+' |')
lines+=['','## 在目标电脑检查','',
'在“肺部 CT 参数看板”选择自动设备模式，再点击“检测计算设备”。GPU 通过后会显示型号、计算能力和 FP32 / FP16 三维卷积测试结果。安装包内置 CUDA 用户态库，目标机器仍须安装支持其显卡的 NVIDIA 驱动。显存不足、驱动或架构不匹配时会尝试 CPU。','',
f"全新安装的 {info['files']:,} 个发行文件逐个比对通过。安装包大小为 {info['bytes']:,} 字节。",'','SHA-256　`'+info['sha256']+'`','']
(out/'verification.md').write_text('\n'.join(lines),encoding='utf8')
print('Report verified',info,stats['mapping'])
