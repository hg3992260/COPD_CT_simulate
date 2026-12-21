'use strict'
const $=id=>document.getElementById(id), txt=(id,t)=>$(id).textContent=t
const fmt=(x,d=4)=>x==null?'—':x.toFixed(d),sg=(x,d=4)=>(x>0?'+':'')+fmt(x,d)
const regions=['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']
const leaf=['肺外',...regions.slice(3)]
const panels=['left','right','diff'].map($)
const rgba=(r,g,b)=>(0xff000000|(b<<16)|(g<<8)|r)>>>0
const cyan=rgba(76,238,255),gold=rgba(255,224,69),white=rgba(255,255,255),green=rgba(38,240,175),red=rgba(255,94,82),purple=rgba(239,110,255),blue=rgba(130,160,255)
let item,mode,idx,w,h,lastToken=0,ct,pack,A,B,zoom=1,cx,cy,cursor=null,drag=null,plain=false
const cache=new Map(),requests=new Map()
function receive(id,n,frames){
 const key=id+'/'+n
 cache.set(key,frames)
 if(cache.size>8)cache.delete(cache.keys().next().value)
}
function getBlock(id,n){
 const key=id+'/'+n
 if(cache.has(key))return Promise.resolve(cache.get(key))
 if(requests.has(key))return requests.get(key)
 const task=new Promise((resolve,reject)=>{
  const script=document.createElement('script')
  script.src='view/'+key+'.js'
  script.onload=()=>{script.remove();resolve(cache.get(key))}
  script.onerror=()=>{script.remove();reject(Error('未找到 '+key+'.js，请将网页与 view 文件夹放在一起'))}
  document.head.append(script)
 }).finally(()=>requests.delete(key))
 requests.set(key,task)
 return task
}
function updateStats(){
 const d=item[mode],c=d.counts
 $('stats').innerHTML=[
  ['全肺 LAA−950%',fmt(d.old)+' → '+fmt(d.new)+' %'],
  ['全肺差值 / 百分点',sg(d.delta,5)],['低密度体积变化',sg(d.lowML,3)+' mL'],
  ['肺容积变化',sg(d.volML,3)+' mL'],['纳入 / 移出 / 叶间改判（体素）',[c[4],c[6],c[8]].join(' / ')]
 ].map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')
 const head=(a)=>'<table><thead><tr>'+a.map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'
 const row=(a)=>'<tr>'+a.map(t=>'<td>'+t+'</td>').join('')+'</tr>'
 $('lobe').innerHTML=head(['肺叶','纳入','其中低密度','移出','其中低密度','贡献 / 百分点'])+d.byLobe.map((t,i)=>row([leaf[i+1],...t.slice(0,4),sg(t[4],6)])).join('')+'</tbody></table>'
 $('hot').innerHTML=head(['层号','原始实例号','净低密度体素','贡献 / 百分点'])+rank().slice(0,5).map(i=>{
 const r=d.slices[i];return row(['<button data-at="'+i+'">'+(i+1)+'</button>',Number(item.instances[i][0])||'—',r[5]-r[7],sg(r[9],6)])
 }).join('')+'</tbody></table>'
 for(const b of $('hot').querySelectorAll('button'))b.onclick=()=>load(+b.dataset.at)
 txt('ta',mode==='fixed'?'第二次 · 最近邻回映':'第一次 · 关闭上采样')
 txt('tb',mode==='repeat'?'第二次 · 最近邻回映':'第二次 · 开启上采样')
}
const rank=()=>item[mode].slices.map((_,i)=>i).sort((a,b)=>Math.abs(item[mode].slices[b][9])-Math.abs(item[mode].slices[a][9]))
function choose(id,layer=null){
 item=DB[id];[w,h]=item.size
 for(const b of $('cases').children)b.classList.toggle('on',b.textContent===id)
 $('slider').max=$('z').max=item.size[2];txt('total','/ '+item.size[2])
 for(const el of panels){el.width=w;el.height=h}
 cx=w/2;cy=h/2;zoom=1;mode=$('scope').value
 updateStats();load(layer==null?rank()[0]:layer);metrics()
}
function chart(){
 const graph=$('graph'),d=item[mode].slices,ctx=graph.getContext('2d')
 graph.width=Math.max(graph.clientWidth*2,d.length*2);graph.height=118
 const scale=graph.width/d.length,max=Math.max(...d.map(t=>Math.abs(t[9])),1e-12)
 ctx.fillStyle='#44525b';ctx.fillRect(0,59,graph.width,1)
 d.forEach((row,i)=>{
  const y=row[9]/max*53
  ctx.fillStyle=y>0?'#59cfcd':'#fa857c';ctx.fillRect(i*scale,59,Math.max(1,scale-1),-y)
 })
 ctx.fillStyle='#ffdd72';ctx.fillRect((idx+.5)*scale-1,0,3,118)
}
async function load(z){
 const token=++lastToken
 idx=Math.max(0,Math.min(item.size[2]-1,Math.round(z)))
 $('slider').value=$('z').value=idx+1
 const d=item[mode].slices[idx],inst=item.instances[idx]
 txt('instance','DICOM 实例 '+inst[0]+'　Z '+fmt(inst[1],2)+' mm')
 txt('change','本层贡献 '+sg(d[9],6)+' 个百分点')
 txt('cc','纳入 '+d[4]+' · 移出 '+d[6]+' · 叶间 '+d[8])
 const pct=(n,k)=>n?fmt(100*k/n,3)+'%':'无肺区'
 txt('ca','本层 LAA '+pct(d[0],d[1]));txt('cb','本层 LAA '+pct(d[2],d[3]))
 chart();txt('msg','读取第 '+(idx+1)+' 层…')
 ct=undefined;for(const el of panels)el.getContext('2d').clearRect(0,0,w,h)
 try{
  const i=idx,arr=await getBlock(item.name,i>>3)
  if(token!==lastToken)return
  const bin=Uint8Array.from(atob(arr[i%8]),c=>c.charCodeAt(0))
  const buf=await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()
  if(token!==lastToken)return
  if(buf.byteLength!==3*w*h)throw Error('影像层长度异常')
  ct=new Int16Array(buf,0,w*h);pack=new Uint8Array(buf,w*h*2)
  A=new Uint8Array(w*h);B=new Uint8Array(w*h)
  for(let j=0;j<A.length;j++){
   const p=pack[j]
   A[j]=mode==='fixed'?Math.floor(p/36):p%6
   B[j]=mode==='repeat'?Math.floor(p/36):Math.floor(p/6)%6
  }
  txt('msg','')
  paint()
 }catch(e){if(token===lastToken)txt('msg',e.message+'。请使用新版 Edge 或 Chrome 打开。')}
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
$('step').onclick=()=>{const d=item[mode].slices;for(let j=1;j<=d.length;j++){const k=(idx+j)%d.length;if(d[k][4]+d[k][6]+d[k][8])return load(k)}}
$('next').onclick=()=>load(idx+1);$('prev').onclick=()=>load(idx-1)
$('home').onclick=()=>magnify(1);$('plus').onclick=()=>magnify(zoom+1);$('out').onclick=()=>magnify(zoom-1)
$('slider').oninput=$('z').onchange=e=>load(Number(e.target.value)-1)
$('scope').onchange=()=>{mode=$('scope').value;updateStats();load(idx)}
$('win').onchange=$('contour').onchange=$('third').onchange=paint
$('graph').onclick=e=>load(Math.floor(e.offsetX/e.target.clientWidth*item.size[2]))
document.onkeydown=e=>{
 if($('images').hidden||['INPUT','SELECT'].includes(e.target.tagName))return
 if(['ArrowLeft','ArrowRight',' '].includes(e.key))e.preventDefault()
 if(e.key==='ArrowRight')load(idx+1);if(e.key==='ArrowLeft')load(idx-1)
 if(e.key===' '&&!plain){plain=true;paint()}
}
document.onkeyup=window.onblur=()=>{if(plain){plain=false;paint()}}
function metrics(){
 const r=$('region').value,s=$('filter').value.toLowerCase()
 const items=item.metrics.filter(m=>(!r||regions[m[0]]===r)&&m.slice(1,5).join(' ').toLowerCase().includes(s)&&(!$('changed').checked||m[5]!==m[6]))
 txt('howmany',items.length+' 项')
 const f=x=>x==null?'—':Number(x.toPrecision(8))
 $('metrics').innerHTML='<table><thead><tr>'+['区域','参数','名称','单位','关闭','开启','差值（后−前）','相对变化 %','边界处理差','重复推理差'].map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+items.map(([i,k,t,u,g,a,b,c])=>'<tr>'+[regions[i],k,t,u,f(a),f(b),a==null||b==null?'—':f(b-a),a&&b!=null?fmt((b-a)*100/a):'—',b==null||c==null?'—':f(b-c),a==null||c==null?'—':f(c-a)].map(t=>'<td>'+t+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
}
$('region').add(new Option('所有区域',''));for(const r of regions)$('region').add(new Option(r,r))
$('region').onchange=$('filter').oninput=$('changed').onchange=metrics
function tab(show){
 $('images').hidden=!show;$('params').hidden=show
 $('layers').classList.toggle('on',show);$('numbers').classList.toggle('on',!show)
 if(show)chart();else{$('scope').value=mode='actual';updateStats();load(idx);metrics()}
}
$('layers').onclick=()=>tab(true);$('numbers').onclick=()=>tab(false)
for(const id of Object.keys(DB)){
 const b=document.createElement('button');b.textContent=id;b.onclick=()=>choose(id);$('cases').append(b)
}
const opts=new URLSearchParams(location.search)
if(['actual','fixed','repeat'].includes(opts.get('mode')))$('scope').value=opts.get('mode')
const initial=Object.hasOwn(DB,opts.get('case'))?opts.get('case'):'CASE_04'
const layer=Number(opts.get('z'))
choose(initial,Number.isInteger(layer)&&layer>0?layer-1:null)
