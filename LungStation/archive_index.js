const fs=require('node:fs/promises'),path=require('node:path')
async function archiveIndex(root){
 const rows=await Promise.all(Array.from({length:6},async(_,n)=>{
  const id='CASE_0'+(n+1),row={id}
  for(const [mode,folder] of Object.entries({native:['JNDX',id],normalized:['grid_study',id],mapped:['grid_study',id,'mapped']})){
   try{
    const r=JSON.parse(await fs.readFile(path.join(root,...folder,'result.json'),'utf8'))
    const {TLV,LAA,TBV,Pi10}=r.data.whole_lung
    if(TLV>0&&Number.isFinite(TLV)&&Number.isFinite(LAA)&&LAA>=0&&LAA<=100)row[mode]={TLV,LAA,TBV,Pi10}
   }catch{/* Missing or malformed files are shown individually. */}
  }
  return row
 }))
 const available=rows.some(r=>r.native||r.normalized||r.mapped)
 const review=available&&await fs.access(path.join(root,'grid_study','review.html')).then(()=>true,()=>false)
 return {rows,path:available?root:'',review}
}
module.exports=archiveIndex
