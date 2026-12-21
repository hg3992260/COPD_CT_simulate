"""Publish de-identified QC summary from standalone test output."""
from pathlib import Path
import json,csv
from html import escape
from preprocess import BASE

def publish():
    folder=BASE/'results'/'preflight'
    cases=[json.loads(x.read_text(encoding='utf8')) for x in sorted(folder.glob('CASE_??.json'))]
    assert len(cases)==6
    rows=[];body=''
    for q in cases:
        raw,std,adj=(q[k] for k in ('native','standard','corrected'))
        r={k:q[k] for k in ['case','scanner','kernel','inputSize','inputSpacing','thickness','outputSize','outputSpacing','bandBefore','bandGains','bandAfter']}
        for k in ['native','standard','corrected']:
            r.update({k+'_'+key:v for key,v in q[k].items()})
        for k in ['standard','corrected']:
            r[k+'_delta_pp']=q[k]['LAA']-raw['LAA']
        r['TLV_change_pct']=100*(std['TLV']/raw['TLV']-1)
        rows.append(r)
        body+='<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in [q['case'],q['scanner'],' × '.join(f'{x:.4g}' for x in q['inputSpacing']),q['thickness'],f"{raw['LAA']:.2f}",f"{std['LAA']:.2f}",f"{r['standard_delta_pp']:+.2f}",f"{adj['LAA']:.2f}",f"{r['TLV_change_pct']:+.3f}"])+'</tr>'
    with (folder/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    html="""<!doctype html><html lang="zh"><meta charset="utf-8"><title>JNDX · 计算前质控</title>
    <style>body{background:#101b22;color:#dae8f1;font:15px/1.75 system-ui;max-width:1200px;margin:4% auto;padding:0 22px}h1,h2,a{color:#76dcd7}table{width:100%;border-collapse:collapse}th,td{padding:10px;border-bottom:1px solid #344954;text-align:right;font-variant-numeric:tabular-nums}th{background:#223d49}td:nth-child(7){color:#ffc888}p{max-width:1020px}aside{color:#ffc888}a{margin-right:15px}</style>
    <small>LUNGSTATION　/　JNDX　·　预处理验证</small><h1>重采样会改变肺气肿百分比</h1>
    <p>六例均为 512 × 512 轴位 CT。沿用各自原始网格上的肺掩膜，以最近邻映射到目标网格。下表隔离网格和滤波的影响，未混入重新分割的差异。</p>
    <aside>六例重建核标签均缺失。实验频带结果仅用于观察敏感性，不代表统一到特定厂商核。</aside>
    <table><tr><th>病例</th><th>设备</th><th>原始采样 mm</th><th>层厚 mm</th><th>原始 LAA %</th><th>1 mm LAA %</th><th>变化 pp</th><th>频带后 LAA %</th><th>容积变化 %</th></tr>"""+body+"""</table>
    <h2>如何解读</h2><p>LAA 使用区域内低于 −950 HU 的体素比例。1 mm 列采用抗混叠和三线性插值，矩阵 448 × 448 × 416。变化列为标准减原始，单位为百分点。最后一列为肺容积相对变化。标称层厚保持原值，输出层距固定为 1 mm。</p>
    <p>频带后列对标准网格另做两个频带的衰减。参考值由这六例自身估计，不能用来主张跨设备准确性。多中心验证需在训练数据或体模上固定独立参考，避免测试集参与拟合。</p>
    <p>另以第 6 例从标准网格重新运行全套分割与参数计算。该路径的 LAA 与上表可能不同，因为掩膜来自不同输入。</p>
    <a href="comparison.csv">完整数值表</a><a href="frequency_reference.json">频带参考值</a>"""+''.join('<a href="'+r['case']+'.json">'+r['case']+'</a>' for r in rows)+'</html>'
    (folder/'review.html').write_text(html,encoding='utf8')
    print('Max volume %', max(abs(r['TLV_change_pct']) for r in rows))
if __name__=='__main__':publish()
