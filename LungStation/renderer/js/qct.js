import {initContours} from './contour.js'
import {initBoundary} from './boundary.js'
import {workUI,monitor,atlasPicker,library,template} from './workbench.js'
import {resultRows,branchRows} from './routes_export.js'
import {routes,routeUI,comparisonPanel,compare} from './routes.js'
import {settings,panel,options,initQC,openQC} from './preflight.js'
import {reduceObservations} from './observations.js'
import {fields,groups,derive} from './metrics.js'
const q=s=>document.getElementById(s), api=window.lung
const areas={whole_lung:'全肺',left_lung:'左肺',right_lung:'右肺',left_upper_lobe:'左上叶',left_lower_lobe:'左下叶',right_upper_lobe:'右上叶',right_middle_lobe:'右中叶',right_lower_lobe:'右下叶'}
const folders={insp:'主序列目录',exp:'另选呼气目录',airways:'气道掩膜',masks:'五叶掩膜',vessel:'血管掩膜'}
let lastRequest
let params={},result={},group='',busy=false,source='',extras={},observed={},plane=0,layer='LAA'
const btn=(id,t)=>'<x-button id="'+id+'">'+t+'</x-button>'
q('qct').innerHTML=`
<div class="qbar"><strong>Thorax <b>·</b> QCT</strong><select id="cases"><option value="">本地计算</option>${Array.from({length:6},(_,i)=>'<option value="CASE_0'+(i+1)+'">JNDX · CASE 0'+(i+1)+'</option>').join('')}</select><select id="variant" aria-label="存档方案" hidden><option value="native">原始</option><option value="normalized">1 mm 全程</option><option value="mapped">肺叶回映</option></select>
${btn('review','载入六例存档')}${btn('take','取 Atlas 序列')}${btn('qcView','质控报告')}${btn('template','参数模板')}${btn('merge','导入 JSON')}<span></span>${btn('branches','分支 CSV')}${btn('exportQ','导出结果')}</div>
<aside><h4>Med-Atlas 工作目录</h4><div id="atlasPath">尚未选择目录</div>${btn('atlasBrowse','浏览 Atlas 序列')}${btn('scanNow','导入并自动识别')}
<div id="spacingBox"><label><input type="checkbox" role="switch" id="spacingQC" checked> 层距质控 <b id="spacingState">开启</b></label>
<small id="forceHint" hidden>允许层距异常的单期 CT 强制计算。仅按实有切片和中位层距估算，不补层。</small></div>${routeUI}<select id="deviceQ" aria-label="分割设备"><option value="auto">自动 · GPU 优先 / CPU</option><option value="cpu">仅 CPU · 无需显卡</option></select>${btn('checkGpu','检测计算设备')}<div id="gpuInfo" role="status" hidden></div><label><input id="autoQ" type="checkbox" checked> 自动分割与定量</label>${Object.entries(folders).map(([k,t])=>'<div class="pick">'+btn('pick'+k,t+'  ＋')+btn('clear'+k,'×')+'</div>').join('')}
${settings}<h4>原始层段 · 从 1 开始</h4><div class="bounds">${['起始层','结束层','中心层','半径 mm'].map((t,i)=>'<input type="number" min="1" id="bound'+i+'" placeholder="'+t+'">').join('')}</div>
<small>中心层优先 · 默认半径 100 mm</small>
<label><input type="checkbox" id="paired"> 已核实真实吸呼双相</label>
<select id="mesh" aria-label="双相配准网格" hidden><option value="0">配准 · 8 × 8 × 4</option>${['80 / 120','50 / 75','35 / 55','24 / 36','18 / 27'].map((s,i)=>'<option value="'+(i+1)+'">配准 '+(i+1)+' · '+s+' mm</option>').join('')}</select>
${btn('runQ','开始计算')}
<h4>参数组</h4><nav id="qnav"></nav></aside>
<section class="qview"><div id="summary"></div><div id="maskReview" hidden><span id="maskBasis"></span>${btn('modelBoundary','模型对照')}${btn('editContour','编辑轮廓')}${btn('boundaryView','逐层边界')}${btn('boundaryMetrics','参数差异')}</div><div class="qs"><strong id="figTitle">区域分析</strong><select id="mapQ"></select><select id="planeQ"><option>轴位</option><option>冠状</option><option>矢状</option></select></div>
<div id="preview"></div><div id="sliceTools" hidden><input type="range" id="sliceQ" min="1" aria-label="层号"><small id="sliceNum"></small><select id="blendQ" aria-label="叠加方式"><option value="mix">叠加</option><option value="ct">CT</option><option value="map">图层</option></select>${btn('savePic','保存 PNG')}</div><div id="legend"></div>
<div id="regional"></div></section>
<section class="qtable"><div class="qs"><select id="areaQ"></select><input id="findQ" placeholder="搜索全部参数 / 单位"><label><input type="checkbox" id="measured" checked> 有值</label></div><div id="metrics"></div></section>
<footer><span id="qnote">选择病例目录后开始计算 · 默认自动分割</span><b>科研原型 · 未经临床验证</b></footer>${panel}${comparisonPanel}${workUI}<dialog id="contourDialog" aria-label="编辑肺组织轮廓"><div></div></dialog><dialog id="boundaryDialog" aria-label="肺叶边界复核"><div></div></dialog>`
q('station').addEventListener('change',()=>{q('qct').hidden=q('station').value!=='lung';document.body.classList.toggle('onLung',!q('qct').hidden);window.dispatchEvent(new Event('resize'))})
const val=v=>Number.isFinite(v)?v.toLocaleString('en-US',{maximumFractionDigits:Math.abs(v)<0.01?6:3}):'—'
const note=t=>q('qnote').textContent=t
let pendingAtlas=false,atlasRoot='',lastImport=null
const execute=monitor(note,flushAtlas)
const syncQC=initQC(reset,()=>result,()=>!!params.exp)
q('qcView').onclick=()=>result.qc?openQC(result):q('cases').value?openQC({},'此存档未包含质控记录'):q('qcOnly').click()
library((id,variant)=>{
 q('cases').value=id
 q('variant').value=variant
 run({case:id,variant})
},val,note)
q('deviceQ').onchange=()=>{q('gpuInfo').hidden=true;reset()}
q('checkGpu').onclick=async()=>{
 if(busy)return
 const el=q('gpuInfo')
 busy=true;el.hidden=false;el.textContent='正在检测 PyTorch…'
 q('checkGpu').disabled=q('deviceQ').disabled=q('cases').disabled=q('variant').disabled=true
 try{
  const d=await execute({probeGpu:true,device:q('deviceQ').value})
  const lines=['PyTorch '+d.torch+' · '+d.device.toUpperCase()]
  if(d.cuda)lines.push('CUDA '+d.cuda)
  for(const c of d.adapters)lines.push(c.name+(c.capability?' · '+c.memoryGB+' GB · CC '+c.capability:''),c.status)
  if(d.reason)lines.push(d.reason)
  el.textContent=lines.join('\n')
 }catch(e){el.textContent='检测失败 · '+e.message}
 finally{busy=false;q('checkGpu').disabled=q('deviceQ').disabled=q('cases').disabled=q('variant').disabled=false}
}
function controls(){
 syncQC()
 q('mesh').hidden=q('paired').parentElement.hidden=!params.exp
 q('pickexp').parentElement.hidden=!!params.other||!params.insp
 q('autoQ').parentElement.hidden=!!params.other
 for(let i=0;i<4;i++){
  const field=q('bound'+i);field.disabled=params.workflow==='contrast'
  if(field.disabled)field.value=''
 }
 q('qcPolicy').querySelector('[value=bands]').disabled=params.workflow==='spectral'||q('qcProfile').value!=='standard'
 q('qcMode').querySelector('[value=normalized]').disabled=!q('autoQ').checked||params.workflow==='spectral'
 for(const k of ['airways','masks','vessel'])q('pick'+k).parentElement.style.display=q('autoQ').checked?'none':'flex'
}
controls()
q('mesh').oninput=reset
for(const id of ['qcProfile','qcMode','qcPolicy'])q(id).addEventListener('input',controls)
q('autoQ').onchange=()=>{reset();controls()}
const data=()=>result.data||{}
function measure(r){
 let d={...data()[r],...extras[r],...observed[r]};derive(d);return d
}
function origin(r,k){
 return observed[r]?.[k]!=null?'观测推导':extras[r]?.[k]!=null?'外部':data()[r]?.[k]!=null?(result.archive?'存档':result.batch?'重算':'计算'):measure(r)[k]!=null?'推导':'待输入'
}
function table(){
 const r=q('areaQ').value,d=measure(r),s=q('findQ').value.trim().toLowerCase()
 q('qnav').innerHTML=['',...Object.keys(groups)].map(g=>{
 let f=fields.filter(x=>!g||x[3]===g)
 return '<button class="'+(group===g?'on':'')+'">'+(g||'全部参数')+'<span>'+f.filter(([k])=>d[k]!=null).length+' / '+f.length+'</span></button>'}).join('')
 Array.from(q('qnav').children).forEach((b,i)=>b.onclick=()=>{group=['',...Object.keys(groups)][i];q('findQ').value='';table()})
 let last='',html=''
 for(const [k,t,u,g] of fields){
 if((s?![k,t,u,g].join(' ').toLowerCase().includes(s):group&&g!==group)||(q('measured').checked&&d[k]==null))continue
 if(last!==g){html+='<h4>'+g+'</h4>';last=g}
 const warning=({Pi10:'研究估算 · 新旧分支取样与壁分配不同，不能混用',BV1:'骨架半径分辨率不足时不输出',TVC:'分割后骨架路径计数，非标准化血管计数',TAC:'主连通气道骨架路径数，未经解剖核验',BA:'邻近动脉候选，未核验解剖配对',Noise:'体外空气块，不符合筛选条件时不测量'})[k]||''
 html+='<div title="'+warning+'" class="metric"><strong>'+k+'</strong><span>'+t+'</span><b>'+val(d[k])+'</b><small>'+u+'</small><em class="'+(d[k]==null?'off':'')+'">'+origin(r,k)+'</em></div>'
 }
 q('metrics').innerHTML=html||'<p>没有匹配项</p>';q('metrics').scrollTop=0
 q('summary').innerHTML=[['TLV','肺容积','mL'],['LAA','LAA−950','%'],(d.fSAD!=null?['fSAD','PRM-fSAD','%']:['TBV','肺内血管','mL'])].map(([k,t,u])=>'<div>'+t+'<div><b>'+val(d[k])+'</b> '+u+'</div></div>').join('')
}
let generation=0,sliceTimer,rendered,position
function slice(){
 const id=++generation
 clearTimeout(sliceTimer)
 const at=Number(q('sliceQ').value)
 position[plane]=at-1
 q('sliceNum').textContent=at+' / '+result.stack.shape[plane]
 q('savePic').disabled=true
 sliceTimer=setTimeout(async()=>{
  const image=await api.slice([layer,plane,at-1,q('blendQ').value])
  if(id!==generation)return
  if(!image){note('未能载入当前层');q('preview').replaceChildren();return}
  rendered=image
  const img=new Image()
  img.src='data:image/png;base64,'+image
  q('preview').replaceChildren(img)
  q('savePic').disabled=false
 },60)
}
q('sliceQ').oninput=q('blendQ').onchange=slice
q('savePic').onclick=()=>api.png(rendered)
function preview(){
 ++generation;clearTimeout(sliceTimer)
 const pic=result.pics?.[layer]?.[plane]
 q('mapQ').hidden=q('planeQ').hidden=!pic
 q('figTitle').textContent=pic?(layer==='ReferenceLobes'?'参照模型 · '+result.modelBoundary.model.referenceLabel:result.qc?.insp?.manualContour?'手工修订定量':result.boundary?'原始分割定量':'全肺 · '+layer):'分区低密度占比'
 if(pic){
  const img=new Image()
  img.src='data:image/png;base64,'+pic
  q('preview').replaceChildren(img)
 }else q('preview').innerHTML=Object.keys(data()).map(k=>'<div class="bar">'+areas[k]+'<i><b style="width:'+Math.min(100,data()[k].LAA)+'%"></b></i>'+val(data()[k].LAA)+'%</div>').join('')||'<div class="empty">导入单期、吸呼、能谱或增强 CT<br>或在上方选择 JNDX 结果</div>'
 rendered=pic
 const live=!!result.stack
 q('sliceTools').hidden=!pic
 for(const id of ['sliceQ','sliceNum','blendQ'])q(id).hidden=!live
 q('savePic').disabled=!pic
 if(live){
  q('sliceQ').max=result.stack.shape[plane]
  q('sliceQ').value=position[plane]+1
  slice()
 }
 q('legend').textContent=live&&layer==='V'?'V · 蓝 ≤50%　白 100%　红 ≥150%':pic?({ReferenceLobes:'绿 左上　黄 左下　红 右上　蓝 右中　紫 右下',RawLobes:'绿 左上　黄 左下　红 右上　蓝 右中　紫 右下',Lobes:'绿 左上　黄 左下　红 右上　蓝 右中　紫 右下',Tree:'绿 管腔　黄 管壁　红 动脉　蓝 静脉',LAA:'红 · 低于 −950 HU',PRM:'绿 正常　黄 fSAD　红 Emph　蓝 EE',V:'红 <80%　绿 80–120%　蓝 >120%'})[layer]:'LAA−950%　各区域以自身容积为分母'
}
function show(){
 position=result.stack?.center.slice()
 q('variant').hidden=!q('cases').value
 q('compareView').hidden=!Object.keys(result.comparisonData||{}).length
 q('qcView').disabled=false
 q('qcView').textContent=result.qc?.insp?.override?'强制计算 · 估算值':Object.values(result.qc||{}).some(r=>r.warnings?.length)?'质控报告 · 需复核':'质控报告'
 if(result.workflow)document.querySelector('#qct aside').scrollTop=0
 const keys=Object.keys(data()).filter(k=>Object.hasOwn(areas,k))
 q('areaQ').innerHTML=keys.map(k=>'<option value="'+k+'">'+areas[k]+'</option>').join('')||'<option>全肺</option>'
 q('regional').innerHTML='<div>区域<span>肺容积 mL</span><span>低密度 mL</span><span>LAA %</span></div>'+keys.map(k=>'<button>'+areas[k]+['TLV','LAAvol','LAA'].map(f=>'<span>'+val(data()[k][f])+'</span>').join('')+'</button>').join('')
 q('regional').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{q('areaQ').value=keys[i];table()})
 const names=result.boundary?{Lobes:'肺叶 · 平滑显示',RawLobes:'肺叶 · 原始定量',LAA:'LAA · 原始定量',Tree:'气道与血管'}:{}
 const edit=result.qc?.insp?.manualContour
 if(edit){names[result.boundary?'RawLobes':'Lobes']='肺叶 · 修订定量';names.LAA='LAA · 修订定量'}
 const spec=result.qc?.insp?.lobeModel
 if(spec){
  const k=result.boundary?'RawLobes':'Lobes'
  names[k]=spec.label+(edit?' · 修订定量':' · 主定量')
  names.ReferenceLobes=spec.referenceLabel+' · 参照'
 }
 q('modelBoundary').hidden=!result.modelBoundary
 q('boundaryView').textContent=result.modelBoundary?'平滑对照':'逐层边界'
 q('boundaryMetrics').textContent=result.modelBoundary?'平滑差异':'参数差异'
 q('mapQ').replaceChildren(...Object.keys(result.pics||{}).map(k=>new Option(names[k]||k,k)))
 q('editContour').hidden=!(result.stack&&result.editor&&lastRequest&&!lastRequest.case)
 q('boundaryView').hidden=q('boundaryMetrics').hidden=!result.boundary
 q('maskReview').hidden=q('editContour').hidden&&!(result.boundary&&result.stack)
 q('maskBasis').classList.remove('warn')
 q('maskBasis').textContent=edit?'已修订 '+edit.slices.length+' 层':'自动分割'
 if(result.boundary){
  const diff=result.boundary.deltaPP
  q('maskBasis').textContent=(edit?'修订 '+edit.slices.length+' 层 · ':'')+'平滑 ΔLAA '+(diff>0?'+':'')+diff.toFixed(4)+' 个百分点'
  q('maskBasis').classList.toggle('warn',Math.abs(diff)>.1)
 }
 if(spec){
  q('maskBasis').textContent=spec.label+' · '+q('maskBasis').textContent
  if(result.modelBoundary){
   const d=result.modelBoundary.deltaPP
   q('maskBasis').textContent=spec.label+(edit?' 已修订':' 主定量')+' · 参照 ΔLAA '+(d>0?'+':'')+d.toFixed(4)+' pp'
   q('maskBasis').classList.toggle('warn',Math.abs(d)>.1)
  }
 }
 layer=result.pics?.Lobes?'Lobes':'LAA';q('mapQ').value=layer;q('branches').disabled=!result.branches?.length;q('exportQ').disabled=q('merge').disabled=!keys.length
 preview();table()
}
q('areaQ').onchange=q('findQ').oninput=q('measured').onchange=table
q('mapQ').onchange=e=>{layer=e.target.value;preview()}
q('planeQ').onchange=e=>{plane=e.target.selectedIndex;preview()}
function reset(){result={};extras={};observed={};q('cases').value='';show();note('输入已更新，请重新计算')}
function syncPicks(){
 for(const [k,t] of Object.entries(folders)){
  const b=q('pick'+k);b.textContent=t+' '+(params[k]?'✓':'＋');b.title=params[k]||''
 }
 q('paired').checked=false;controls()
}
const router=routes((p,profile)=>{
 params=p||{}
 reset()
 if(p){
  if(p.workflow==='spectral'&&q('qcPolicy').value==='bands')q('qcPolicy').value='audit'
  q('qcProfile').value=profile
  q('autoQ').checked=true
  q('qcMode').value=(profile==='standard'&&!p.exp&&p.workflow!=='contrast')?'mapped':'compare'
  q('qcMode').dispatchEvent(new Event('input'))
 }
 syncPicks()
},note)
function clearInputs(){
 lastImport=null;params={};router.clear();reset();syncPicks()
}
function toggleSpacing(){
 const on=q('spacingQC').checked
 q('spacingState').textContent=on?'开启':'关闭 · 强制计算'
 q('forceHint').hidden=on
 q('spacingBox').classList.toggle('override',!on)
}
q('spacingQC').onchange=()=>{
 toggleSpacing()
 if(lastImport&&!busy)discover(lastImport.folder,lastImport.uid)
}
function importReview(c,folder){
 const diag=c.diagnostics||{excluded:c.excluded,unread:c.unread,overrides:c.overrides}
 const review=()=>{
  const force=uid=>{
   if(busy)return
   q('spacingQC').checked=false
   toggleSpacing()
   q('qcPanel').close()
   discover(folder,uid,true)
  }
  openQC({diag,folder,force:q('spacingQC').checked?force:null},c.importError?.split('\n')[0])
 }
 const view=q('gapView')
 view.hidden=!(diag.excluded?.length||diag.unread||diag.overrides?.length)
 view.textContent=c.importError?'复核未通过序列':diag.overrides?.length?'查看层距异常 · '+diag.overrides.length+' 组':'导入明细 · 排除 '+diag.excluded.length+' 组'+(diag.unread?' · 未读 '+diag.unread+' 文件':'')
 view.onclick=()=>{if(!busy)review()}
 if(c.importError){
  note('未通过导入质控 · 请核对原片')
  review()
 }
}
async function discover(folder,uid='',start=false){
 if(!folder||busy)return
 clearInputs()
 lastImport={folder,uid}
 busy=true
 for(let i=0;i<4;i++)q('bound'+i).value=''
 document.querySelector('#qct aside').scrollTop=0
 q('routeInfo').textContent='扫描 DICOM 序列中…'
 q('runQ').textContent='停止识别'
 q('cases').disabled=q('variant').disabled=true
 let c
 try{c=await execute({discover:true,insp:folder,uid,forceSpacing:!q('spacingQC').checked})}
 catch(e){router.clear();if(e.message==='已停止处理')note(e.message);else{note('导入未完成');openQC({},e.message)}}
 finally{busy=false;q('runQ').textContent='开始计算';q('cases').disabled=q('variant').disabled=false}
 if(!c||pendingAtlas)return
 if(c.importError)return importReview(c,folder)
 if(uid){c.recommended='single';c.studies=1}
 router.load(c)
 importReview(c,folder)
 document.querySelector('#qct aside').scrollTop=0
 if(start&&!c.needsReview)await run({...params,auto:true})
 else if(c.needsReview)note('已识别 '+c.studies+' 次检查 · 请核对左侧模式和序列后开始计算')
}
for(const k in folders){
 q('pick'+k).onclick=async()=>{
  if(busy)return
  if(k==='exp'&&(!params.insp||params.other))return note('先在单期模式选择吸气序列，再添加呼气目录')
  const v=await api.file(k==='vessel'?'gz':'dir')
  if(!v||busy)return
  if(k==='insp')return discover(v)
  if(k==='exp'){
   busy=true
   let c
   try{c=await execute({discover:true,insp:v})}catch(e){openQC({},e.message);return}finally{busy=false}
   if(c.importError)return openQC({diag:c.diagnostics,folder:v},c.importError.split('\n')[0])
   const ex=c.plans.single.filter(x=>x.first.info.phase==='exp'&&!x.first.info.contrastRisk&&!x.first.info.spectralRisk)
   if(ex.length!==1)return openQC({},'呼气标记缺失、存在增强或候选不唯一，已停止配对。请选择独立呼气序列目录。')
   const a=await inspectRespiratory(params,ex[0].first)
   if(!a)return
   params=a
   router.manual(a.firstLabel,ex[0].first.info.label)
  }else params[k]=v
  reset();syncPicks()
 }
 q('clear'+k).onclick=()=>{
  if(busy)return
  if(k==='exp'&&params.insp)return discover(params.insp,params.uid)
  if(k==='insp')return clearInputs()
  delete params[k];reset();syncPicks()
 }
}
async function inspectRespiratory(current,ex){
 const p={insp:current.insp,uid:current.uid,stamp:current.stamp,workflow:'respiratory',exp:ex.folder,expUid:ex.uid,expStamp:ex.info.source?.stamp}
 busy=true
 try{
  const r=await execute({...p,auto:true,profile:'native',mode:'native',preflightOnly:true})
  return {...p,firstLabel:r.qc.insp.series.label}
 }catch(e){openQC({},e.message);return null}finally{busy=false}
}
function syncAtlas(){
 const atlas=window.lungAtlas
 if(!atlas)return
 const el=q('atlasPath')
 el.textContent=(atlas.cases.length+' 个候选序列 · ')+atlas.root
 el.title=atlas.root
 pendingAtlas=!!(atlas.root&&(atlas.cases.length||atlasRoot&&atlasRoot!==atlas.root))
 atlasRoot=atlas.root
 flushAtlas()
}
function flushAtlas(){
 if(!pendingAtlas||busy||q('qct').hidden||q('qct').querySelector('dialog[open]'))return
 pendingAtlas=false
 if(!window.lungAtlas.cases.length){
  clearInputs()
  q('routeInfo').textContent='新目录中未发现 CT 序列'
  return
 }
 discover(window.lungAtlas.root)
}
window.addEventListener('atlas-directory',syncAtlas)
q('station').addEventListener('change',flushAtlas)
for(const d of q('qct').querySelectorAll('dialog'))d.addEventListener('close',()=>setTimeout(flushAtlas,0))
q('scanNow').onclick=async()=>{if(!busy)await discover(window.lungAtlas?.cases.length?window.lungAtlas.root:await api.file('dir'),'',true)}
const pickAtlas=atlasPicker(discover,note)
q('atlasBrowse').onclick=pickAtlas
q('take').onclick=()=>{if(!busy)return window.atlasFolder?discover(window.lungAtlas?.root||window.atlasFolder,window.atlasUid):pickAtlas()}
q('compareView').onclick=()=>compare(result,areas,fields,val)

async function run(p){
 if(busy)return
 busy=true;result={};extras={};observed={};show();note('正在处理 · 请等待逐层质控与计算完成')
 q('variant').disabled=q('cases').disabled=q('qcOnly').disabled=true;q('runQ').textContent='停止计算'
 document.querySelectorAll('#qct aside input,#qct aside select').forEach(b=>b.disabled=true)
 try{const input={...p,...options(),forceSpacing:!q('spacingQC').checked,device:q('deviceQ').value,meshLevel:Number(q('mesh').value)}
 result=await execute(input);lastRequest=input;source=result.note;note(source+(result.batch||result.pics?.Tree?' · Pi10 取样与旧版不同':''));show();if(p.preflightOnly)openQC(result);else if(result.qc?.other)compare(result,areas,fields,val)}catch(e){if(e.message==='已停止处理')note(e.message);else{note('未完成 · 请核对输入');openQC({},e.message)}}
 finally{busy=false;q('variant').disabled=q('cases').disabled=q('qcOnly').disabled=false;q('runQ').textContent='开始计算';document.querySelectorAll('#qct aside input,#qct aside select').forEach(b=>b.disabled=false);controls()}
}
q('cases').onchange=q('variant').onchange=()=>q('cases').value?run({case:q('cases').value,variant:q('variant').value}):reset()
for(let i=0;i<4;i++)q('bound'+i).oninput=reset
q('qcOnly').onclick=async()=>{
 if(busy)return
 if(!params.insp){
    if(q('seriesPlan').options.length)return note('请先在左侧选择检查和序列')
    const folder=await api.file('dir')
    if(!folder)return
    await discover(folder);if(!params.insp)return
 }
 q('cases').value=''
 const [start,end,center,radius]=[0,1,2,3].map(i=>q('bound'+i).value)
 await run({...params,auto:q('autoQ').checked,preflightOnly:true,start,end,center,radius})
}
q('runQ').onclick=()=>{
 if(busy)return api.stop()
 if(!params.insp)return note('请导入检查并选择序列')
 if(params.exp&&!q('paired').checked)return note('请先核实吸气和呼气相')
 q('cases').value=''
 const [start,end,center,radius]=[0,1,2,3].map(i=>q('bound'+i).value)
 run({...params,auto:q('autoQ').checked,start,end,center,radius})
}
template(areas,fields,groups,measure,origin,regions=>({...(result.qc?.insp?.override?{forcedQC:result.qc.insp.override}:{}),variant:q('cases').value?q('variant').value:'',case:q('cases').value,observations:{whole_lung:{vesselCSA:null,plugs:null,airwayDiameters:null,lungML:null,branchIDs:null,baPairs:null,vascularPaths:null,airwayPaths:null,tapers:null,tiers:null,transitions:null,unitML:null,repeat:null,segmentation:null,spirometry:null}},regions}))
q('merge').onclick=async()=>{
 try{
 const file=await api.file('json');if(!file)return
 const o=JSON.parse(file.replace(/^\uFEFF/,'')),items={}
 if(o.variant&&o.variant!==q('variant').value)throw Error('存档方案不一致')
 if(o.case!==q('cases').value)throw Error('存档编号不一致')
 let count=0
 for(const [r,values] of Object.entries(o.regions)){
 items[r]={}
 for(const [k,v] of Object.entries(values)){
 if(v===null)continue
 if(!Object.hasOwn(data(),r)||!fields.some(x=>x[0]===k)||!Number.isFinite(v)||data()[r][k]!=null)throw Error('未知区域、非数值或与测量冲突 '+r+' / '+k)
 items[r][k]=v;count++
 }}
 const computed={}
 for(const [r,obs] of Object.entries(o.observations||{})){
 if(!Object.hasOwn(data(),r))throw Error('无该区域 '+r)
 computed[r]=reduceObservations(obs)
 for(const k of Object.keys(computed[r])){
 if(items[r]?.[k]!=null||data()[r][k]!=null)throw Error('值冲突 '+k)
 count++
 }}
 if(count&&confirm('请核对当前病例与文件一致。载入 '+count+' 项并替换上次外部数据？')){extras=items;observed=computed;table();note(source+' · 外部 '+count+' 项')}
 }catch(e){note(e.message)}
}
const csv=rows=>{
 const risk=result.qc?.insp?.override
 if(risk)rows=rows.map((r,i)=>[...r,...(i?['强制计算',risk.issues.length,risk.median,'仅实有切片 · 坐标和定量为估算']:['质控状态','异常间隔数','采用层距 mm','估算说明'])])
 return api.save(rows.map(row=>row.map(x=>'"'+String(x??'').replaceAll('"','""')+'"').join(',')).join('\r\n'),'csv')
}
const openContours=initContours(q('contourDialog'),async(correction,z)=>{
 if(busy)throw Error('已有任务运行中')
 busy=true
 try{
  const next=await execute({...lastRequest,correction})
  result=next;source=result.note
  plane=0;q('planeQ').selectedIndex=0
  q('blendQ').value='mix'
  show()
  position[0]=z
  layer=result.pics.RawLobes?'RawLobes':'Lobes'
  q('mapQ').value=layer;preview()
  note(source+(Object.keys(extras).length?' · 已保留外部数据，请核对':''))
 }finally{busy=false}
})
function editAt(z){if(!busy&&result.editor)openContours(result,z)}
q('editContour').onclick=()=>editAt(position[0])
const openBoundary=initBoundary(q('boundaryDialog'),areas,csv,editAt)
q('modelBoundary').onclick=()=>openBoundary(result,true,position[0]+1,true)
q('boundaryView').onclick=()=>openBoundary(result,true,position[0]+1)
q('boundaryMetrics').onclick=()=>openBoundary(result,false,position[0]+1)
q('exportQ').onclick=()=>csv(resultRows(result,source,measure,origin))
q('branches').onclick=()=>csv(branchRows(result))
show()
syncAtlas()
