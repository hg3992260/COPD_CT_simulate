// Measurements from externally reviewed observations; no image inference.
export function reduceObservations(o){
 const d={}
 const mean=v=>v.reduce((a,b)=>a+b,0)/v.length
 const variance=v=>{const m=mean(v);return v.reduce((s,x)=>s+(x-m)**2,0)/(v.length-1)}
 function list(v,min=1){if(!Array.isArray(v)||v.length<min)throw Error('观测数据不足');return v}
 function num(x){if(!Number.isFinite(x))throw Error('仅接受有限数值');return x}
 function positive(x){if(num(x)<=0)throw Error('需要正值');return x}
 function pairs(v){return list(v).map(x=>{if(!Array.isArray(x)||x.length!==2)throw Error('请提供数值对');return x.map(num)})}
 if(o.vesselCSA){
  const a=list(o.vesselCSA).map(positive)
  d.TVC=a.length; d.VC5=a.filter(v=>v<=5).length;d.VC10=a.filter(v=>v<=10).length
 }
 if(o.plugs){
  const p=list(o.plugs)
  if(p.some(x=>!x.segment||!x.lobe))throw Error('黏液栓需有肺叶和肺段')
  d.PlugCount=p.length;d.MPS=d.PlugSegments=new Set(p.map(x=>x.lobe+'|'+x.segment)).size
  d.PlugLobes=new Set(p.map(x=>x.lobe)).size
  for(const [k,f] of [['PlugVol','ml'],['PlugLength','mm'],['PlugDensity','hu']]){
    if(p.every(x=>x[f]!=null))d[k]=mean(p.map(x=>num(x[f])))*(f==='hu'?1:p.length)
  }
 }
 if(o.airwayDiameters&&o.lungML){
   d.Dysanapsis=Math.exp(mean(list(o.airwayDiameters).map(x=>Math.log(positive(x)))))/Math.cbrt(positive(o.lungML)*1000)
 }
 if(o.branchIDs)d.TAC=new Set(list(o.branchIDs).map(positive)).size
 if(o.baPairs)d.BA=mean(pairs(o.baPairs).map(([b,a])=>positive(b)/positive(a)))
 for(const [k,f] of [['VT','vascularPaths'],['Tortuosity','airwayPaths']]){
   if(o[f])d[k]=mean(pairs(o[f]).map(([s,c])=>{if(s<c)throw Error('路径短于弦长');return s/positive(c)}))
 }
 if(o.tapers)d.Tapering=100*mean(pairs(o.tapers).map(([a,b])=>1-positive(b)/positive(a)))
 if(o.tiers){
  const a=list(o.tiers).map(num)
  if(a.some(x=>![0,1,2,3].includes(x)))throw Error('ePRM 等级应为 0–3')
  for(let i=0;i<4;i++)d['Tier'+i]=100*a.filter(x=>x===i).length/a.length
  d.MeanTier=mean(a);d.TierSD=Math.sqrt(mean(a.map(x=>(x-d.MeanTier)**2)))
 }
 if(o.transitions){
  const a=pairs(o.transitions)
  if(a.some(row=>row.some(x=>![0,1,2,3].includes(x))))throw Error('等级配对错误')
  for(let i=0;i<4;i++){
   const b=a.filter(x=>x[0]===i)
   if(b.length)for(let j=0;j<4;j++) d['Transition'+i+j]=100*b.filter(x=>x[1]===j).length/b.length
  }
  if(o.unitML){d.Progress=positive(o.unitML)*a.filter(([x,y])=>x<y).length;d.Recovery=o.unitML*a.filter(([x,y])=>x>y).length}
 }
 if(o.repeat){
  const a=pairs(list(o.repeat,3)),n=a.length
  const x=a.map(r=>r[0]),y=a.map(r=>r[1]),diff=a.map(([i,j])=>j-i),avg=a.map(([i,j])=>(i+j)/2)
  const m=mean(avg),sd=Math.sqrt(variance(diff)),r=2*variance(avg),c=n*(mean(x)-mean(y))**2/2,e=sd*sd/2
  d.Bias=mean(diff);d.LoAlo=d.Bias-1.96*sd;d.LoAhi=d.Bias+1.96*sd
  d.RC=1.96*sd
  if(m>0)d.CV=100*Math.sqrt(e)/m
  const den=r+e+2*(c-e)/n
  if(den)d.ICC=(r-e)/den
 }
 if(o.segmentation){
  const {a,b,intersection,changed,total}=o.segmentation
  if(num(intersection)<0||intersection>Math.min(num(a),num(b))||num(changed)<0||changed>positive(total))throw Error('掩膜统计量不合法')
  d.Dice=2*intersection/positive(a+b);d.Flip=100*changed/total
 }
 if(o.spirometry){
   const [first,last,years]=o.spirometry
   d.FEVdecline=(num(first)-num(last))*1000/positive(years)
 }
 return d
}
