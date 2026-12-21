from pathlib import Path
def src(f):return Path(f).read_text(encoding='utf-8-sig')
s=src('cold_view.js')
t=src('cold_view.html')
css=t.split('<style>')[1].split('</style>')[0].replace('body{',':host{display:block;').replace('max-height:57vh','max-height:49vh').replace('height:61px','height:48px')
css+="""
[hidden]{display:none!important}main{padding:8px 16px}header{padding:9px 0;position:sticky;top:0;background:#081118;z-index:4}
table td:nth-child(2){text-align:left}#stats>div{padding:7px 10px}#stats b{font-size:16px}
#disclaimer{font-size:12px;line-height:1.5;color:#99b9c8}
#hu{font-size:13px}#metrics tbody{user-select:text}#msg:empty{display:none}
#exportRows,#exportSlices{background:#11546a}
#viewHead{font-size:14px;color:#a8bbc9}#effects{line-height:1.6;margin:10px 0;color:#add4da}
"""
html="""<main><header><h1>肺叶边界复核</h1><div id="switch"><button id="layers" class="on">逐层边界</button><button id="numbers">参数差异</button></div>
<span id="viewHead"></span><span class="stretch"></span><button id="exportSlices">逐层 CSV</button><button id="exportRows">差异 CSV</button><button id="done">关闭</button></header>
<div id="stats" class="stats"></div><section id="images"><div class="tools"><select id="contour">"""+t.split('<select id="contour">')[1].split('<div id="details">')[0]+"""
<div id="effects"></div></section>
<section id="params" hidden>
<div class="row"><select id="series"><option value="main">主序列</option><option value="other">对照序列</option></select>
<select id="region"></select><input id="filter" type="search" placeholder="名称 / 单位 / 参数组"><label><input type="checkbox" id="changed"> 仅显示变化</label><span id="howmany"></span></div>
<div id="metrics"></div></section>
<footer id="disclaimer">主结果和常规导出始终使用原始分割。平滑值仅供敏感性分析，取同一轮模型输出与同一 CT 网格。差值为平滑减原始，百分数差为百分点。相对变化以原始值为分母，分母为零时留空。逐层图仅显示主序列选中层段。</footer></main>"""
html=html.replace('足侧　→　头侧　·　柱高表示各层对全肺 LAA−950% 的贡献','足侧　→　头侧　·　柱高表示各层对分析范围 LAA−950% 的贡献')
out="""import {fields,derive} from './metrics.js'
export function initBoundary(dialog,areas,csv){
 const root=dialog.querySelector('div').attachShadow({mode:'open'})
 root.innerHTML=`<style>"""+css+"</style>"+html+"""`
"""+s[s.index('const $='):s.index('const cache=')].replace('document.getElementById','root.getElementById').replace('let item,mode,','let item,').replace(',ct,pack,',',ct,')
out+="""
let result,low,high,rows,timer
const rank=()=>item.slices.map((row,i)=>i).sort((a,b)=>Math.abs(item.slices[b].pp)-Math.abs(item.slices[a].pp))
function updateStats(){
 const c=item.counts
 $('stats').innerHTML=[
  ['原始 → 平滑 · LAA−950%',fmt(100*c[1]/c[0])+' → '+fmt(100*c[3]/c[2])],
  ['差值 / 百分点',sg(item.deltaPP,5)],['低密度体积变化',sg(item.deltaLowML,3)+' mL'],
  ['肺容积变化',sg(item.deltaML,3)+' mL'],['纳入 / 移出 / 叶间改判（体素）',[c[4],c[6],c[8]].join(' / ')]
 ].map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')
 const normalized=result.qc.insp.mode==='normalized'
 txt('viewHead',(normalized?'标准网格':'原始 HU')+' · 第 '+low+'–'+high+' 层')
 txt('ta','原始分割 · 定量');txt('tb','平滑分割 · 显示')
 txt('effects','分析范围内，新增低密度 '+c[5]+' 个体素，移出低密度 '+c[7]+' 个体素。分子贡献 '+sg(item.lowPP,6)+' 个百分点，分母贡献 '+sg(item.volumePP,6)+' 个百分点。叶间改判不改变全肺体素数。')
}
"""
out+=s[s.index('function chart()'):s.index('async function load')].replace('item[mode].slices','item.slices').replace('t[9]','t.pp').replace('row[9]','row.pp')
out+="""
function load(i){
 idx=Math.max(0,Math.min(item.slices.length-1,Math.round(i)))
 const token=++lastToken
 clearTimeout(timer)
 const row=item.slices[idx],d=row.counts
 $('slider').value=$('z').value=row.index
 txt('instance',(row.instance?'DICOM 实例 '+row.instance+'　':'')+'Z '+fmt(row.z,2)+' mm')
 txt('change','本层贡献 '+sg(row.pp,6)+' 个百分点')
 txt('cc','纳入 '+d[4]+' · 移出 '+d[6]+' · 叶间 '+d[8])
 const pct=(n,k)=>n?fmt(100*k/n,3)+'%':'无肺区'
 txt('ca','本层 LAA '+pct(d[0],d[1]));txt('cb','本层 LAA '+pct(d[2],d[3]))
 chart();txt('msg','读取第 '+row.index+' 层…')
 ct=undefined
 for(const el of panels)el.getContext('2d').clearRect(0,0,w,h)
 timer=setTimeout(async()=>{
  try{
   const raw=await window.lung.slice(['Boundary',0,row.index-1,''])
   if(token!==lastToken)return
   if(!raw)throw Error('本层影像不可用，请重新计算')
   const bytes=Uint8Array.from(atob(raw),c=>c.charCodeAt(0))
   if(bytes.length!==5*w*h)throw Error('影像层长度异常')
   ct=new Float32Array(bytes.buffer,0,w*h)
   const packed=bytes.subarray(4*w*h)
   A=new Uint8Array(w*h);B=new Uint8Array(w*h)
   for(let j=0;j<A.length;j++){A[j]=packed[j]%6;B[j]=Math.floor(packed[j]/6)}
   txt('msg','');paint()
  }catch(e){if(token===lastToken)txt('msg',e.message)}
 },30)
}
"""
out+=s[s.index('const originals='):s.index("$('step').onclick")]
out+="""
$('step').onclick=()=>{
 for(let j=1;j<=item.slices.length;j++){
  const k=(idx+j)%item.slices.length,c=item.slices[k].counts
  if(c[4]+c[6]+c[8])return load(k)
 }
}
"""
out+=s[s.index("$('next').onclick"):s.index("$('scope').onchange")].replace('Number(e.target.value)-1','Number(e.target.value)-low')
out+=s[s.index("$('win').onchange"):s.index('function metrics()')].replace('item.size[2]','item.slices.length').replace('document.onkeydown=','root.onkeydown=').replace("root.onkeydown=e=>{","root.addEventListener('keydown',e=>{").replace("}\ndocument.onkeyup=window.onblur=()=>{if(plain){plain=false;paint()}}","})\nroot.addEventListener('keyup',()=>{if(plain){plain=false;paint()}})")
out+="""
function getRows(data,comparison,series){
 const all=[]
 for(const [r,label] of Object.entries(areas)){
  const a={...data?.[r]},b={...comparison?.[r]};derive(a);derive(b)
  for(const [key,title,unit,group] of fields){
   const x=a[key],y=b[key]
   if(x==null&&y==null)continue
   const diff=x==null||y==null?null:y-x
   all.push([series,label,key,title,unit,group,x,y,diff,x&&diff!=null?100*diff/x:null])
  }
 }
 return all
}
const titles=['序列','区域','参数','名称','单位','参数组','原始分割','平滑分割','差值','相对变化 %']
function metrics(){
 const r=$('region').value,s=$('filter').value.toLowerCase()
 const items=rows.filter(m=>m[0]===$('series').selectedOptions[0].text&&(!r||m[1]===r)&&m.slice(2,6).join(' ').toLowerCase().includes(s)&&(!$('changed').checked||m[6]!==m[7]))
 txt('howmany',items.length+' 项 · 导出全部 '+rows.length+' 项')
 const f=x=>x==null?'—':typeof x==='number'?Number(x.toPrecision(9)):x
 $('metrics').innerHTML='<table><thead><tr>'+titles.slice(1).map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+items.map(row=>'<tr>'+row.slice(1).map(t=>'<td>'+f(t)+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
}
$('region').add(new Option('所有区域',''));for(const r of regions)$('region').add(new Option(r,r))
$('series').onchange=$('region').onchange=$('filter').oninput=$('changed').onchange=metrics
function tab(show){
 $('images').hidden=!show;$('params').hidden=show
 $('layers').classList.toggle('on',show);$('numbers').classList.toggle('on',!show)
 $('stats').hidden=!show&&!!item.otherData
 if(show)load(idx);else metrics()
}
$('layers').onclick=()=>tab(true);$('numbers').onclick=()=>tab(false)
$('done').onclick=()=>dialog.close()
$('exportRows').onclick=()=>csv([titles,...rows])
$('exportSlices').onclick=()=>csv([['层号','DICOM 实例','Z mm','原始体素','原始低密度','平滑体素','平滑低密度','纳入','纳入低密度','移出','移出低密度','叶间改判','贡献 / 百分点'],...item.slices.map(r=>[r.index,r.instance,r.z,...r.counts,r.pp])])
dialog.addEventListener('close',()=>{
 clearTimeout(timer);lastToken++;ct=A=B=result=rows=item=null;cursor=drag=null;plain=false
 for(const c of [...panels,...originals])c.width=1
 $('metrics').replaceChildren()
})
return (res,images,position)=>{
 result=res;item=res.boundary
 low=item.slices[0].index;high=item.slices.at(-1).index
 $('slider').min=$('z').min=low;$('slider').max=$('z').max=high;txt('total','/ '+high)
 $('series').hidden=!item.otherData;$('series').value='main'
 $('region').value=$('filter').value='';$('changed').checked=false
 $('third').value='diff';$('contour').value='all'
 rows=getRows(res.data,item.data,'主序列')
 if(item.otherData)rows.push(...getRows(res.comparisonData,item.otherData,'对照序列'))
 ;[,h,w]=res.stack.shape
 for(const el of panels){el.width=w;el.height=h}
 cx=w/2;cy=h/2;zoom=1;txt('home','1×')
 idx=position>=low&&position<=high?position-low:rank()[0]
 updateStats();dialog.showModal();dialog.scrollTop=0;tab(images)
}
}
"""
Path('renderer/js/boundary.js').write_text(out,encoding='utf8')
