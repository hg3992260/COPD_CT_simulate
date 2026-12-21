import csv,json
from pathlib import Path
out=Path('results/v15')
def read(p):return json.loads(p.read_text(encoding='utf8'))
release=read(out/'release.json')
cpu=read(Path('build/offline/cpu15/rtx.json'))
gpu=read(out/'v15bgpu.json')
with (out/'measurements.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
assert len({r['case'] for r in rows})==6
audits=read(out/'refinement.json')
body=['# LungStation Offline 1.5.0 验证记录','',
'## 2026 年 12 月 21 日 · Windows x64','',
f"完成静默安装和 {release['files']:,} 个文件的逐文件 SHA-256 校验。测试以新配置启动，移除宿主 Python、CUDA 和网络依赖。CPU 测试在同一主机屏蔽 CUDA 后运行。",'',
'| 吸气样本 | 模型使用设备 | 总用时（秒） | 收到分块进度次数 | 全肺 LAA−950% |',
'| --- | --- | ---: | ---: | ---: |']
for k,d in [('离线目录版',cpu),('安装后',gpu)]:
    body.append(f"| {k} | {', '.join(d['device'])} | {d['seconds']} | {d['tiles']} | {d['LAA']:.3f} |")
body+=['','## 六例边界上采样复核','',
'从原始 DICOM 读取几何和 HU，复用已校验的原始与 1 mm 网格模型掩膜，在新流程中重新做边界处理和定量。每个边界体素按三个轴各取 2 点，分别插值各叶的归属权重，合并八点结果后回到分析网格。前值为旧版最近邻回映，后值为启用上采样。','',
'| 病例 | 前 LAA % | 后 LAA % | 差（百分点） | ΔTLV mL | 五叶最低 Dice | 复核 |',
'| --- | ---: | ---: | ---: | ---: | ---: | --- |']
for q in audits:
    name=q['case']
    result=read(out/(name+'.json'))
    x=q['refinement']
    assert abs(x['mappedLAA']-result['checks']['LAA'])<1e-6
    body.append(f"| {name} | {x['nativeLAA']:.4f} | {x['mappedLAA']:.4f} | {x['delta_pp']:+.4f} | {x['deltaML']:+.3f} | {min(x['lobeDice']):.4f} | "+('需核对' if q.get('warnings') else '未触发')+' |')
body+=['',f"共记录 {len(rows)} 条区域参数对照。见 [逐项结果](measurements.csv)。核验内容包括八区域分母、两侧及五叶加总、TBV 分箱、动静脉加总和按气道分支重新拟合 Pi10。", '',
'六例共 48 个分区的 TLV、LAA−950% 均有变化。六例全肺 TBV 均有变化，Pi10、WA、TAC 没有变化。','',
'六例 LAA 变化方向一致，旧结果与新结果应分开标记。0.1 个百分点和单叶 Dice 0.98 是程序的复核提示阈值，未经临床验证。第 4 例触发了变化量提示。', '',
'球形测试体的边界误分体素从 7,141 降到 2,986，取各列最外层体素半径（大于 10.5 mm）计算的标准差从 0.249 降到 0.118 mm。六例实际数据没有专家标注，前后 Dice 只用于描述一致性，不能证明解剖精度提高。','',
'## 操作与测试范围','',
'在 Med-Atlas 选择工作目录，切到肺部 CT 参数看板会自动识别。需要特定序列时点击“浏览 Atlas 序列”，或在 Atlas 加载后点击“取 Atlas 序列”。多检查或吸呼配对需人工复核。','',
'进度百分比针对当前步骤。模型初始化、配准等步骤展示已用时间、进程活动和最近进度更新时间。进程 CPU 秒数为当前存活进程的累计值，多线程时可以超过实际用时，子进程退出后也可下降。','',
'“载入六例存档”可选择原 results 文件夹，或选择 [数值存档](six_cases) 目录。数值存档保留历史计算值和质控记录，不含原图及预览图。参数模板默认选中所有参数，筛选后点“仅选筛选项”收窄导出范围。','',
'研究用途。安装包未附病例，数值存档应按机构要求管理。']
(out/'验证记录.md').write_text('\n'.join(body)+'\n',encoding='utf8')
