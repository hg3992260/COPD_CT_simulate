// Plane buffers are transient. History stores immutable sparse changes from the automatic mask.
export function initContours(dialog,apply){
 const api=window.lung
 const root=dialog.querySelector('div').attachShadow({mode:'open'})
 root.innerHTML=`<style>
 :host{display:block;height:100%;font:14px 'Microsoft YaHei UI',sans-serif;color:#dbe9ef;font-variant-numeric:tabular-nums}
 *{box-sizing:border-box}main{height:100%;display:grid;grid-template-rows:auto 1fr auto;gap:10px;padding:14px 18px}
 header,footer,.line{display:flex;align-items:center;gap:8px}header b{font-size:18px;margin-right:8px}
 button,select,input{font:inherit;color:inherit;accent-color:#51cdd2;min-width:0}button,select,input[type=number]{padding:6px 10px;background:#172d3c;border:1px solid #37576b;border-radius:4px}
 button{cursor:pointer;white-space:nowrap}button:enabled:hover,button.active{background:#185568;border-color:#57d4dc;color:white}button:disabled{opacity:.42;cursor:default}
 button:focus-visible{outline:2px solid #60e2e8}#apply{background:#116352;border-color:#40b89e;font-weight:bold;padding:8px 20px}
 section{min-height:0;display:grid;gap:14px;grid-template-columns:1fr 274px}#stage{min-width:0;position:relative;background:black;overflow:hidden;border:1px solid #284052}
 canvas{position:absolute;touch-action:none;cursor:crosshair;image-rendering:pixelated}#ring{pointer-events:none;position:absolute;border:1px solid white;box-shadow:0 0 2px black;border-radius:50%}
 #legend,#cursor{position:absolute;left:12px;pointer-events:none;padding:4px 8px;background:#06121dbf;font-size:13px}#legend{top:10px}#cursor{bottom:10px}
 aside{background:#10202c;border:1px solid #253d4d;padding:14px;overflow:auto;line-height:1.6}
 h3{font-size:14px;color:#8ee2e7;margin:0 0 10px}hr{border:0;border-top:1px solid #2a414f;margin:14px 0}
 .line{margin:8px 0}.line>*{flex:1;text-align:center}.wide{flex:1}#z{width:80px}#radius{width:100%}
 small{color:#a4bbc9;display:block;font-size:12px}#message{color:#ffca84;overflow-wrap:anywhere}
 #stats{font-size:14px;color:#ffd17b}#jump{width:100%}#status{color:#80dcd6}#guide{min-height:38px}
 @media(max-width:1100px){main{padding:8px}header{flex-wrap:wrap}section{grid-template-columns:1fr 244px}aside{padding:8px}button{padding:6px}}
 </style>
 <main><header><b>肺组织轮廓</b><span id="status"></span><span class="wide"></span>
 <button id="read">载入修订</button><button id="write">保存修订</button><button id="close">关闭</button><button id="apply">应用并重算</button></header>
 <section><div id="stage"><canvas id="image"></canvas><i id="ring" hidden></i>
 <div id="legend"><span style="color:#55edff">━ 自动</span>　<span style="color:#ffd54b">━ 修订</span>　白 重合　<span style="color:#4cffa4">■ 补入</span>　<span style="color:#ff7797">■ 擦除</span>　<span style="color:#cb9dff">■ 改叶</span></div>
 <div id="cursor"></div></div>
 <aside><h3>主序列 · 轴位定量轮廓</h3>
 <div class="line"><button id="drag">拖边</button><button id="add">补画</button><button id="erase">擦除</button></div>
 <small id="guide"></small><div class="line"><span>作用半径</span><strong id="size"></strong></div>
 <input type="range" id="radius" min="1" max="48" value="15" aria-label="作用半径">
 <div class="line"><select id="lobe" aria-label="补画肺叶"><option value="0">邻近肺叶 · 仅补空白</option><option value="1">左上叶</option><option value="2">左下叶</option><option value="3">右上叶</option><option value="4">右中叶</option><option value="5">右下叶</option></select></div>
 <div class="line"><button id="undo">撤销</button><button id="redo">重做</button></div>
 <div class="line"><button id="reset">还原本层</button><button id="all">还原全部</button></div><hr>
 <h3>与自动分割对比</h3><div id="stats"></div><div id="area"></div><div class="line"><select id="jump" aria-label="已修改层"></select></div>
 <small>应用后更新定量结果。保存修订可在同一自动分割上继续编辑。</small><div id="message" role="alert"></div><hr>
 <h3>图像</h3><div class="line"><button id="minus">−</button><button id="fit">1×</button><button id="plus">＋</button></div>
 <div class="line"><select id="window" aria-label="窗宽窗位"><option value="1500,-550">肺窗</option><option value="400,40">纵隔窗</option><option value="2000,-400">宽肺窗</option></select>
 <select id="lines" aria-label="轮廓显示"><option value="both">双轮廓</option><option value="work">仅修订</option><option value="base">仅自动</option></select></div>
 <small>滚轮翻层 · 右键平移 · 按住空格查看 CT<br>Ctrl + Z 撤销 · Ctrl + Y 重做</small></aside></section>
 <footer><button id="prev">上一层</button><input id="z" aria-label="层号" type="number"><span id="range"></span>
 <input class="wide" type="range" id="slider" aria-label="轴位层"><button id="next">下一层</button></footer></main>`
 const $=id=>root.getElementById(id),txt=(id,t)=>$(id).textContent=t
 const canvas=$('image'),stage=$('stage'),ctx=canvas.getContext('2d'),ring=$('ring')
 const lobes=['肺外','左上叶','左下叶','右上叶','右中叶','右下叶']
 let w,h,lo,hi,z,dx,dy,ct,original,work,meta,applied,draft,undo,redo,tool,stroke,token=0,zoom,panX,panY,plain,dirty
 const flatten=m=>[...m.keys()].sort((a,b)=>a-b).flatMap(k=>m.get(k))
 const pack=()=>({...meta,runs:flatten(draft)})
 function group(o){
  if(o?.format!==meta.format||o.key!==meta.key||!Array.isArray(o.runs))throw Error('请载入与当前自动分割匹配的修订文件')
  const m=new Map()
  let last=-1
  for(const row of o.runs){
   if(!Array.isArray(row)||row.length!==5||!row.every(Number.isSafeInteger))throw Error('修订记录格式无效')
   const [k,i,n,a,b]=row
   if(k<lo||k>hi||i<0||n<=0||i+n>w*h||a<0||a>5||b<0||b>5||a===b||k*w*h+i<last)throw Error('层段、位置或肺叶标签无效')
   last=k*w*h+i+n
   if(!m.has(k))m.set(k,[])
   m.get(k).push(row)
  }
  return m
 }
 function summary(){
  const d=flatten(draft)
  dirty=JSON.stringify(d)!==JSON.stringify(meta.runs)
  txt('status',!ct?'载入中…':dirty?'草稿 · 尚未重算':d.length?'已应用修订':'自动分割')
  txt('stats',draft.size+' 层 · '+d.reduce((s,r)=>s+r[2],0)+' 个体素变化')
  const area=(draft.get(z)||[]).reduce((s,r)=>s+r[2]*((r[4]>0)-(r[3]>0)),0)*dx*dy
  txt('area','本层肺面积变化 '+(area>0?'+':'')+area.toFixed(2)+' mm²')
  $('jump').replaceChildren(new Option('定位已修改层…',''),...[...draft.keys()].sort((a,b)=>a-b).map(k=>new Option('第 '+(k+1)+' 层',k)))
  for(const [id,ok] of Object.entries({apply:dirty,undo:undo.length,redo:redo.length,write:d.length,reset:draft.has(z),all:d.length,read:true,jump:d.length})){
   $(id).disabled=!ok||!ct||!!stroke
  }
  $('prev').disabled=z<=lo;$('next').disabled=z>=hi
 }
 function fit(){
  if(!dialog.open)return
  const scale=Math.min(stage.clientWidth/(w*dx),stage.clientHeight/(h*dy))*zoom
  const width=w*dx*scale,height=h*dy*scale
  panX=Math.min(width*.46,Math.max(-width*.46,panX))
  panY=Math.min(height*.46,Math.max(-height*.46,panY))
  Object.assign(canvas.style,{width:width+'px',height:height+'px',left:((stage.clientWidth-width)/2+panX)+'px',top:((stage.clientHeight-height)/2+panY)+'px'})
  txt('fit',+zoom.toFixed(2)+'×')
  ring.hidden=true
 }
 new ResizeObserver(fit).observe(stage)
 function edge(a,i){
  return a[i]&&(a[i]!==a[i-1]||a[i]!==a[i+1]||a[i]!==a[i-w]||a[i]!==a[i+w]||i%w===0||i%w===w-1)
 }
 function paint(){
  if(!ct)return
  const frame=ctx.createImageData(w,h),pixels=frame.data
  const [ww,wc]=$('window').value.split(',').map(Number),lines=$('lines').value
  for(let i=0;i<ct.length;i++){
   const g=Math.max(0,Math.min(255,(ct[i]-wc)*255/ww+127.5)),p=4*i
   pixels[p]=pixels[p+1]=pixels[p+2]=g;pixels[p+3]=255
   if(plain)continue
   const a=lines!=='work'&&edge(original,i),b=lines!=='base'&&edge(work,i)
   if(a||b)pixels.set(a&&b?[255,255,255]:a?[54,225,255]:[255,206,38],p)
   else if(lines==='both'&&original[i]!==work[i]){
    const color=!work[i]?[255,53,109]:!original[i]?[24,233,121]:[181,99,255]
    for(let j=0;j<3;j++)pixels[p+j]=.52*g+.48*color[j]
   }
  }
  ctx.putImageData(frame,0,0)
 }
 function refresh(){
  work=original.slice()
  for(const [,i,n,a,b] of draft.get(z)||[]){
   if(!original.subarray(i,i+n).every(v=>v===a))throw Error('修订与该层的自动分割不匹配')
   work.fill(b,i,i+n)
  }
  summary();paint()
 }
 async function load(k){
  if(stroke||!Number.isFinite(k))return
  z=Math.max(lo,Math.min(hi,Math.round(k)))
  const id=++token
  $('slider').value=$('z').value=z+1
  ct=null;ring.hidden=true;ctx.clearRect(0,0,w,h);summary();txt('cursor','');txt('message','')
  try{
   const raw=await api.slice(['Contour',0,z,''])
   if(id!==token||!dialog.open)return
   const bytes=Uint8Array.from(atob(raw),c=>c.charCodeAt(0))
   if(bytes.length!==w*h*5)throw Error('无法读取图层，请重新定位')
   ct=new Float32Array(bytes.buffer,0,w*h)
   original=bytes.slice(w*h*4)
   for(const [,i,n,a] of applied.get(z)||[])original.fill(a,i,i+n)
   refresh()
  }catch(e){if(id===token){txt('message',e.message);txt('status','载入失败')}}
 }
 function replace(m){
  undo.push({m:draft,z});redo=[];draft=m
  try{refresh()}catch(e){draft=undo.pop().m;refresh();throw e}
 }
 function history(from,to){
  if(!ct||stroke||!from.length)return
  const prev=from.pop()
  to.push({m:draft,z:prev.z});draft=prev.m
  if(prev.z!==z)load(prev.z)
  else refresh()
 }
 function commit(){
  const rows=[]
  for(let i=0;i<work.length;){
   const a=original[i],b=work[i]
   if(a===b){i++;continue}
   const start=i++
   while(i<work.length&&original[i]===a&&work[i]===b)i++
   rows.push([z,start,i-start,a,b])
  }
  if(JSON.stringify(rows)===JSON.stringify(draft.get(z)||[]))return summary()
  const m=new Map(draft)
  if(rows.length)m.set(z,rows)
  else m.delete(z)
  replace(m)
 }
 function near(x,y,r,outline){
  let best=r*r+1,found=0
  for(let j=Math.max(0,y-r);j<=Math.min(h-1,y+r);j++)
   for(let i=Math.max(0,x-r);i<=Math.min(w-1,x+r);i++){
    const d=(i-x)**2+(j-y)**2,p=j*w+i
    if(d<best&&(outline?edge(work,p):work[p])){best=d;found=work[p]}
   }
  return found
 }
 function draw(x,y){
  const {mode,r,sx,sy,base,label}=stroke
  if(mode==='drag'){
   work.set(base)
   const d=Math.max(1,Math.hypot(x-sx,y-sy)/(.55*r)),vx=(x-sx)/d,vy=(y-sy)/d
   for(let j=Math.max(0,sy-r);j<=Math.min(h-1,sy+r);j++)
    for(let i=Math.max(0,sx-r);i<=Math.min(w-1,sx+r);i++){
     const f=1-((i-sx)**2+(j-sy)**2)/(r*r)
     if(f<=0)continue
     const u=Math.round(i-vx*f*f),v=Math.round(j-vy*f*f)
     work[j*w+i]=(u>=0&&u<w&&v>=0&&v<h)?base[v*w+u]:0
    }
  }else{
   const steps=Math.max(1,Math.ceil(Math.hypot(x-stroke.x,y-stroke.y)))
   for(let t=1;t<=steps;t++){
    const cx=Math.round(stroke.x+(x-stroke.x)*t/steps),cy=Math.round(stroke.y+(y-stroke.y)*t/steps)
    for(let j=Math.max(0,cy-r);j<=Math.min(h-1,cy+r);j++)
     for(let i=Math.max(0,cx-r);i<=Math.min(w-1,cx+r);i++){
      if((i-cx)**2+(j-cy)**2<=r*r&&(!stroke.blank||!work[j*w+i]))work[j*w+i]=label
     }
   }
   stroke.x=x;stroke.y=y
  }
  paint()
 }
 function point(e){
  const b=canvas.getBoundingClientRect()
  const x=Math.floor((e.clientX-b.left)*w/b.width),y=Math.floor((e.clientY-b.top)*h/b.height)
  const r=+$('radius').value
  ring.hidden=plain||x<0||y<0||x>=w||y>=h||stroke?.mode==='pan'
  if(!ring.hidden){
   Object.assign(ring.style,{left:canvas.offsetLeft+(x+.5-r)*b.width/w+'px',top:canvas.offsetTop+(y+.5-r)*b.height/h+'px',width:2*r*b.width/w+'px',height:2*r*b.height/h+'px'})
   txt('cursor','第 '+(z+1)+' 层　'+Math.round(ct[y*w+x])+' HU　'+lobes[work[y*w+x]])
  }
  return {x,y,r}
 }
 canvas.oncontextmenu=e=>e.preventDefault()
 canvas.onpointerleave=()=>{ring.hidden=true}
 canvas.onpointerdown=e=>{
  if(!ct||stroke||plain||![0,2].includes(e.button))return
  e.preventDefault();txt('message','')
  const {x,y,r}=point(e),mode=e.button===2?'pan':tool
  let label=0,blank=false
  if(mode==='drag'&&!near(x,y,Math.min(5,Math.ceil(r/2)),true))return txt('message','请从分割线上开始拖动')
  if(mode==='add'){
   blank=+$('lobe').value===0
   label=+$('lobe').value||near(x,y,Math.max(r,8),false)
   if(!label)return txt('message','没有邻近肺叶，请指定补画的肺叶')
  }
  if(mode!=='pan'&&$('lines').value==='base')$('lines').value='both'
  canvas.setPointerCapture(e.pointerId)
  stroke={mode,r,x,y,sx:x,sy:y,label,blank,id:e.pointerId,base:mode==='drag'?work.slice():null,px:e.clientX-panX,py:e.clientY-panY}
  if(mode!=='pan')draw(x,y)
  summary()
 }
 canvas.onpointermove=e=>{
  if(!ct)return
  const {x,y}=point(e)
  if(!stroke||stroke.id!==e.pointerId)return
  if(stroke.mode==='pan'){panX=e.clientX-stroke.px;panY=e.clientY-stroke.py;fit()}
  else draw(x,y)
 }
 canvas.onpointerup=e=>{
  if(stroke?.id!==e.pointerId)return
  canvas.onpointermove(e)
  stroke=null;commit()
 }
 canvas.onlostpointercapture=canvas.onpointercancel=e=>{if(stroke?.id===e.pointerId){stroke=null;refresh()}}
 function select(mode){
  tool=mode
  for(const k of ['drag','add','erase'])$(k).classList.toggle('active',k===mode)
  $('lobe').disabled=mode!=='add'
  txt('guide',({drag:'按住白色或黄色分割线向内或向外拖动。',add:'拖动补入肺区。指定肺叶后可覆盖原标签。',erase:'拖动移除肺组织。松开鼠标结束本笔。'})[mode])
 }
 for(const k of ['drag','add','erase'])$(k).onclick=()=>select(k)
 $('radius').oninput=()=>txt('size',$('radius').value+' px')
 $('window').onchange=$('lines').onchange=paint
 $('slider').oninput=e=>load(+e.target.value-1)
 $('z').onchange=e=>load(+e.target.value-1)
 $('jump').onchange=e=>{if(e.target.value!=='')load(+e.target.value)}
 $('prev').onclick=()=>load(z-1);$('next').onclick=()=>load(z+1)
 stage.onwheel=e=>{e.preventDefault();if(!stroke&&e.deltaY)load(z+Math.sign(e.deltaY))}
 $('fit').onclick=()=>{zoom=1;panX=panY=0;fit()}
 $('plus').onclick=()=>{zoom=Math.min(8,zoom*1.5);fit()}
 $('minus').onclick=()=>{zoom=Math.max(1,zoom/1.5);fit()}
 $('undo').onclick=()=>history(undo,redo);$('redo').onclick=()=>history(redo,undo)
 $('reset').onclick=()=>{const m=new Map(draft);m.delete(z);replace(m)}
 $('all').onclick=()=>replace(new Map())
 dialog.onkeydown=e=>{
  if(e.ctrlKey&&['z','y'].includes(e.key.toLowerCase())){
   e.preventDefault();$(e.key.toLowerCase()==='z'&&!e.shiftKey?'undo':'redo').click()
  }else if(e.code==='Space'&&!stroke){e.preventDefault();if(!plain){plain=true;paint()}}
 }
 function unhide(){if(plain){plain=false;paint()}}
 dialog.onkeyup=e=>{if(e.code==='Space')unhide()}
 window.addEventListener('blur',unhide)
 $('write').onclick=async()=>{
  try{if(await api.save(JSON.stringify(pack()),'json'))txt('message','已保存修订文件')}
  catch(e){txt('message',e.message)}
 }
 $('read').onclick=async()=>{
  try{
   const s=await api.file('json')
   if(!s)return
   const m=group(JSON.parse(s.replace(/^\uFEFF/,'')))
   replace(m);load(m.keys().next().value??z)
  }catch(e){txt('message',e.message)}
 }
 function clear(){
  token++;meta=applied=draft=undo=redo=original=work=ct=stroke=null
  ctx.clearRect(0,0,w,h)
 }
 function close(){
  if(stroke)return
  if(dirty&&!confirm('关闭会丢弃未应用的轮廓草稿。确认关闭？'))return
  dialog.close();clear()
 }
 $('close').onclick=close;dialog.oncancel=e=>{e.preventDefault();close()}
 $('apply').onclick=async()=>{
  if(!dirty||!ct||stroke)return
  const change=pack()
  dialog.close()
  try{await apply(change,z);clear()}
  catch(e){dialog.showModal();fit();txt('message','未应用，草稿已保留。'+e.message)}
 }
 return (result,at)=>{
  meta=result.editor
  ;[,h,w]=result.stack.shape
  ;[,dy,dx]=result.stack.spacing
  ;[lo,hi]=result.qc.insp.analysisSlices.map(n=>n-1)
  applied=group(meta);draft=applied;undo=[];redo=[];plain=false
  canvas.width=w;canvas.height=h
  for(const id of ['slider','z']){$(id).min=lo+1;$(id).max=hi+1}
  txt('range','/ '+(hi+1)+' 层'+(result.qc.insp.lobeModel?' · '+result.qc.insp.lobeModel.label+' 主定量':''))
  $('lines').value='both';$('lobe').value='0';$('radius').oninput()
  select('drag');dialog.showModal();$('fit').click();load(at)
 }
}
