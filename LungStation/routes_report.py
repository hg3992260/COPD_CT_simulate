"""Check all coded output, generate a local report without UIDs or source paths."""
import csv,zipfile,html
from regression_routes import *
codes=['S%02d'%j for j in range(1,10)]
series=['IN','EX']+codes
spec=[k for k in codes if k!='S06']
labels=dict(single='单期肺 CT',spectral='能谱对照',contrast='增强多期',respiratory='吸呼双期')
def csvout(fname,rows):
    with (dest/fname).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        w.writeheader();w.writerows(rows)
def table(head,rows):
    def line(row,tag):
        return '<tr>'+''.join(f'<{tag}>'+html.escape(str(v))+f'</{tag}>' for v in row)+'</tr>'
    return '<div class="scroll"><table><thead>'+line(head,'th')+'</thead><tbody>'+''.join(line(row,'td') for row in rows)+'</tbody></table></div>'
def build(partial,release):
    previous={}
    with (old/'pair_screen.csv').open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            previous[(r['组别'],*sorted([r['序列A'],r['序列B']]))]=r
    pairs=[];sources=[];invent=[];summary=[];metric=[];runs={};rows=[];branch=[];samples=[]
    for k in series:
        cat=read(work/(k+'.json'));plans=cat['plans']
        assert not plans['respiratory']
        for pair in cat['pairs']:
            prev=previous[(k,*sorted([pair['a'],pair['b']]))]
            pairs.append(dict(**pair,relation=prev['关系'],v120=prev['程序配对函数'],v130='拦截'))
        for x in plans['single']:
            info=x['first']['info']
            sources.append(dict(case=k,number=info['number'],phase=info['phaseLabel'],type=info['reconLabel'],kernel=info['kernel'],kVp=info['kvp'],slices=info['count'],evidence=' / '.join(info['evidence'])))
        invent.append([k,cat['read'],len(plans['single']),len(plans['spectral']),len(plans['contrast']),len(plans['respiratory']),labels[cat['recommended']]])
    assert sum(i[1] for i in invent[2:])==21933 and len(pairs)==99 and len(sources)==48
    assert sum(i[3] for i in invent)==17 and sum(i[4] for i in invent)==17
    assert sum(p['v120']=='放行' for p in pairs)==77 and sum(p['relation'].startswith('动静脉') for p in pairs)==33
    for mode,group in [('single',series),('spectral',spec),('contrast',codes)]:
        runs[mode]=[]
        for k in group:
            f=dest/(mode+'_'+k+'.json')
            if partial and not f.exists():continue
            r=read(f)
            check(k,mode,r)
            a=r['qc']['insp']['series']
            b=r['qc'].get('other',{}).get('series')
            x=r['data']['whole_lung'];y=r['comparisonData'].get('whole_lung')
            def keyrow(d):return [round(d['TLV'],2),round(d['LAA'],5),round(d['MLD'],2)]
            row=[k,a['number']+' / '+b['number'] if b else a['number'],*keyrow(x)]
            if b:row.extend([*keyrow(y),round(y['LAA']-x['LAA'],5)])
            else:row.extend([round(x['TBV'],2),x['TAC'],round(x['Pi10'],3)])
            runs[mode].append(row)
            for tag,obj in [('insp',r['data']),('other',r['comparisonData'])]:
                if not obj:continue
                qc=r['qc'][tag];info=qc['series']
                meta=dict(case=k,workflow=mode,role='主序列' if tag=='insp' else '对照',series=info['number'],phase=info['phaseLabel'],reconstruction=info['reconLabel'])
                summary.append(dict(**meta,profile=qc['profile'],mode=qc['mode'],warnings=' / '.join(qc['warnings']),**obj['whole_lung']))
                for reg,d in obj.items():
                    rows.append(dict(**meta,region=reg,**d))
                    for field,value in d.items():metric.append(dict(**meta,region=reg,field=field,value=value))
                branch.extend(dict(**meta,**item) for item in r.get('branches' if tag=='insp' else 'comparisonBranches',[]))
    for j in (2,3):
        d=read(dest/f'respiratory_{j}.json')['data']['whole_lung']
        assert d['Coverage']>99 and d['Folds']==0 and abs(sum(d[x] for x in ('Normal','Emph','fSAD','EE'))-100)<1.e-4
        samples.append(['恒等' if j==2 else '平移 2 mm']+[round(d[k],4) for k in ('Coverage','Folds','V','Normal','fSAD','Emph','EE')])
    rejected=[]
    for name in ['local_pair','kernel_pair','energy_pair','av_S01','av_S06','av_S09']:
        x=read(dest/(name+'.json'))
        assert x['blocked'] and 'data' not in x
        rejected.append([name,x['reason'].replace('ValueError: ','')])
    print('passed',[(k,len(v)) for k,v in runs.items()],'regions',len(rows),'values',len(metric),'branches',len(branch),flush=True)
    if partial:return
    assert len(rows)==(11+8*2+9*2)*8
    assert len([m for m in metric if m['workflow']=='single'])==1520
    for key,values in {'pairs':pairs,'sources':sources,'summary':summary,'regional':rows,'metrics':metric,'branches':branch}.items():
        csvout(key+'.csv',values)
    h="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LungStation 1.3.0 · 四模式回归测试</title><style>
body{margin:0 auto;max-width:1140px;padding:32px 22px;background:#0b151e;color:#d9e7ee;font:15px/1.78 'Segoe UI','Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
h1{font-size:29px;margin:12px 0}h2{font-size:21px;color:#66dece;margin:29px 0 8px}small{color:#b1c7d1}b,a{color:#62e0cd}a{margin-right:18px}aside{margin:18px 0;padding:14px 18px;background:#21323b;border-left:3px solid #5cdbce}
.warn{color:#ffcd92;background:#30291f;border-color:#d8a469}.scroll{overflow:auto;margin:12px 0}
table{border-spacing:0;width:100%;white-space:nowrap;font-size:14px}td,th{padding:7px 12px;text-align:right;border-bottom:1px solid #24404e}
th{background:#1d3746}td:first-child,th:first-child{text-align:left}tr:nth-child(even){background:#112431}tr:hover{background:#203946}
code{overflow-wrap:anywhere}nav{display:flex;flex-wrap:wrap}summary{cursor:pointer}
</style><small>LUNGSTATION　/　WINDOWS x64　/　2026-12-21</small><h1>四种 CT 模式与呼吸配对校验</h1>
<aside><b>11 套单期、8 组能谱、9 组增强完成实际量化，2 组合成吸呼对照通过。</b><br>原始检查中的 99 对候选序列均未获准进入吸呼配准，其中 33 对为动静脉组合。此前版本的配对函数曾放行 77 对。</aside>
<aside class="warn">未发现可确认的真实吸气与呼气配对。合成对照使用粗分割，验证了配准与分类流程，无法据此判定真实双期分割和配准的临床精度。检查标签缺失或矛盾时，程序拒绝呼吸配准。错误的源标签仍需人工核实。</aside>
<nav><a href="summary.csv">全肺总表</a><a href="sources.csv">序列识别</a><a href="pairs.csv">99 对复核</a><a href="regional.csv">分区结果</a><a href="metrics.csv">指标长表</a><a href="branches.csv">分支明细</a></nav>
<h2>导入与识别</h2>IN 和 EX 分别为本地“吸气”和“呼气”目录。S01–S09 为能谱目录的 9 次检查，共 21,933 份 DICOM、118 个序列。逐层核验后得到 46 个主要轴位序列。重建类型与增强时相独立识别，候选组合可同时属于多个分析场景。"""
    h+=table(['来源','文件','单期序列','能谱配对','增强配对','呼吸配对','首选模式'],invent)
    h+='<p>每次检查选一组代表组合执行对应模式。能谱和增强分别识别出 17 组候选。其余组合只做识别或配对检查。每组采用独立质控，S06 自动选择 512³ 宽视野。</p>'
    h+='<h2>单期肺 CT</h2>新旧版逐项比较 1,520 个分区指标值。差异在设定的数值容差内（绝对 10⁻⁵ 或相对 10⁻⁶）。5 mm 厚层的细小结构和 Pi10 拟合需另行核实。'
    h+=table(['来源','序列','TLV (mL)','LAA (%)','MLD (HU)','TBV (mL)','TAC','Pi10 (mm)'],runs['single'])
    for mode,title,note in [('spectral','能谱 CT','静脉混合能 120 kVp 与高能 140 kV 在同一空间肺掩膜内复算原图密度。S06 没有成对的能量标记，未进入能谱模式。'),('contrast','增强多期 CT','主序列为动脉期，对照为静脉期。两期分别分割、计算全肺及分区指标。只比较汇总值，不作呼吸配准。')]:
        h+='<h2>'+title+'</h2>'+note+' LAA 为低于 −950 HU 的区域占比。差值为对照减主序列，单位为百分点。'
        h+=table(['来源','序列','TLV (mL)','LAA (%)','MLD (HU)','对照 TLV','对照 LAA','对照 MLD','Δ LAA'],runs[mode])
    h+='<h2>吸呼双期 CT</h2>两组人工 DICOM 正对照。PRM 四类合计 100%，V 为 100 倍雅可比行列式。'
    h+=table(['输入','覆盖率 %','折叠率 %','V %','正常 %','fSAD %','Emph %','EE %'],samples)
    h+='<h2>直接请求的拦截验证</h2>在自动识别之外，显式把以下组合提交到双期入口，核对是否在配准前被拒绝。'+table(['测试','拒绝原因'],rejected)
    h+=f'<p>实际输出 {len(rows)} 条分区记录、{len(metric):,} 个指标值和 {len(branch):,} 条气道分支记录，包含跨模式复用的序列。使用离线发行目录的解释器和模型，原图重新读取，按图像内容和几何复用已有分割缓存。测试验证数据流及数值一致性，未做人工标注准确度评价。</p>'
    if release:
        audit=read(dest/'release.json')
        h+=f'<h2>离线安装与运行</h2>临时目录全新安装后核验 {audit["files"]:,} 个文件，安装包 SHA-256<br><code>{audit["sha256"]}</code>'
        cpu=(ROOT/'logs/rcpu.txt').read_text(encoding='utf8')
        installed=(ROOT/'logs/riapp.txt').read_text(encoding='utf8')
        cpu_values=next(x.split('complete ',1)[1] for x in cpu.splitlines() if 'Fresh CPU complete' in x)
        gpu_values=next(x.split('complete ',1)[1] for x in installed.splitlines() if 'Fresh automatic EXE complete' in x)
        h+='<p>同一台 Windows 电脑，用户配置和缓存均为新建。使用本地 IN 目录，两次都从原图运行八区域分析。</p>'
        h+=table(['环境','界面返回的全肺指标'],[['发行目录 · 禁用 GPU，强制 CPU',cpu_values],['全新安装 · 自动选设备',gpu_values]])
        cold=read(dest/'cold.json')
        h+='<h2>清空缓存后的重现性</h2><p>上方 1,520 个数值的对比复用了已有分割缓存。另对 IN 原图冷启动推理，按原始 HU 和每个新掩膜独立重数。首次安装测试用界面文本 7.119% 做完全匹配，实际为 7.118%，该断言失败。复测按项目 test_offline.py 已有的 LAA 误差小于 0.1 个百分点校验，未更改安装包。该容差用于工程回归。</p>'
        h+=table(['运行','肺体素','低密度体素','LAA (%)','相对基准差值 (百分点)','掩膜差异体素','Dice'],[[label,d['n'],d['low'],round(d['LAA'],7),round(d.get('delta_pp',0),7),d.get('changed',0),round(d.get('dice',1),7)] for key,label in [('baseline','旧缓存'),('gpu1','安装版 GPU 第一次'),('gpu2','安装版 GPU 第二次'),('cpu','发行目录 CPU')] for d in [cold[key]]])
        h+='<p>未在另一台物理无独显电脑上测试。安装后再次从应用提交 S06 动静脉强制配对请求，程序在配准前拦截。界面联调还包括两种对照窗口、模式切换、吸呼确认和图层。CSV 内容通过导出函数逐行校验。</p>'
    (dest/'review.html').write_text(h+'</html>',encoding='utf8')
    with zipfile.ZipFile(dest.parent/'LungStation-1.3.0-validation.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ['review.html','summary.csv','sources.csv','pairs.csv','regional.csv','metrics.csv','branches.csv']+(['release.json','cold.json'] if release else []):
            z.write(dest/name,name)
if __name__=='__main__':build('--partial' in sys.argv,'--release' in sys.argv)
