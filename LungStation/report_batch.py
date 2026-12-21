from validate_batch import *
from html import escape
from collections import Counter
import subprocess
def saveall(name,rows):
    keys=dict.fromkeys(k for r in rows for k in r)
    save(cohort/name,[{k:r.get(k,'') for k in keys} for r in rows])
def reason(k,g):
    if k=='Noise':return '无合格体外空气块'
    if k=='BV1':return '骨架半径下限对应 CSA ≥1 mm²，未输出伪零值'
    if k in ('Height','ESMI','PMI','PiSlope'):return 'DICOM 缺身高或缺标准测量输入'
    if k in ('CTDIvol','DLP'):return '未取得可靠剂量字段或剂量报告'
    if g=='双相与 PRM':return '单期，缺独立呼气序列'
    if g=='肺功能':return '缺肺功能或量表匹配'
    if g=='重建与质控':return '需协议配对或参考测量，掩膜 Dice 见单独对照表'
    if g=='ePRM 与随访':return '需分级模型、双相或纵向资料'
    if g=='黏液栓':return '缺已验证栓子识别与解剖对应'
    if k in ('PA','Ao','PAAo'):return '缺主干与标准测量层面定位'
    return '缺特异模型、标准解剖定位或可靠参考'
def compile_report():
    fields=json.loads(subprocess.check_output(['node','--input-type=module','-e',"import {fields} from './renderer/js/metrics.js';console.log(JSON.stringify(fields))"],cwd=cohort.parents[1],encoding='utf8'))
    sensitivity=[]
    items=[];allchecks=[];overlaps=[];whole=[];regional=[];repeat=[];diffs=[];visuals=[]
    for p in sorted(cohort.glob('CASE_*')):
        case=p.name
        res=json.loads((p/'result.json').read_text(encoding='utf8'))
        d=res['data']['whole_lung']
        checks=read(p/'validation.csv')
        assert len(checks)>=147
        allchecks.extend(checks)
        ov=read(p/'overlap.csv')
        overlaps.extend(ov)
        whole.append({'Case':case,**d})
        for r,row in res['data'].items():regional.append(dict(case=case,region=r,**row))
        if (p/'fresh.json').exists():
            fresh=json.loads((p/'fresh.json').read_text())
            for r,row in fresh.items():
                for k,x in row.items():
                    base=res['data'][r][k]
                    repeat.append(dict(case=case,region=r,key=k,batch=base,new=x,delta=x-base))
        old={r['key']:float(r['reference']) for r in checks if r['region']=='whole_lung' and r['status']=='历史对照'}
        circ=[b for b in res['branches'] if 6<=b['equivalentPi']<=20]
        fit=stats.linregress([b['equivalentPi'] for b in circ],np.sqrt([b['WA'] for b in circ]))
        sensitivity.append(dict(case=case,old=old['Pi10'],contour=d['Pi10'],equivalent=fit.intercept+10*fit.slope,old_n=old['Nfit'],contour_n=d['Nfit'],equivalent_n=len(circ)))
        diffs.append(dict(case=case,**{k:d[k]-old[k] for k in old}))
        for k,name,u,g in fields:
            test=list(dict.fromkeys(c['method'] for c in checks if c['key']==k and c['region']=='whole_lung' and c['status']!='历史对照'))
            assert k not in d or test,k
            items.append({'病例':case,'组':g,'字段':k,'名称':name,'单位':u,'数值':d.get(k,''),'验证方式':' / '.join(test) if k in d else reason(k,g),'历史值':old.get(k,''),'较历史差值':diffs[-1].get(k,'')})
        visuals.append('<article><strong>'+case+'</strong><img src="data:image/png;base64,'+res['pics']['Lobes'][0]+'"><img src="data:image/png;base64,'+res['pics']['Tree'][0]+'"></article>')
    assert not [r for r in allchecks if r['status']=='不符']
    saveall('pi10_sensitivity.csv',sensitivity)
    saveall('metrics.csv',whole);saveall('regional.csv',regional);saveall('availability.csv',items)
    saveall('validation.csv',allchecks);saveall('overlap.csv',overlaps);saveall('historical_delta.csv',diffs)
    if repeat:saveall('repeat.csv',repeat)
    print(Counter(r['status'] for r in allchecks),Counter(r['method'] for r in allchecks))
    for key in ('TLV','LAA','Pi10'):print(key,[round(r[key],5) for r in diffs])
    print('lowest Dice',min(float(x['dice']) for x in overlaps))
    text='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>JNDX · 六例定量复核</title><style>body{background:#101b22;color:#dbe8ee;max-width:1220px;margin:35px auto;padding:0 20px;font:15px/1.65 system-ui}h1,h2,b,a{color:#71dcd6}small{color:#9cb8c8}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:7px;text-align:right;border-bottom:1px solid #324553}th{background:#284252;position:sticky;top:0}td:first-child{text-align:left}section{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}article{background:#162931;padding:10px}strong{display:block}img{width:50%}a{margin-right:14px}input,select{padding:8px;margin:10px}#list{height:600px;overflow:auto}p{max-width:1050px}</style>
    <small>LUNGSTATION　/　JNDX　·　研究用途</small><h1>原始 CT 自动分割与测量复核</h1>
    <p>六例均为单期。使用 TotalSegmentator 297 和 117 独立生成肺叶、管腔、管壁及肺动静脉。按每例最长薄层序列处理。历史对照来自同一数据的旧算法输出，不能替代专家标注。</p>
    <table><tr><th>病例</th><th>肺容积 mL</th><th>LAA %</th><th>ΔLAA 百分点</th><th>TBV mL</th><th>拟合分支</th><th>Pi10 mm</th><th>ΔPi10 mm</th><th>最低 Dice</th></tr>'''
    for row,delta in zip(whole,diffs):
        text+='<tr><td>'+row['Case']+'</td>'+''.join(f'<td>{x:.3f}</td>' for x in (row['TLV'],row['LAA'],delta['LAA'],row['TBV'],row['Nfit'],row['Pi10'],delta['Pi10'],min(float(r['dice']) for r in overlaps if r['case']==row['Case'])))+'</tr>'
    text+='''</table><p>Δ 为新值减旧值。气道正交截面使用实测轮廓周长 6–20 mm 拟合；分支取样和壁分配不同，Pi10 有系统差异，不能与历史值混用。BV1 低于当前估算器的分辨下限。TAC、TVC 使用骨架路径，BA 为邻近圆形动脉候选，均需人工复核。</p>
    <h2>代表切面</h2>左图为肺叶，右图为气道及血管。右图绿色为管腔，黄色为管壁，红色为动脉，蓝色为静脉。<section>'''+''.join(visuals)+'''</section>
    <h2>查看逐项验证</h2><p>范围检查只核对数值界限或顺序。独立复算可检验公式及实现，不证明模型的解剖准确性。第 4、6 例未检出合格体外空气噪声区。</p>'''
    for k,label in [('metrics','全肺结果'),('pi10_sensitivity','Pi10 敏感性'),('regional','48 个区域'),('availability','字段明细'),('validation','复核明细'),('overlap','掩膜 Dice'),('repeat','第六例复跑')]:
        text+=f'<a href="{k}.csv">{label}</a>'
    text+='<div><select id="case">' + ''.join('<option>'+r['Case']+'</option>' for r in whole)+'''</select><input id="filter" placeholder="搜索字段或名称"><label><input id="only" type="checkbox" checked>仅看已有测量</label></div><div id="list"></div><script>const rows='''+json.dumps(items,ensure_ascii=False)+''';
    const q=k=>document.getElementById(k);function draw(){
    const chosen=rows.filter(r=>r.病例===q('case').value&&(!q('only').checked||r.数值!=='')&&[r.字段,r.名称,r.组].join('').toLowerCase().includes(q('filter').value.toLowerCase()))
    q('list').innerHTML='<table><tr>'+Object.keys(rows[0]).slice(1).map(k=>'<th>'+k+'</th>').join('')+'</tr>'+chosen.map(r=>'<tr>'+Object.values(r).slice(1).map(x=>'<td>'+(typeof x==='number'?+x.toFixed(6):x)+'</td>').join('')+'</tr>').join('')+'</table>'}
    document.oninput=draw;draw()</script></html>'''
    (cohort/'review.html').write_text(text,encoding='utf8')
if __name__=='__main__':compile_report()
