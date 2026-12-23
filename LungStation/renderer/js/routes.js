const q=id=>document.getElementById(id)
const modes={single:'单期肺 CT',respiratory:'吸呼双期',spectral:'能谱对照',contrast:'增强多期'}
const hints={single:'独立定量 · 无呼吸配准',respiratory:'吸气固定 · 呼气移动',spectral:'共用肺掩膜 · 原始 HU',contrast:'各期独立分割 · 无呼吸配准'}
export const routeUI='<div id="routeUI"><select id="workflow" aria-label="分析模式"></select><select id="seriesPlan" aria-label="序列或对照组合" hidden></select><div id="routeInfo" role="status"></div><x-button id="gapView" hidden>查看导入质控明细</x-button><details id="excludedCT" hidden><summary></summary><div></div></details><x-button id="compareView" hidden>查看分区对照</x-button></div>'
export const comparisonPanel='<dialog id="comparePanel"><div class="qcTop"><strong id="compareTitle"></strong><x-button id="compareClose">关闭</x-button></div><div id="compareBody"></div></dialog>'
const label=x=>x.info.label
export function routes(update,notice){
 const select=q('workflow'),plan=q('seriesPlan')
 let catalog=null
 function clear(){
  catalog=null
  q('gapView').hidden=true
  q('excludedCT').hidden=true
  q('excludedCT').open=false
  select.replaceChildren(new Option('自动识别期相与重建',''))
  for(const [k,v] of Object.entries(modes)){const o=new Option(v,k);o.disabled=true;select.add(o)}
  plan.hidden=true;plan.replaceChildren()
  q('routeInfo').textContent='导入检查后列出可用模式'
 }
 function apply(){
  const m=select.value
  const pair=catalog?.plans[m]?.[Number(plan.value)]
  if(!pair||plan.value===''){update(null);q('routeInfo').textContent='选择检查和序列组合';return}
  const a=pair.first,b=pair.second
  const lines=[hints[m],label(a)]
  if(b)lines.push('↳ '+label(b))
  const evidence=[...new Set([...(a.info.evidence||[]),...(b?.info.evidence||[])])]
  if(evidence.length)lines.push(evidence.join(' / '))
  if(pair.profile!=='standard')lines.push(pair.profile==='wide'?'已切换 512³ 宽视野':'超出目标视野 · 保留原图')
  q('routeInfo').textContent=lines.join('\n')
  q('routeInfo').classList.toggle('risk',!!(a.info.forced||a.info.contrastRisk||a.info.secondaryAxial||b?.info.secondaryAxial))
  const p={workflow:m,insp:a.folder,uid:a.uid,stamp:a.info.source?.stamp}
  if(b){const k=m==='respiratory'?'exp':'other';p[k]=b.folder;p[k+'Uid']=b.uid;p[k+'Stamp']=b.info.source?.stamp}
  update(p,pair.profile)
  notice(modes[m]+' · '+lines.join('　'))
 }
 function choose(){
  const items=catalog.plans[select.value]
  plan.replaceChildren()
  if(catalog.studies>1)plan.add(new Option('请选择检查和组合',''))
  items.forEach(({first:a,second:b,study},i)=>{
   const prefix=catalog.studies>1?'检查 '+study+' · ':''
   const text=prefix+(b?'#'+a.info.number+' → #'+b.info.number+' · '+a.info.phaseLabel+' · '+a.info.reconLabel:label(a))
   plan.add(new Option(text,String(i)))
  })
  plan.hidden=plan.options.length<=1
  apply()
 }
 select.onchange=()=>{if(catalog)choose()};plan.onchange=apply
 clear()
 return {clear,load(c){
   clear();catalog=c
   if(c.excluded?.length){
    const box=q('excludedCT')
    box.hidden=false
    box.querySelector('summary').textContent='未纳入 '+c.excluded.length+' 组 · 查看原因'
    box.querySelector('div').textContent=c.excluded.map(e=>e.detail||e.reason).join('\n')
   }
   for(const o of [...select.options]){
     const n=c.plans[o.value]?.length
     o.disabled=!n
     if(n)o.textContent=modes[o.value]+' · '+n+' 组'
   }
   select.value=c.recommended
   choose()
 },manual(a,b){
   clear();select.replaceChildren(new Option(modes.respiratory,'respiratory'))
   q('routeInfo').textContent='分目录吸呼配对 · 待后端复核\n'+a+'\n'+b
 }}
}
export function compare(result,areas,fields,val){
 const body=q('compareBody')
 body.replaceChildren()
 const add=(parent,tag,t)=>{const e=document.createElement(tag);e.textContent=t;parent.appendChild(e);return e}
 q('compareTitle').textContent=modes[result.workflow]+' · '+hints[result.workflow]
 add(body,'p','主序列　'+result.qc.insp.series.label)
 add(body,'p','对照序列　'+result.qc.other.series.label)
 add(body,'p',result.workflow==='spectral'?'相同空间肺掩膜。主视图显示主序列，差值为对照减主序列。':'按各期分割区域汇总。主视图显示主序列，差值为对照减主序列，不代表呼吸变化。')
 const table=add(body,'table',''),row=add(table,'tr','')
 for(const k of ['区域','指标','单位','主序列','对照','差值'])add(row,'th',k)
 const map=new Map(fields.map(x=>[x[0],x]))
 for(const region of new Set([...Object.keys(result.data),...Object.keys(result.comparisonData)])){
  const a=result.data[region]||{},b=result.comparisonData[region]||{}
  for(const k of Object.keys(b)){
   const f=map.get(k),r=add(table,'tr','')
   for(const v of [areas[region],k+' '+(f?.[1]||''),f?.[2]||'',val(a[k]),val(b[k]),val(b[k]-a[k])])add(r,'td',v)
  }
 }
 q('compareClose').onclick=()=>q('comparePanel').close()
 q('comparePanel').showModal()
}
