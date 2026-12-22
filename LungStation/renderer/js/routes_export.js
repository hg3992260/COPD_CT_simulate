import {fields} from './metrics.js'
export function resultRows(result,source,measure,origin){
 const rows=[['source','region','group','key','name','value','unit','origin','analysis','grid','kernel_policy','warnings','workflow','primary','comparison','comparison_value','delta','comparison_warnings','expiration','quantification_mask','lobe_mode','lobe_dataset','lobe_reference','lobe_reference_value','lobe_reference_minus_primary']]
 const a=result.qc?.insp,b=result.qc?.other
 for(const r of new Set([...Object.keys(result.data||{}),...Object.keys(result.comparisonData||{})])){
  const x=measure(r),y=result.comparisonData?.[r]||{}
  const reference=result.modelBoundary?.data?.[r]||{},primary=result.data?.[r]||{},spec=a?.lobeModel
  for(const [k,t,u,g] of fields){
   const diff=Number.isFinite(y[k])&&Number.isFinite(x[k])?y[k]-x[k]:null
   rows.push([source,r,g,k,t,x[k],u,origin(r,k),a?.mode,a?.profile,a?.kernelPolicy,a?.warnings?.join(' / '),result.workflow,a?.series?.label,b?.series?.label,y[k],diff,b?.warnings?.join(' / '),result.qc?.exp?.series?.label,a?.quantificationMask,
   spec?.mode,spec?.model,spec?.referenceLabel,reference[k],Number.isFinite(reference[k])&&Number.isFinite(primary[k])?reference[k]-primary[k]:null])
  }
 }
 return rows
}
export function branchRows(result){
 const keys=Object.keys(result.branches[0])
 return [['series',...keys],...['insp','other'].flatMap((s,i)=>(i?result.comparisonBranches||[]:result.branches).map(r=>[result.qc?.[s]?.series?.label||s,...keys.map(k=>r[k])]))]
}
