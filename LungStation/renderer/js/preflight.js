const get=id=>document.getElementById(id)
export const settings=`
<h4>计算前质控</h4>
<div id="protocol">
<select id="qcProfile" aria-label="空间网格">
<option value="standard">1 mm · 448 × 448 × 416</option>
<option value="fine">0.85 × 0.85 × 1 · 512² × 416</option>
<option value="wide">1 mm · 512 × 512 × 512</option>
<option value="native">原始网格 · 仅质控</option>
</select>
<select id="qcMode" aria-label="定量网格">
<option value="mapped">标准肺叶回映 · 原始 HU</option>
<option value="compare">原始主分析 ＋ 标准对照</option>
<option value="normalized">标准网格全流程</option>
</select>
<select id="qcPolicy" aria-label="重建核处理">
<option value="audit">核名核验 · 保留原始核</option>
<option value="strict">严格匹配设备与核名</option>
<option value="bands">频带抑制 · 实验性</option>
</select>
<input id="qcExpected" hidden placeholder="厂商 / 机型 / 核名" aria-label="指定核名">
<div id="lobeOptions">
 <strong>肺叶分割模型</strong>
 <select id="lobeMode" aria-label="肺叶分割模型">
  <option value="fast">3 mm · 快速（默认）</option>
  <option value="fine">1.5 mm · 精细</option>
  <option value="dual">双模型对照</option>
 </select>
 <select id="lobePrimary" aria-label="主定量与修订模型" hidden>
  <option value="fast">主 3 mm / 参照 1.5 mm</option>
  <option value="fine">主 1.5 mm / 参照 3 mm</option>
 </select>
 <div id="lobeHint"></div>
</div>
<label><input type="checkbox" id="refineQ" checked> 平滑显示与边界对比 2×</label>
<div id="qcHint"></div>
<x-button id="qcOnly">仅做质控</x-button>
</div>`
export const panel=`<dialog id="qcPanel"><div class="qcTop"><strong>计算前质控与标准化</strong><x-button id="qcCsv">导出表格</x-button><x-button id="qcSave">导出 JSON</x-button><x-button id="qcDismiss">关闭</x-button></div><div id="qcBody"></div></dialog>`
export function options(){
 const profile=get('qcProfile').value
 return {profile,lobeMode:get('lobeMode').value,lobePrimary:get('lobePrimary').value,refineLobes:get('refineQ').checked,mode:profile==='native'?'native':get('qcMode').value,policy:get('qcPolicy').value,expected:get('qcExpected').value.trim()}
}
export function initQC(reset,current,hasExp){
 let preferred='mapped'
 function sync(){
  const {profile,policy}=options()
  const lobes=get('lobeMode').value
  get('lobeOptions').hidden=!get('autoQ').checked
  get('lobePrimary').hidden=lobes!=='dual'
  get('lobeHint').textContent=lobes==='dual'?'仅修订主定量轮廓，参照模型保持原始预测。差值为参照减主定量。':lobes==='fine'?'采用 1.5 mm 器官模型，推理用时和显存需求较高。':'模型间距独立于 CT 分析网格。'
  get('refineQ').disabled=!get('autoQ').checked
  const allow=profile==='standard'&&policy!=='bands'&&get('autoQ').checked&&!hasExp()
  const sel=get('qcMode')
  sel.querySelector('[value=mapped]').disabled=!allow
  sel.querySelector('[value=normalized]').disabled=!get('autoQ').checked
  sel.value=sel.querySelector('[value='+preferred+']').disabled?'compare':preferred
  const mode=options().mode
  get('qcMode').hidden=profile==='native'
  get('qcExpected').hidden=policy!=='strict'
  get('qcPolicy').querySelector('[value=bands]').disabled=profile!=='standard'
  if(profile!=='standard'&&policy==='bands') get('qcPolicy').value='audit'
  get('qcHint').textContent=mode==='mapped'?'单期 · 肺叶回映，气道与血管在原始网格测量':(mode==='normalized'?'注意：阈值与分支测量会变化。':'')+(get('qcPolicy').value==='bands'?'JNDX 六例参考 · 仅衰减高频':'原始层厚保留在报告中')
 }
 sync()
 for(const el of document.querySelectorAll('#protocol select,#protocol input')){
   el.addEventListener('input',()=>{if(el.id==='qcMode')preferred=el.value;sync();reset()})
 }
 get('qcDismiss').onclick=()=>get('qcPanel').close()
 get('qcSave').onclick=()=>window.lung.save(JSON.stringify(current().qc,null,2),'json')
 get('qcView').onclick=()=>openQC(current())
 return sync
}
const value=x=>typeof x==='number'?Number(x.toFixed(4)).toString():x||'未记录'
const xyz=a=>a?.map(value).join(' × ')||'未记录'
function add(parent,tag,text,cls=''){
 const el=document.createElement(tag);el.textContent=text;el.className=cls;parent.appendChild(el);return el
}
export function openQC(res,error){
 const b=get('qcBody');b.replaceChildren()
 get('qcCsv').disabled=get('qcSave').disabled=!res.qc
 get('qcCsv').onclick=()=>{
  const csv=[['序列','项目','记录']]
  let phase=''
  for(const el of b.querySelectorAll('h3,.qcGrid span,.qcWarn,table tr')){
   if(el.matches('h3'))phase=el.firstChild.textContent
   else if(el.matches('span'))csv.push([phase,el.textContent,el.nextSibling.textContent])
   else if(el.matches('tr'))csv.push([phase,...Array.from(el.children,c=>c.textContent)])
   else csv.push([phase,'复核',el.textContent])
  }
  window.lung.save(csv.map(r=>r.map(x=>'"'+String(x).replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"').join(',')).join('\r\n'),'csv')
 }
 if(res.qc){
  const all=Object.values(res.qc)
  const n=all.reduce((v,r)=>v+(r.warnings?.length||0),0)
  add(b,'p',(res.data?'已有定量结果':'计算前检查')+'　·　'+all.length+' 个序列　·　'+n+' 项需复核　'+(res.note||''),'qcSummary')
 }
 if(error)add(b,'p',error,'qcWarn')
 for(const [phase,q] of Object.entries(res.qc||{})){
   const h=add(b,'h3',phase==='insp'?'主序列':phase==='other'?'对照序列':'呼气')
   const warnings=q.warnings||[]
   add(h,'small',warnings.length?'需复核 · '+warnings.length+' 项':'未记录警告')
   if(warnings.length)add(b,'p',warnings.join('　·　'),'qcWarn')
   const box=add(b,'div','','qcGrid')
   function pair(k,v){add(box,'span',k);add(box,'div',v)}
   if(q.series){if(q.series.secondaryAxial)pair('ImageType (0008,0008)','ORIGINAL / SECONDARY / AXIAL · 已通过逐层质控');pair('期相与重建',q.series.label);pair('识别依据',q.series.evidence?.join(' / ')||'未发现明确增强或呼吸标记')}
   if(q.lobeModel){
    const spec=q.lobeModel
    pair('肺叶模型',spec.label+' · Dataset'+spec.model+(spec.reference&&phase!=='exp'?' 主定量 / '+spec.referenceLabel+' 参照':''))
    if(q.modelComparison)pair('参照减主定量','全肺 Dice '+value(q.modelComparison.dice)+' · ΔLAA '+value(q.modelComparison.deltaPP)+' 个百分点 · ΔTLV '+value(q.modelComparison.deltaML)+' mL')
   }
   pair('扫描设备',q.scanner)
   pair('重建核 / 算法',value(q.kernel)+' / '+value(q.algorithm))
   pair('输入矩阵',xyz(q.inputSize))
   pair('原始采样间距',xyz(q.inputSpacing)+' mm')
   pair('原始层厚',q.thickness?value(q.thickness)+' mm':'缺失')
   pair('层距最大偏差',value(q.maxStepDeviation)+' mm')
   pair('HU 变换','× '+q.slope+' + ('+q.intercept+')　范围 '+(q.huRange?.join(' 至 ')||'未记录'))
   pair('目标网格',xyz(q.outputSize)+'　·　'+xyz(q.outputSpacing)+' mm')
   pair('主分析',q.mode==='normalized'?'标准化体数据':'原始 HU')
   if(q.labelAudit){
    const a=q.labelAudit
    pair('肺叶自动分割','1 mm 标准肺叶回映 · 原始气道与血管')
    pair(q.lobeModel?.primary==='fine'?'全肺 LAA 原生 3 mm → 回映 1.5 mm':'全肺 LAA 原始 → 回映',value(a.nativeLAA)+'% → '+value(a.mappedLAA)+'%　差 '+value(a.delta_pp)+' 个百分点')
    pair('全肺 / 五叶 Dice',value(a.lungDice)+' / '+a.lobeDice.map(value).join('　'))
   }
   if(q.analysisSlices)pair('分析层段',q.analysisSlices.join(' – '))
   if(q.manualContour){
    const m=q.manualContour
    pair('定量掩膜','手工修订 · '+m.voxels+' 体素 · 层号 '+m.slices.join('、'))
    pair('分析段 LAA 自动 → 修订',value(m.baselineLAA)+'% → '+value(m.editedLAA)+'%　差 '+value(m.deltaPP)+' 个百分点')
    pair('分析段肺容积变化',value(m.deltaML)+' mL')
   }
   if(q.quantificationMask==='original')pair('定量掩膜','原始分割 · 平滑仅供显示和差异分析')
   if(phase==='insp'&&res.boundary)pair('分析范围 ΔLAA',value(res.boundary.deltaPP)+' 个百分点 · 平滑减定量')
   if(q.refinement){
    const a=q.refinement
    pair('肺叶边界','三轴 2× 上采样 · 每体素 8 点 · 调整 '+a.changed+' 个体素')
    pair('全肺 LAA 定量 → 平滑',value(a.nativeLAA)+'% → '+value(a.mappedLAA)+'%　差 '+value(a.delta_pp)+' 个百分点')
    pair('全肺容积变化',value(a.deltaML)+' mL')
    pair('五叶前后 Dice',a.lobeDice.map(value).join(' / ')+'　仅表示一致性')
   }
   if(q.mesh)pair('B 样条网格',xyz(q.mesh))
   if(q.volumeChange){
    const v=q.volumeChange
    pair('吸气 >−950 且呼气 <−856',value(v.mismatchML)+' mL · 有效配准区')
    pair('呼气 −950 至 −856',value(v.trappedML)+' mL · 含端点')
    pair('容积变化 P5 / P95',value(v.p5)+'% / '+value(v.p95)+'%')
    pair('V <95% / V >105%',value(v.below95)+'% / '+value(v.above105)+'%')
   }
   pair('核处理',({strict:'严格匹配',bands:'实验性频带抑制',audit:'记录核名'})[q.kernelPolicy])
   if(q.validFraction!=null)pair('原始覆盖 / 目标网格',value(q.validFraction*100)+'% · 填充排除')
   if(q.bandGains)pair(q.corrected?'实验频带增益':'频带增益',q.bandGains.map(value).join(' / '))

   const c=q.comparison?.whole_lung
   if(c){
    add(b,'h4','同一分割范围的敏感性对照 · 全肺或所选层段')
    const t=add(b,'table','')
    const rows=[['指标','原始 HU','标准网格','差值']]
    for(const k of ['TLV','LAA','PD15','MLD']){
     rows.push([{TLV:'容积 mL',LAA:'LAA−950 %',PD15:'PD15 HU',MLD:'MLD HU'}[k],c.native[k],c.processed[k],c.processed[k]-c.native[k]])
    }
    if(q.corrected)rows.push(['实验频带 LAA %',c.native.LAA,q.corrected.LAA,q.corrected.LAA-c.native.LAA])
    if(Object.keys(q.comparison).length>1){
     rows.push(['分区 LAA %','原始 HU','标准网格','差值 / 百分点'])
     const names={left_lung:'左肺',right_lung:'右肺',left_upper_lobe:'左上叶',left_lower_lobe:'左下叶',right_upper_lobe:'右上叶',right_middle_lobe:'右中叶',right_lower_lobe:'右下叶'}
     for(const [k,d] of Object.entries(q.comparison))if(names[k])rows.push([names[k],d.native.LAA,d.processed.LAA,d.processed.LAA-d.native.LAA])
    }
    for(const [i,row] of rows.entries()){const r=add(t,'tr','');for(const cell of row)add(r,i?'td':'th',value(cell))}
   }
 }
 if(res.qc&&!res.data)add(b,'p','仅完成数据与目标网格检查。尚未运行重采样、频带处理或分割。')
 get('qcPanel').showModal()
}
