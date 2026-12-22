import {fields,derive} from './metrics.js'
export function initBoundary(dialog,areas,csv,edit){
 const root=dialog.querySelector('div').attachShadow({mode:'open'})
 root.innerHTML=`<style>
*{box-sizing:border-box}:host{display:block;margin:0;background:#081118;color:#e6f0f6;font:14px "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;min-width:940px}
main{max-width:2100px;margin:auto;padding:12px 20px}header,.row,nav,.tools{display:flex;align-items:center;gap:9px;flex-wrap:wrap}header{padding:8px 0 14px}h1{font-size:18px;letter-spacing:1px;margin:0 16px 0 0}h1 span,.a{color:#61e5ee}strong{font-size:16px}button,select,input{font:inherit;accent-color:#44bccc;color:#d5e5ec}button,select,input[type=number],input[type=search]{padding:6px 10px;border:1px solid #345164;background:#152935;border-radius:4px}button{cursor:pointer}button.on,button:hover{background:#184b5c;border-color:#55cddc;color:white}
.dim,small,footer{color:#95afbf}small{font-size:12px}.stretch{flex:1}.stats{display:grid;grid-template-columns:1.35fr 1fr 1fr 1fr 1.4fr;background:#122431;gap:1px;margin-bottom:10px;border:1px solid #1f3947}.stats>div{padding:9px 15px;border-left:1px solid #254454}.stats b{display:block;font-size:18px;margin-top:4px;font-weight:600}
.tools{margin-bottom:9px;font-size:13px}.stage{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}figure{margin:0;min-width:0;background:black;position:relative}figcaption{background:#192f3c;display:flex;justify-content:space-between;padding:8px 10px;align-items:center}
figure canvas{display:block;width:100%;height:auto;max-height:49vh;object-fit:contain;cursor:crosshair;touch-action:none}figure canvas:active{cursor:grabbing}
.g{color:#36e5ae}.r{color:#ff766b}.y{color:#ffe052}.p{color:#eb88ff}.b{color:#90adff}.legend{padding:9px 0;font-size:13px;gap:14px}
#graph{display:block;height:48px;width:100%;cursor:pointer;background:#101e28}#slider{width:100%;margin:0;height:18px;cursor:pointer}
#z{width:73px}#hu{font:14px Consolas,monospace}.tip{margin:9px 0;line-height:1.7;color:#99b3c1}
#details{display:grid;grid-template-columns:1.2fr 1fr;gap:18px;padding:16px 0}h2{font-size:15px;margin:6px 0 12px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:8px;text-align:right;border-bottom:1px solid #233743}th:first-child,td:first-child{text-align:left}th{background:#192e3b;color:#b3cad7}tr:hover{background:#132e3e}td button{padding:2px 9px}#metrics{max-height:72vh;overflow:auto;margin:12px 0}#metrics thead{position:sticky;top:0}#metrics td:nth-child(-n+3),#metrics th:nth-child(-n+3){text-align:left}
#msg{color:#ffca73}footer{border-top:1px solid #29404d;padding:13px 0;font-size:12px}#switch{display:flex;gap:5px}#unit{width:4em}label{white-space:nowrap}

[hidden]{display:none!important}main{padding:8px 16px}header{padding:9px 0;position:sticky;top:0;background:#081118;z-index:4}
table td:nth-child(2){text-align:left}#stats>div{padding:7px 10px}#stats b{font-size:16px}
#disclaimer{font-size:12px;line-height:1.5;color:#99b9c8}
#hu{font-size:13px}#metrics tbody{user-select:text}#msg:empty{display:none}
#exportRows,#exportSlices{background:#11546a}
#viewHead{font-size:14px;color:#a8bbc9}#effects{line-height:1.6;margin:10px 0;color:#add4da}
</style><main><header><h1>肺叶边界复核</h1><div id="switch"><button id="layers" class="on">逐层边界</button><button id="numbers">参数差异</button></div>
<span id="viewHead"></span><span class="stretch"></span><button id="toEditor">编辑轮廓</button><button id="exportSlices">逐层 CSV</button><button id="exportRows">差异 CSV</button><button id="done">关闭</button></header>
<div id="stats" class="stats"></div><section id="images"><div class="tools"><select id="contour"><option value="all">肺外缘及叶间界</option><option value="outer">仅肺外缘</option><option value="off">原始 CT</option></select>
<select id="third"><option value="diff">体素变化</option><option value="low">仅低于 −950 HU 的变化</option><option value="both">双轮廓叠加</option><option value="plain">原始 CT</option></select>
<select id="win"><option value="-600,1500">肺窗　W1500 / L−600</option><option value="-950,300">低密度　W300 / L−950</option><option value="40,400">纵隔窗　W400 / L40</option></select>
<span class="stretch"></span><button id="out">−</button><button id="home">1×</button><button id="plus">＋</button><button id="focus">放大变化区</button></div>
<div class="stage">
<figure><figcaption><b class="a" id="ta">关闭上采样</b><small id="ca"></small></figcaption><canvas id="left"></canvas></figure>
<figure><figcaption><b class="y" id="tb">开启上采样</b><small id="cb"></small></figcaption><canvas id="right"></canvas></figure>
<figure><figcaption><b id="tc">体素变化</b><small id="cc"></small></figcaption><canvas id="diff"></canvas></figure>
</div>
<div class="row legend"><span id="leg"></span><span class="stretch"></span><span id="hu" class="dim">悬停读取 HU 与叶别</span></div>
<div class="row"><button id="prev">‹</button><input id="z" type="number" min="1" aria-label="层号"><strong id="total"></strong><button id="next">›</button><span id="instance" class="dim"></span><span class="stretch"></span><span id="change"></span><button id="peak">最大绝对贡献</button><button id="step">下一变化层</button></div>
<p class="tip" id="msg"></p><canvas id="graph"></canvas><input type="range" id="slider" min="1" aria-label="浏览层面">
<div class="row"><small>足侧　→　头侧　·　柱高表示各层对分析范围 LAA−950% 的贡献，青色增加，红色减少</small><span class="stretch"></span><small>滚轮或 ← → 翻层　·　拖动平移　·　双击放大　·　空格切换原图</small></div>

<div id="effects"></div></section>
<section id="params" hidden>
<div class="row"><select id="series"><option value="main">主序列</option><option value="other">对照序列</option></select>
<select id="region"></select><input id="filter" type="search" placeholder="名称 / 单位 / 参数组"><label><input type="checkbox" id="changed"> 仅显示变化</label><span id="howmany"></span></div>
<div id="metrics"></div></section>
<footer id="disclaimer">主结果和常规导出使用当前定量分割。平滑值仅供敏感性分析，取同一轮模型输出与同一 CT 网格。差值为平滑减定量，百分数差为百分点。相对变化以定量值为分母，分母为零时留空。逐层图仅显示主序列选中层段。</footer></main>`
const $=id=>root.getElementById(id), txt=(id,t)=>$(id).textContent=t
const fmt=(x,d=4)=>x==null?'—':x.toFixed(d),sg=(x,d=4)=>(x>0?'+':'')+fmt(x,d)
const regions=['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']
const leaf=['肺外',...regions.slice(3)]
const panels=['left','right','diff'].map($)
const rgba=(r,g,b)=>(0xff000000|(b<<16)|(g<<8)|r)>>>0
const cyan=rgba(76,238,255),gold=rgba(255,224,69),white=rgba(255,255,255),green=rgba(38,240,175),red=rgba(255,94,82),purple=rgba(239,110,255),blue=rgba(130,160,255)
let item,idx,w,h,lastToken=0,ct,A,B,zoom=1,cx,cy,cursor=null,drag=null,plain=false

let result,low,high,rows,timer
const rank=()=>item.slices.map((row,i)=>i).sort((a,b)=>Math.abs(item.slices[b].pp)-Math.abs(item.slices[a].pp))
function updateStats(){
 const c=item.counts
 $('stats').innerHTML=[
  [titles[6]+' → '+(item.model?titles[7]:'平滑')+' · LAA−950%',fmt(100*c[1]/c[0])+' → '+fmt(100*c[3]/c[2])],
  ['差值 / 百分点',sg(item.deltaPP,5)],['低密度体积变化',sg(item.deltaLowML,3)+' mL'],
  ['肺容积变化',sg(item.deltaML,3)+' mL'],['纳入 / 移出 / 叶间改判（体素）',[c[4],c[6],c[8]].join(' / ')]
 ].map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')
 const normalized=result.qc.insp.mode==='normalized'
 txt('viewHead',(normalized?'标准网格':'原始 HU')+' · 第 '+low+'–'+high+' 层')
 txt('ta',item.model?titles[6]:titles[6]+' · 定量');txt('tb',item.model?titles[7]+' · 参照':'平滑分割 · 显示')
 txt('effects','分析范围内，新增低密度 '+c[5]+' 个体素，移出低密度 '+c[7]+' 个体素。分子贡献 '+sg(item.lowPP,6)+' 个百分点，分母贡献 '+sg(item.volumePP,6)+' 个百分点。叶间改判不改变全肺体素数。')
}
function chart(){
 const graph=$('graph'),d=item.slices,ctx=graph.getContext('2d')
 graph.width=Math.max(graph.clientWidth*2,d.length*2);graph.height=118
 const scale=graph.width/d.length,max=Math.max(...d.map(t=>Math.abs(t.pp)),1e-12)
 ctx.fillStyle='#44525b';ctx.fillRect(0,59,graph.width,1)
 d.forEach((row,i)=>{
  const y=row.pp/max*53
  ctx.fillStyle=y>0?'#59cfcd':'#fa857c';ctx.fillRect(i*scale,59,Math.max(1,scale-1),-y)
 })
 ctx.fillStyle='#ffdd72';ctx.fillRect((idx+.5)*scale-1,0,3,118)
}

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
   const raw=await window.lung.slice([item.model?'ModelBoundary':'Boundary',0,row.index-1,''])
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
const originals=panels.map(()=>document.createElement('canvas'))
function paint(){
 if(!ct)return
 const [level,width]=$('win').value.split(',').map(Number)
 const outer=$('contour').value==='outer', skip=plain||$('contour').value==='off'
 const kind=plain?'plain':$('third').value
 txt('tc',plain?'原始 CT':$('third').selectedOptions[0].text)
 $('leg').innerHTML=kind==='both'?'<span class="a">■ 左轮廓</span>　<span class="y">■ 右轮廓</span>　□ 重合':kind==='plain'?'原始 CT · 无叠加':'<span class="y">■ 纳入低密度</span>　<span class="p">■ 移出低密度</span>'+(kind==='low'?'':'　<span class="g">■ 纳入其他</span>　<span class="r">■ 移出其他</span>　<span class="b">■ 叶间改判</span>')
 const layers=originals.map(o=>{o.width=w;o.height=h;return new ImageData(w,h)})
 const [x,y,z]=layers.map(l=>new Uint32Array(l.data.buffer))
 function edge(m,i){
  const k=m[i];if(!k)return false
  if(i<w||i>=w*(h-1)||i%w===0||i%w===w-1)return true
  return outer?!m[i-1]||!m[i+1]||!m[i+w]||!m[i-w]:m[i-1]!==k||m[i+1]!==k||m[i+w]!==k||m[i-w]!==k
 }
 for(let i=0;i<ct.length;i++){
  const g=Math.max(0,Math.min(255,Math.round((ct[i]-level+width/2)*255/width))),base=rgba(g,g,g)
  const a=edge(A,i),b=edge(B,i),low=ct[i]<-950
  x[i]=!skip&&a?cyan:base;y[i]=!skip&&b?gold:base;z[i]=base
  if(kind==='both'){z[i]=a&&b?white:a?cyan:b?gold:base;continue}
  if(kind==='plain'||A[i]===B[i])continue
  if(!A[i])z[i]=low?gold:kind==='diff'?green:base
  else if(!B[i])z[i]=low?purple:kind==='diff'?red:base
  else if(!outer&&kind==='diff')z[i]=blue
 }
 originals.forEach((o,i)=>o.getContext('2d').putImageData(layers[i],0,0))
 draw()
}
function draw(){
 if(!ct)return
 const dw=w/zoom,dh=h/zoom
 cx=Math.max(dw/2,Math.min(w-dw/2,cx));cy=Math.max(dh/2,Math.min(h-dh/2,cy))
 txt('home',zoom+'×')
 for(const [i,el] of panels.entries()){
  const ctx=el.getContext('2d')
  ctx.imageSmoothingEnabled=false
  ctx.drawImage(originals[i],cx-dw/2,cy-dh/2,dw,dh,0,0,w,h)
  if(cursor){
   const [u,v]=cursor
   ctx.strokeStyle='#fff9';ctx.beginPath();ctx.moveTo(u-13,v);ctx.lineTo(u-3,v);ctx.moveTo(u+3,v);ctx.lineTo(u+13,v)
   ctx.moveTo(u,v-13);ctx.lineTo(u,v-3);ctx.moveTo(u,v+3);ctx.lineTo(u,v+13);ctx.stroke()
  }
 }
 if(cursor){
  const x=Math.floor(cx+(cursor[0]-w/2)/zoom),y=Math.floor(cy+(cursor[1]-h/2)/zoom),p=y*w+x
  txt('hu','X '+x+'　Y '+y+'　'+ct[p]+' HU　'+leaf[A[p]]+' → '+leaf[B[p]])
 }else txt('hu','悬停读取 HU 与叶别')
}
function magnify(scale){zoom=Math.max(1,Math.min(12,scale));draw()}
function focus(){
 if(!ct)return
 let best=-1
 for(let y=0;y<h;y+=32)for(let x=0;x<w;x+=32){
  let score=0
  for(let r=y;r<Math.min(y+32,h);r++)for(let c=x;c<Math.min(x+32,w);c++){
   const i=r*w+c
   if((A[i]===0)!==(B[i]===0))score+=ct[i]<-950?3:1
  }
  if(score>best){best=score;cx=x+16;cy=y+16}
 }
 if(best>0)magnify(5);else magnify(1)
}
function pos(e){
 const r=e.currentTarget.getBoundingClientRect(),scale=Math.min(r.width/w,r.height/h)
 return [(e.clientX-r.left-r.width/2)/scale+w/2,(e.clientY-r.top-r.height/2)/scale+h/2]
}
for(const el of panels){
 el.onpointerdown=e=>{el.setPointerCapture(e.pointerId);drag=pos(e)}
 el.onpointermove=e=>{
  const p=pos(e)
  if(drag){cx-=(p[0]-drag[0])/zoom;cy-=(p[1]-drag[1])/zoom;drag=p}
  cursor=p[0]>=0&&p[0]<w&&p[1]>=0&&p[1]<h?p:null;draw()
 }
 el.onpointerleave=()=>{cursor=null;draw()}
 el.onpointerup=el.onpointercancel=()=>{drag=null}
 el.ondblclick=e=>{const [u,v]=pos(e);cx+=(u-w/2)/zoom;cy+=(v-h/2)/zoom;magnify(zoom===1?4:1)}
 el.onwheel=e=>{e.preventDefault();load(idx+Math.sign(e.deltaY))}
}
$('peak').onclick=()=>load(rank()[0]);$('focus').onclick=focus

$('step').onclick=()=>{
 for(let j=1;j<=item.slices.length;j++){
  const k=(idx+j)%item.slices.length,c=item.slices[k].counts
  if(c[4]+c[6]+c[8])return load(k)
 }
}
$('next').onclick=()=>load(idx+1);$('prev').onclick=()=>load(idx-1)
$('home').onclick=()=>magnify(1);$('plus').onclick=()=>magnify(zoom+1);$('out').onclick=()=>magnify(zoom-1)
$('slider').oninput=$('z').onchange=e=>load(Number(e.target.value)-low)
$('win').onchange=$('contour').onchange=$('third').onchange=paint
$('graph').onclick=e=>load(Math.floor(e.offsetX/e.target.clientWidth*item.slices.length))
root.addEventListener('keydown',e=>{
 if($('images').hidden||['INPUT','SELECT'].includes(e.target.tagName))return
 if(['ArrowLeft','ArrowRight',' '].includes(e.key))e.preventDefault()
 if(e.key==='ArrowRight')load(idx+1);if(e.key==='ArrowLeft')load(idx-1)
 if(e.key===' '&&!plain){plain=true;paint()}
})
root.addEventListener('keyup',()=>{if(plain){plain=false;paint()}})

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
const smoothDisclaimer=$('disclaimer').textContent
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
let closing
function dismiss(){
 // Xel resolves close() after the exit animation. Native dialogs return void.
 if(!closing)closing=Promise.resolve(dialog.close()).finally(()=>{closing=null})
 return closing
}
$('done').onclick=dismiss
dialog.addEventListener('cancel',event=>{event.preventDefault();dismiss()})
$('exportRows').onclick=()=>csv([titles,...rows])
$('exportSlices').onclick=()=>csv([['层号','DICOM 实例','Z mm',titles[6]+'体素',titles[6]+'低密度',titles[7]+'体素',titles[7]+'低密度','纳入','纳入低密度','移出','移出低密度','叶间改判','贡献 / 百分点'],...item.slices.map(r=>[r.index,r.instance,r.z,...r.counts,r.pp])])
function releaseReview(){
 clearTimeout(timer);lastToken++;ct=A=B=result=rows=item=null;cursor=drag=null;plain=false
 for(const c of [...panels,...originals])c.width=1
 $('metrics').replaceChildren()
}
// Native dialog close events can arrive after the next review has opened.
dialog.addEventListener('close',()=>{if(!dialog.open)releaseReview()})
return async (res,images,position,models=false)=>{
 if(closing)await closing
 if(dialog.open)return
 releaseReview()
 result=res;item=models?res.modelBoundary:res.boundary
 titles[6]=res.qc?.insp?.manualContour?'修订分割':'原始分割'
 titles[7]='平滑分割'
 if(models){
  titles[6]=item.model.label+(res.qc.insp.manualContour?' 修订':' 主定量')
  titles[7]=item.model.referenceLabel
 }
 root.querySelector('h1').textContent=models?'双模型对照':'肺叶边界复核'
 txt('toEditor',models?'修订 '+item.model.label:'编辑轮廓')
 txt('disclaimer',models?'差值为参照减主定量，百分数差为百分点。全肺 Dice '+item.dice.toFixed(4)+'。仅主定量可修订。两套分割共享 CT 和气道血管结果。'+(res.workflow==='respiratory'?'配准及呼气掩膜固定，比较吸气肺区变化。':'')+'图像显示主序列选定层段。':smoothDisclaimer)
 $('toEditor').hidden=!(res.editor&&edit)
 $('toEditor').onclick=async()=>{const z=item.slices[idx].index-1;await dismiss();edit(z)}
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
