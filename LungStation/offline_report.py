"""Publish validation records without case paths, source UIDs, images or user names."""
from pathlib import Path
import sys,json,csv,shutil,hashlib
root=Path(__file__).resolve().parent
work=root/'build/offline'
logs=root/'logs'
out=root/'results/offline_validation'
out.mkdir(exist_ok=True,parents=True)
exe=root.parent/'dist/LungStation-Offline-1.2.0-x64.exe'
def read(p):return json.loads(p.read_text(encoding='utf8'))
def table(path,data):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    meta=read(logs/'release-audit.json')
    assert meta['installer_bytes']==exe.stat().st_size
    manifest=read(logs/'release-manifest.json')
    assert len(manifest)==meta['files']
    assert 'Ran 27 tests' in (logs/'releaseCore.err').read_text(encoding='utf8') and (logs/'releaseCore.err').read_text(encoding='utf8').strip().endswith('OK')
    assert 'Atlas passed' in (logs/'releaseAtlas.txt').read_text()
    assert 'Clean exit OK' in (logs/'releaseUI.txt').read_text() and (logs/'releaseUI.txt').read_text().count('3 variants OK')==6
    for f in ['releaseUI.txt','releaseCore.err','releaseAtlas.txt','release-audit.json','release-manifest.json']:
        shutil.copy2(logs/f,out/f.replace('.err','.txt'))
    shutil.copy2(exe.parent/'LungStation-Offline-x64/resources/runtime/versions.json',out/'versions.json')
    checksum=meta['sha256']+'  '+exe.name+'\n'
    (exe.parent/(exe.name+'.sha256')).write_text(checksum,encoding='ascii')
    names={r['key']:(r['name'],r['unit']) for r in csv.DictReader((root/'results/grid_study/summary.csv').open(encoding='utf-8-sig'))}
    sums=[];rows=[];pair={}
    for tag,n in [('releaseGPU',6),('releaseCPU',1),('standaloneGPU',1),('standaloneCPU',1)]:
        files=sorted((work/tag).glob('CASE_??.json'))
        if '--partial' not in sys.argv:
            assert len(files)==n,tag
            assert 'Clean exit OK' in (logs/(tag+'.txt')).read_text(encoding='utf8'),tag
            assert len(list((work/tag/'offline-cache/qct').glob('*/*.device')))==3*n
        for f in files:
            d=read(f);ms=d.pop('measurements')
            data={x['key']:x for x in ms if x['region']=='whole_lung'}
            assert not any(x['delta']==None for x in ms)
            r=dict(run=tag,**d,fields=len(ms),TLV=data['TLV']['actual'],TBV=data['TBV']['actual'],Pi10=data['Pi10']['actual'],
                max_regional_LAA_pp=max(abs(m['delta']) for m in ms if m['key']=='LAA'))
            sums.append(r)
            for m in ms:
                key=m['key'];name,unit=names[key]
                rows.append(dict(run=tag,**m,name=name,unit=unit))
                if tag.startswith('release') and m['case']=='CASE_06':
                    z=pair.setdefault((m['region'],key),dict(region=m['region'],key=key,name=name,unit=unit))
                    z[d['device']]=m['actual']
    if not sums:return
    table(out/'cases.csv',sums);table(out/'fields.csv',rows)
    for z in pair.values():
        if 'gpu' in z and 'cpu' in z:z['cpu_minus_gpu']=z['cpu']-z['gpu']
    if pair:table(out/'devices.csv',list(pair.values()))
    if '--partial' in sys.argv:return
    gpu=[r for r in sums if r['run']=='releaseGPU']
    cpu=next(r for r in sums if r['run']=='releaseCPU')
    assert sum(r['fields'] for r in gpu)==826 and len(pair)==137
    assert digest(exe)==meta['sha256']
    fields={}
    for item in rows:
        if item['run']=='releaseGPU' and item['region']=='whole_lung':
            fields.setdefault(item['key'],[]).append(item)
    change=[]
    for k,v in fields.items():
        m=max(v,key=lambda a:abs(a['delta']))
        change.append(dict(key=k,name=m['name'],unit=m['unit'],n=len(v),avg_abs=sum(abs(i['delta']) for i in v)/len(v),
            max_abs=abs(m['delta']),case=m['case'] if m['delta'] else '',reference=m['reference'],actual=m['actual']))
    table(out/'whole_lung.csv',change)
    highlights=''
    for k in ['TLV','LAA','LAAvol','TBV','BV5','TVC','VC5','TAC','WApc','Pi10']:
        item=next(i for i in change if i['key']==k)
        unit='百分点' if item['unit']=='%' else item['unit']
        highlights+=f"|{k}|{item['name']}|{unit}|{item['avg_abs']:.6f}|{item['max_abs']:.6f}|{item['case'] or '全部一致'}|\n"
    report=f"""# LungStation Offline 1.2.0 · Windows x64 验收

安装程序 **{exe.name}** 共 {meta['installer_bytes']:,} 字节，安装负载 {meta['installed_bytes']:,} 字节。已在另一块盘的全新中文路径中静默安装，核对全部 {meta['files']:,} 个发布文件的 SHA-256。安装器自建的卸载文件单独保留。

安装程序 SHA-256 为 `{meta['sha256']}`。

## 验收条件

- 机器为 Windows x64、Intel Core i9-12900KF、NVIDIA RTX 3080。程序与数据在本机运行。未在第二台物理设备上复测。
- 隔离运行时目录并隐藏系统 Python、Conda 和 CUDA 工具链。包内解释器只从自身库目录和应用模块目录导入。分割程序仅检查本地权重，模型下载和使用统计已关闭。
- 每轮均使用独立空缓存，通过实际打包的 Electron 看板计算接口读取原始 DICOM。使用 1 mm 标准肺叶回映方案，验证 8 个区域、阈值体积和百分比、容积加和、血管分箱、支气管拟合、三方向切片与正常退出。
- 安装版 GPU 完整回放 6 例。CPU 使用第 6 例，隐藏 CUDA 设备并禁用 Electron GPU 加速，默认自动选择 CPU。独立目录版另测第 6 例手动 CPU 与自动 GPU。计时含冷启动分割与量化，存在并发和磁盘负载，不能用作性能承诺。
- 独立的存档界面测试通过两页切换、6 例 × 3 套结果、报告检索筛选和正常退出。存档由外部测试目录提供，未随安装程序分发。
- 包内 Python 通过 27 项检查。Med-Atlas 实测载入、三方向重建、三维渲染、切割与撤销，并检查进程退出。

## 安装版结果

|病例|设备|耗时（秒）|全肺字段|分支数|LAA−950%|与原回映对照差（百分点）|全肺容积 mL|TBV mL|Pi10 mm|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
"""
    for r in gpu+[cpu]:
        report+=f"|{r['case']}|{r['device'].upper()}|{r['seconds']:.1f}|{r['n']}|{r['branches']}|{r['LAA']:.5f}|{r['delta']:+.5f}|{r['TLV']:.2f}|{r['TBV']:.2f}|{r['Pi10']:.4f}|\n"
    report+=f"""
六例共比对 {sum(r['fields'] for r in gpu)} 个区域字段值，全肺 LAA 最大绝对差 {max(abs(r['delta']) for r in gpu):.6f} 个百分点。第 6 例 CPU 相对 GPU 的全肺 LAA 差异为 {pair['whole_lung','LAA']['cpu_minus_gpu']:+.6f} 个百分点。浮点精度、分割边界与细小分支拓扑差异均可能影响结果，详见 [逐字段表](fields.csv) 和 [相同病例的设备对照](devices.csv)。

## 重点指标差异

下表比较安装版 GPU 和原回映存档，统计 6 例全肺差值的绝对值。最大差相同时显示首例。另附 [全肺全部实测字段差异](whole_lung.csv)。

|字段|指标|单位|平均绝对差|最大绝对差|最大差病例|
|---|---|---|---:|---:|---|
{highlights}

本次衡量部署与原始工作站计算的一致性。所有病例均为单期，不具备真实双相对照和专家金标准。双相配准使用合成数据做回归。CPU 模式测试限制了 GPU 的可见性，未实际拔除显卡、卸载驱动或切断整机网络。图形驱动仍需支持 Med-Atlas 三维 OpenGL 显示。

[汇总表](cases.csv) · [运行时版本](versions.json) · [安装清单](release-manifest.json) · [核心测试](releaseCore.txt) · [三维测试](releaseAtlas.txt) · [存档界面](releaseUI.txt)
"""
    (out/'验收报告.md').write_text(report,encoding='utf8')
    print('PASS',len(sums),len(rows),meta)
if __name__=='__main__':main()
