const q=id=>document.getElementById(id)
const api=window.lung
function el(root,tag,txt=''){
 const item=document.createElement(tag)
 item.textContent=txt
 root.append(item)
 return item
}
export const workUI=`
<section id="task" hidden aria-label="正在处理"><div class="taskCard">
 <div class="taskTop"><i></i><strong id="taskTitle"></strong><time id="clockQ"></time></div>
 <h2 id="taskStage" role="status"></h2><div id="taskCount"></div>
 <progress id="taskBar" aria-label="当前步骤进度"></progress>
 <div id="taskProcess"></div><div id="taskHistory"></div>
 <div class="taskTop"><span id="taskLast"></span><x-button id="taskStop">停止处理</x-button></div>
</div></section>
<dialog id="library" class="qDialog"><div class="qcTop"><strong>JNDX · 六例存档</strong><x-button id="archivePick">选择存档目录</x-button><x-button id="archiveRefresh">刷新</x-button><x-button id="archiveHTML">对照报告</x-button><x-button class="dismiss">关闭</x-button></div>
<div class="qTools"><select id="archiveMode" aria-label="存档方案"></select><span id="archiveLine"></span></div><div id="archiveList"></div><p id="archivePath"></p></dialog>
<dialog id="atlasSelect" class="qDialog"><div class="qcTop"><strong>Med-Atlas · 选择 CT 序列</strong><x-button id="atlasAll">识别整个目录</x-button><x-button class="dismiss">关闭</x-button></div>
<div class="qTools"><input id="atlasFilter" placeholder="筛选序列 / 路径"><span id="atlasCount"></span></div><div id="atlasList"></div></dialog>
<dialog id="templatePage" class="qDialog"><div class="qcTop"><strong>参数模板</strong><x-button id="tplExport">导出模板 JSON</x-button><x-button class="dismiss">关闭</x-button></div>
<div class="qTools"><select id="tplArea" aria-label="模板区域"></select><select id="tplGroup" aria-label="模板参数组"></select><input id="tplFind" placeholder="名称 / 代码 / 单位"><label><input type="checkbox" id="tplEmpty">仅待填</label></div>
<div class="qTools"><x-button id="tplOnly">仅选筛选项</x-button><x-button id="tplAll">选中筛选项</x-button><x-button id="tplNone">清除筛选项</x-button><span id="tplCount"></span></div>
<p>选中的参数按所选区域导出为空值。填写数值后用「导入 JSON」补录，已计算的值受保护。</p><div id="tplList"></div></dialog>`
const duration=ms=>[Math.floor(ms/60000),Math.floor(ms/1000)%60].map(n=>String(n).padStart(2,'0')).join(':')
export function monitor(note,ready){
 let timer,started,updated,current,cancelled
 const task=q('task')
 const tick=()=>{
  const now=performance.now()
  q('clockQ').textContent=duration(now-started)
  q('taskLast').textContent=cancelled?'正在停止…':'上次进度更新距今 '+duration(now-updated)
 }
 function report(message){
  if(task.hidden||cancelled)return
  if(message.startsWith('@')){q('taskProcess').textContent=message.slice(1);return}
  updated=performance.now()
  const [stage,count]=message.split(' |')
  const parts=count?.match(/^(\d+)\/(\d+) (.+)$/)
  if(stage!==current){
   if(current){
    const history=q('taskHistory')
    history.prepend(el(history,'div',duration(updated-started)+'　'+current))
    if(history.children.length>4)history.lastChild.remove()
   }
   q('taskStage').textContent=current=stage
  }
  const bar=q('taskBar')
  if(parts){
   bar.max=+parts[2];bar.value=+parts[1]
   q('taskCount').textContent=count+'　·　当前步骤 '+Math.floor(bar.position*100)+'%'
  }else{
   bar.removeAttribute('value')
   q('taskCount').textContent='正在处理'
  }
  note(message.replace(' |',' · '))
  tick()
 }
 api.progress(report)
 q('taskStop').onclick=()=>{cancelled=true;q('taskStop').disabled=true;tick();api.stop()}
 return async p=>{
  started=updated=performance.now();current='';cancelled=false
  task.hidden=false
  q('taskStop').disabled=!!p.case
  for(const node of q('qct').children)if(node!==task)node.inert=true
  q('taskHistory').replaceChildren()
  q('taskProcess').textContent=''
  q('taskTitle').textContent=p.correction?'应用轮廓修订 · 重算参数':p.case?'载入 '+p.case:p.probeGpu?'计算设备检测':p.discover?'DICOM 自动识别':p.preflightOnly?'计算前质控':({respiratory:'吸呼双期',contrast:'增强多期',spectral:'能谱对照'}[p.workflow]||'单期肺 CT')+' · 自动分析'
  report(p.case?'读取存档和质控记录':'正在启动内置计算引擎')
  timer=setInterval(tick,500)
  try{
   const response=await api.run(p)
   if(cancelled&&!p.correction)throw Error('已停止处理')
   if(response?.importError&&!(p.discover&&response.diagnostics))throw Error(response.importError)
   return response
  }catch(e){if(cancelled)throw Error('已停止处理');throw Error(e.message.replace(/^Error invoking remote method 'q:run':\s*(?:Error:\s*)?(?:ValueError:\s*)?/,'')||'计算未完成')}
  finally{
   clearInterval(timer);task.hidden=true
   for(const node of q('qct').children)node.inert=false
   setTimeout(ready,0)
  }
 }
}
function table(id,headers){
 const wrap=q(id);wrap.replaceChildren()
 const t=el(wrap,'table'),tr=el(el(t,'thead'),'tr')
 headers.forEach(h=>el(tr,'th',h))
 return el(t,'tbody')
}
function action(tr,title,fn){
 const b=el(el(tr,'td'),'x-button',title)
 b.onclick=fn
}
export function library(load,format,note){
 let db
 const mode=q('archiveMode')
 mode.innerHTML=q('variant').innerHTML
 for(const b of document.querySelectorAll('.dismiss'))b.onclick=()=>b.closest('dialog').close()
 function render(){
  const records=db?.rows||[]
  const count=records.filter(r=>r[mode.value]).length
  q('archiveLine').textContent=count+' / 6 例可用 · 选择 results、JNDX 或 grid_study 文件夹'
  q('archivePath').textContent=db?.path||'本机尚未关联存档'
  q('archiveHTML').disabled=!db?.review
  const body=table('archiveList',['病例','TLV mL','LAA−950 %','Δ LAA 较原始 / 百分点','TBV mL','Pi10 mm',''])
  for(const row of records){
   const tr=el(body,'tr'), d=row[mode.value]
   el(tr,'td',row.id)
   const delta=d&&row.native?d.LAA-row.native.LAA:null
   for(const v of [d?.TLV,d?.LAA,delta,d?.TBV,d?.Pi10])el(tr,'td',format(v))
   if(d)action(tr,'载入',()=>{q('library').close();load(row.id,mode.value)})
   else el(tr,'td','缺失或无效')
  }
 }
 async function refresh(pick=false){
  try{
   db=await api.archives(pick)
   q('cases').hidden=!db.path
   for(const o of q('cases').options)if(o.value)o.disabled=!db.rows.some(r=>r.id===o.value&&(r.native||r.mapped||r.normalized))
   render()
  }catch(e){q('archiveLine').textContent=e.message}
 }
 mode.onchange=render
 q('archivePick').onclick=()=>refresh(true)
 q('archiveRefresh').onclick=()=>refresh()
 q('archiveHTML').onclick=async()=>{const e=await api.review();if(e)note(e)}
 q('review').onclick=()=>{mode.value=q('variant').value;render();q('library').showModal();refresh()}
 refresh()
}
export function atlasPicker(discover,note){
 const search=q('atlasFilter')
 function render(){
  const rows=window.lungAtlas?.cases||[]
  const body=table('atlasList',['序列','层数','目录',''])
  const query=search.value.toLowerCase()
  for(const s of rows){
   if(![s.name,s.series,s.path].join(' ').toLowerCase().includes(query))continue
   const tr=el(body,'tr')
   el(tr,'td',s.series||s.name||'CT')
   el(tr,'td',s.files)
   el(tr,'td',s.path)
   action(tr,'取此序列',()=>{q('atlasSelect').close();discover(window.lungAtlas?.root||s.path,s.uid)})
  }
  q('atlasCount').textContent=body.children.length+' / '+rows.length+' 个候选序列'
 }
 search.oninput=render
 q('atlasAll').onclick=()=>{q('atlasSelect').close();discover(window.lungAtlas.root)}
 return ()=>{
  if(!window.lungAtlas?.root)return note('请在 Med-Atlas 选择工作目录')
  search.value='';render();q('atlasSelect').showModal()
 }
}
export function template(areas,fields,groups,measure,origin,make){
 const region=q('tplArea'),group=q('tplGroup'),search=q('tplFind'),empty=q('tplEmpty')
 region.add(new Option('所有区域',''))
 for(const [k,t] of Object.entries(areas))region.add(new Option(t,k))
 group.add(new Option('所有参数组',''))
 for(const g of Object.keys(groups))group.add(new Option(g,g))
 const selection=new Set(fields.map(f=>f[0]))
 let visible=[]
 function render(){
  const regions=region.value?[region.value]:Object.keys(areas)
  const samples=regions.map(measure)
  const missing=(i,k)=>samples[i][k]==null
  const include=(i,k)=>!empty.checked||missing(i,k)
  const out={}
  let n=0
  for(const [i,r] of regions.entries()){
   const keys=[...selection].filter(k=>include(i,k))
   if(keys.length)out[r]=Object.fromEntries(keys.map(k=>[k,null]))
   n+=keys.length
  }
  q('tplCount').textContent='已选 '+selection.size+' 个参数 · 导出 '+n+' 个区域值'
  q('tplExport').disabled=!n
  q('tplExport').onclick=()=>api.save(JSON.stringify(make(out),null,2),'json')
  const body=table('tplList',['','参数','名称','单位','组别',region.value?'当前值':'有值区域','来源'])
  visible=[]
  for(const [k,t,u,g] of fields){
   if(group.value&&g!==group.value||![k,t,u,g].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))continue
   if(!regions.some((r,i)=>include(i,k)))continue
   visible.push(k)
   const tr=el(body,'tr'),cb=el(el(tr,'td'),'input')
   cb.type='checkbox';cb.setAttribute('aria-label',k);cb.checked=selection.has(k)
   cb.onchange=()=>{if(cb.checked)selection.add(k);else selection.delete(k);render()}
   for(const v of [k,t,u,g,region.value?samples[0][k]??'—':samples.filter(d=>d[k]!=null).length+' / '+regions.length,region.value?origin(region.value,k):'—'])el(tr,'td',v)
  }
 }
 for(const id of ['tplArea','tplGroup','tplFind','tplEmpty'])q(id).oninput=render
 q('tplOnly').onclick=()=>{selection.clear();visible.forEach(k=>selection.add(k));render()}
 q('tplAll').onclick=()=>{visible.forEach(k=>selection.add(k));render()}
 q('tplNone').onclick=()=>{visible.forEach(k=>selection.delete(k));render()}
 q('template').onclick=()=>{render();q('templatePage').showModal()}
}
