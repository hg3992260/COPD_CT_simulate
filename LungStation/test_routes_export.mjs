import fs from 'node:fs'
import assert from 'node:assert/strict'
import {resultRows,branchRows} from './renderer/js/routes_export.js'
const base='results/routes13/'
const files=(fs.existsSync(base)?fs.readdirSync(base):[]).filter(s=>/^(single|spectral|contrast|respiratory)_.*\.json$/.test(s))
const examples=['single','respiratory','contrast','spectral'].map(workflow=>({
 workflow,note:'Phantom',qc:{insp:{quantificationMask:'manual',lobeModel:{mode:'dual',model:297,referenceLabel:'1.5 mm'}}},
 modelBoundary:{data:{whole_lung:{LAA:6.5}}},
 data:{whole_lung:{LAA:7,TLV:3500,...(workflow==='respiratory'?{V:95,fSAD:2}:{})}},
 comparisonData:['spectral','contrast'].includes(workflow)?{whole_lung:{LAA:8,TLV:3500}}:{},
 branches:[{LA:14}],comparisonBranches:workflow==='contrast'?[{LA:15}]:[]
}))
for(const r of [...examples,...files.map(f=>JSON.parse(fs.readFileSync(base+f,'utf8')))]){
 const [head,...rows]=resultRows(r,r.note,k=>r.data[k],()=> '计算')
 assert.equal(new Set(head).size,head.length)
 assert.equal(rows.length,Object.keys(r.data).length*167)
 for(const row of rows){
  assert.equal(head.length,row.length)
  const [,reg,,k,,val]=row
  assert.equal(val,r.data[reg][k])
  assert.equal(row[12],r.workflow)
  assert.equal(row[head.indexOf("quantification_mask")],r.qc?.insp?.quantificationMask)
  assert.equal(row[head.indexOf('lobe_dataset')],r.qc?.insp?.lobeModel?.model)
  if(r.modelBoundary&&k==='LAA')assert.equal(row[head.indexOf('lobe_reference_minus_primary')],-.5)
  const b=r.comparisonData?.[reg]?.[k]
  assert.equal(row[15],b)
  if(Number.isFinite(val)&&Number.isFinite(b))assert.equal(row[16],b-val)
  if(r.workflow!=='respiratory'&&['V','fSAD','ExpTLV','EI','Jac'].includes(k))assert.equal(val,undefined)
 }
 if(r.branches?.length){
  const [keys,...br]=branchRows(r)
  assert.equal(br.length,r.branches.length+(r.comparisonBranches?.length||0))
  assert.ok(br.every(row=>row.length===keys.length))
 }
}
if(process.argv.includes('--all'))assert.equal(files.length,30)
console.log('Checked export rows for',examples.length,'synthetic and',files.length,'archived analyses')
