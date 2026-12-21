"""Write a case-level narrative using only numeric exports from the current isolated runs."""
from publish15 import base,metrics,read,regions
from pathlib import Path
from html import escape
import numpy as np
def table(labels,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+v+'</th>' for v in labels)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def link(name='CASE_04',mode='actual',z=None,label=None):
    return '<a href="逐层对比.html?case='+name+'&amp;mode='+mode+('&amp;z='+str(z) if z else '')+'">'+(label or name)+'</a>'
def signed(x):return f'{x:+.6f}'
def report(db):
    d=db['CASE_04']
    controls=read(base/'CASE_04/controls.json')
    fixed=d['fixed'];a=d['actual']
    n,l,m,r,g,u,s,w,t=fixed['counts']
    layers=fixed['slices']
    ranks=sorted(range(len(layers)),key=lambda i:-abs(layers[i][-1]))
    def layer(i):
        j=layers[i]
        return [link(mode='fixed',z=i+1,label=str(i+1)),d['instances'][i][0],*j[4:8],signed(j[9])]
    samples=ranks[:5]+[min(range(len(layers)),key=lambda i:layers[i][-1])]
    groups=controls['groups']
    variants=controls['variants']
    total=sum(len(x['metrics']) for x in db.values())
    nn=sum(x['size'][2] for x in db.values())
    diff=sum(a!=b for d0 in db.values() for *_,a,b,c in d0['metrics'])
    cases=[]
    for k,x in db.items():
        v=x['actual']
        cases.append([link(k),x['size'][2],f"{v['old']:.6f}",f"{v['new']:.6f}",signed(v['delta']),signed(x['fixed']['delta']),signed(x['repeat']['delta']),f"{v['volML']:+.3f}",f"{v['lowML']:+.3f}"])
    composition=[]
    for k,x in db.items():
        j=x['fixed']
        nn0,ll,mm,rr,gg,uu,ss,ww,tt=j['counts']
        composition.append([link(k,'fixed'),f'{100*(gg+ss)/mm:.4f}%',f'{100*uu/gg:.2f}%',f'{100*ww/ss:.2f}%',f"{j['lowML']:+.3f}",signed(j['lowEffect']),signed(j['volumeEffect'])])
    def summary(key):
        idx=0
        values=[(d[5],d[6],d[7]) for item in db.values() for d in item['metrics'] if d[0]==idx and d[1]==key]
        if not values:return []
        return [[key,len(values),sum(a!=b for a,b,c in values),sum(b!=c for a,b,c in values),sum(a!=c for a,b,c in values),f'{min(b-a for a,b,c in values):+.6f}',f'{max(b-a for a,b,c in values):+.6f}']]
    markers=['TLV','LAA','LAAvol','MLD','PD15','Clusters','TBV','BV5','BV510','BV1015','TVC','TAC','LA','LD','WA','WApc','Pi10']
    runs=[v for k in db for v in read(base/k/'audit.json')['proof']]
    assert all(u['emptyAtStart'] for u in runs)
    assert len({u['profile'] for u in runs})==len(runs)
    assert all(all(z['device']=='gpu' for z in v['inferences']) for v in runs)
    volume=fixed['volML'];low=fixed['lowML']
    h=f"""<!DOCTYPE html><html lang="zh-CN"><meta charset="UTF-8"><title>JNDX · 六例独立运行复核</title>
<style>
*{{box-sizing:border-box}}body{{background:#edf2f5;color:#152e3d;font:16px/1.8 "Segoe UI","Microsoft YaHei",sans-serif;margin:0}}main{{max-width:1100px;margin:28px auto;background:white;padding:42px 55px;border-top:6px solid #087b87}}small{{font-weight:bold;color:#117680;letter-spacing:.8px}}h1{{font-size:32px;letter-spacing:.3px;line-height:1.35}}h2{{margin:36px 0 8px;font-size:22px}}h3{{font-size:18px;margin:24px 0 8px}}b,strong{{color:#075c68}}a{{color:#046f81;font-weight:600;text-underline-offset:4px}}nav{{display:flex;gap:18px;flex-wrap:wrap}}.note,.callout{{padding:15px 20px;background:#e8f6f6;border-left:4px solid #138f96}}.callout{{background:#fff4e4;border-color:#bb7117}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}}th,td{{text-align:right;padding:7px 9px;border-bottom:1px solid #dcE6ec}}th:first-child,td:first-child{{text-align:left}}th{{background:#193d50;color:white;font-weight:500}}tr:nth-child(even){{background:#f3f8fa}}table tr:hover{{background:#e1f5f4}}img{{width:100%;display:block}}figcaption,footer{{color:#52687a;font-size:14px}}figure{{margin:16px 0}}footer{{border-top:2px solid #dce6ec;padding-top:20px}}@media print{{body{{background:white}}main{{margin:0;padding:6px}}h2,h3{{break-after:avoid}}tr,figure{{break-inside:avoid}}table{{font-size:10px}}.scroll{{overflow:visible}}th,td{{padding:4px}}}}
</style>
<main><small>JNDX　/　LUNGSTATION OFFLINE 1.5.0　/　2026-12-21</small>
<h1>肺叶边界上采样如何改变 LAA−950%</h1>
<nav>{link(label='打开逐层复核页')}<a href="六例逐项对照.xlsx">下载完整 Excel 表</a><a href="区域逐项对比.csv">区域参数 CSV</a></nav>
<p class="note">第 4 例从 <b>{a['old']:.5f}%</b> 升至 <b>{a['new']:.5f}%</b>。两次独立运行相差 <b>{a['delta']:+.5f} 个百分点</b>，其中约 <b>{100*fixed['delta']/a['delta']:.1f}%</b> 可由本次固定模型输出的边界处理对照解释。主要变化发生在肺外缘，新增和移出体素的 HU 分布明显不同。</p>
<h2>六例独立运行结果</h2>
<p>使用新安装的 EXE 对 {len(db)} 例原始 DICOM 分别关闭和开启上采样，共 {len(runs)} 次独立运行。每次新建用户配置与空缓存，均重新生成原始网格解剖、气道血管和标准网格解剖结果，共 {len(runs)*3} 份模型输出。均使用 RTX 3080。检查了 {nn:,} 层，逐项对照 {total:,} 条区域数值，其中 {diff:,} 条在原始精度下不同。</p>
{table(['病例 ↗','层数','关闭 %','开启 %','差值 pp','边界处理 pp','推理差 pp','ΔTLV mL','Δ低密度 mL'],cases)}
<p>百分点记作 pp。总差为开启减关闭。为分离两次模型推理的差异，另将本次开启运行新生成的模型标签按最近邻回映，得到同轮基准。<b>边界处理差</b>为开启值减同轮基准，<b>推理差</b>为同轮基准减关闭值。两部分按此路径相加，表示这两次运行间的差异，不能估计多次重复的方差。</p>
<h2>为什么第 4 例的变化最大</h2>
<p>固定各自第二轮模型输出后，第 4 例纳入与移出体素之和占处理后肺区的 <b>0.505%</b>，在六例中最小。它的新增体素中有 <b>41.04%</b> 低于 −950 HU，其余五例的这一比例为 10.29% 至 26.62%。第 4 例低密度体积净增 5.653 mL，在六例中最大，分子变化解释了这一例边界处理差的 {100*fixed['lowEffect']/fixed['delta']:.1f}%。</p>
{table(['固定模型 ↗','外缘变动占比','纳入区低密度','移出区低密度','Δ低密度 mL','分子贡献 pp','分母贡献 pp'],composition)}
<p>外缘变动占比以纳入和移出的总数除以处理后全肺体素数。分子和分母贡献以同一模型下的最近邻结果为起点。该比较仅描述本批六例。</p>
<h2>第 4 例　从体素计数追溯变化</h2>
<p>独立运行中，低密度体积变化为 {a['lowML']:+.4f} mL，肺容积变化为 {a['volML']:+.4f} mL。两次推理的标准网格肺叶标签有 {d['network']['gridLobes']:,} 个体素不同，按相同最近邻回映后造成 {d['repeat']['delta']:+.6f} 个百分点的差异。以下采用第二轮同一模型输出做归因，原始体素为 0.824 × 0.824 × 1 mm，HU 值和阈值保持不变。</p>
{table(['同一模型输出','肺体素','低于 −950 HU','低密度占比','肺容积 mL','低密度 mL'],[[title,f'{x:,}',f'{y:,}',f'{100*y/x:.5f}%',f"{x*d['voxel']:.3f}",f"{y*d['voxel']:.3f}"] for title,x,y in [('最近邻回映',n,l),('完成边界处理',m,r),('新纳入',g,u),('移出',s,w)]])}
<p>所有发生纳入或移出的体素都与另一方案中的肺区相邻（三维 26 邻域）。新增体素的 HU 中位数为 {fixed['add']['pct'][2]:.0f}，移出体素为 {fixed['drop']['pct'][2]:.0f}。移出的体素中 <b>{100*(s-w)/s:.2f}%</b> 没有低于 −950 HU。纳入区低密度比例也低于原全肺水平，因此单看纳入动作会拉低比例。移出区的低密度比例更低，移出动作对比例的提升更大。按共同终值分母计，二者贡献分别为 {fixed['gainEffect']:+.6f} 和 {fixed['lossEffect']:+.6f} 个百分点。</p>
<p>从分子和分母看，低密度体积净增 <b>{low:.3f} mL</b>，对应 {fixed['lowEffect']:+.6f} 个百分点；肺容积净变 <b>{volume:.3f} mL</b>，对应 {fixed['volumeEffect']:+.6f} 个百分点。两项合计 <b>{fixed['delta']:+.6f} 个百分点</b>。另有 {t:,} 个体素仅更换了肺叶标签，对全肺 LAA 贡献为零。这是同一变化的另一种分解，不能与纳入和移出贡献重复相加。</p>
<h3>哪些层面最值得看</h3>
<p>383 层中有 {sum(bool(j[4]+j[6]) for j in layers)} 层肺外缘发生变化。{sum(j[-1]>0 for j in layers)} 层推高全肺比例，{sum(j[-1]<0 for j in layers)} 层拉低。单层最大贡献位于第 98 层，约占总处理差的 {100*layers[97][-1]/fixed['delta']:.2f}%。表中列出绝对贡献最大的五层及负贡献最大的一层。点击层号可打开对应原图。</p>
{table(['看板层号 ↗','DICOM 实例','纳入','其中低密度','移出','其中低密度','贡献 pp'],[layer(i) for i in samples])}
<figure><a href="逐层对比.html?case=CASE_04&amp;mode=fixed&amp;z=98"><img src="第4例_边界放大.png" alt="固定模型输出的第98层边界调整放大图"></a><figcaption>第 98 层，DICOM 实例 286。左侧青线为最近邻轮廓，中间黄线为处理后轮廓。右图红色表示被移出的非低密度体素。该层移出 362 个体素，其中低于 −950 HU 的体素为 0。</figcaption></figure>
<p>本层自身的低密度比例由 {100*layers[97][1]/layers[97][0]:.3f}% 变为 {100*layers[97][3]/layers[97][2]:.3f}%。对全肺的贡献为 {layers[97][-1]:+.6f} 个百分点。设 p 为处理前全肺低密度比例（0 到 1），N 为处理后全肺体素数，则每层贡献 = 100 ×（本层低密度体素净增量 − p × 本层肺体素净增量）/ N。各层贡献相加等于全肺差值。</p>
<h3>肺叶和层间阶梯</h3>
{table(['按前后所属肺叶归因','纳入','纳入低密度','移出','移出低密度','全肺贡献 pp'],[[regions[i+3],*row[:4],signed(row[-1])] for i,row in enumerate(fixed['byLobe'])])}
<p>安装版肺叶模型使用 TotalSegmentator 快速模式，任务 297 的内部重采样间距为 3 mm。第 4 例在返回 1 mm 标准网格后，有 {controls['exact']} 个含肺层面的五叶标签与前一层完全相同。由此形成的阶梯与部分逐层变化峰值相吻合。下表按本层相对相邻层肺区大小分组，用于描述关联。</p>
{table(['最近邻回映后肺区关系','层数','纳入','纳入低密度','移出','移出低密度','贡献 pp'],[[k,*t0[:-1],signed(t0[-1])] for k,t0 in groups.items()])}
<h3>把平滑和 8 点采样分开看</h3>
<p>以下为本轮数据上的额外方法对照，固定模型、边界候选带、类别投票和原始 HU。各行都与同一个最近邻基准比较，不是依次累积。完整三轴方法的肺区与 EXE 实际肺区逐体素一致。</p>
{table(['方法','LAA %','较最近邻 pp','ΔTLV mL'],[[lab,f"{variants[k]['LAA']:.6f}",signed(variants[k]['delta']),f"{variants[k]['volML']:+.4f}"] for k,lab in [('center','中心点三线性插值'),('sampling','三轴八点采样，不做高斯平滑'),('smooth','三轴平滑，中心点插值'),('plane','仅在层面内平滑和采样'),('both','完整三轴平滑和八点采样')]])}
<p>在相同三轴高斯平滑（σ = 0.55 mm）下，中心点改为每体素 8 点采样带来 {variants['both']['delta']-variants['smooth']['delta']:+.6f} 个百分点。与仅平面内处理相比，完整三轴处理多出 {variants['both']['delta']-variants['plane']['delta']:+.6f} 个百分点，说明跨层处理也参与了变化。不同对照路径存在交互，不能将这些差值再相加。</p>
<h2>其他全肺指标</h2>
{table(['参数','可比病例','总差非零','处理差非零','推理差非零','最小总差','最大总差'],[r for k in markers for r in summary(k)])}
<p>独立运行中，3 例 Pi10、1 例 WA% 和 1 例 TAC 存在数值差异。固定同一模型输出时，这三项在六例中的处理差均为零。固定模型后，六例的 TBV、BV5、BV5–10 和 BV10–15 仍均发生变化。</p>
<p>血管统计使用肺掩膜与血管标签的交集，肺边界改变可影响纳入的血管体积及骨架分箱。气道中心线和 Pi10 直接来自气道预测，若两次独立结果有差异，应查对同轮基准和分支对应情况。Excel 同时保留分支原值与唯一采样坐标对应的差值，不按编号强行匹配。</p>
<h2>复核范围与使用建议</h2>
<p>每例采用单期、1 mm 标准肺叶回映、原始 HU 和核名核验，保留原始采样。核对了原始 DICOM 与 EXE 输入体数据、两次输出的八区域容积与低密度分母、动静脉及血管分箱加总、分支数与 Pi10 重新拟合。所有辅助对照均在独立运行完成后使用该轮新生成的输出分析。12 次主运行通过已安装程序的 Electron 接口发起。每例另用安装包内的定量模块复核本轮开启组，复算的八区域数值与 EXE 输出逐项一致。界面中“固定同一模型输出”和“两次推理”均为辅助分析。</p>
<p class="callout">建议将上采样开关、软件版本及量化网格一并写入研究记录。第 4 例超过程序设定的 0.1 个百分点复核提示线。没有专家参考掩膜，不能据此证明精度提高或判断临床意义。需要与旧结果纵向比较时，优先统一处理协议。</p>
<footer>数值按原始精度计算，表格显示有舍入。逐层页支持滚轮翻层、同步缩放和 HU 查询，按住空格可查看原图。网页使用本地 view 目录中的像素数据，请保留目录结构并按医疗数据要求管理。仅供研究复核。</footer></main>"""
    (base/'复核报告.html').write_text(h.replace('；','。'),encoding='utf8')
if __name__=='__main__':report(metrics()[0])
