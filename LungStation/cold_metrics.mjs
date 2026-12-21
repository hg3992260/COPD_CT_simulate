import fs from 'node:fs'
import path from 'node:path'
const install=fs.readFileSync('results/v15/installed.txt','utf8').trim()
const code=fs.readFileSync(path.join(install,'resources/app/renderer/js/metrics.js'))
const {fields,derive}=await import('data:text/javascript;base64,'+code.toString('base64'))
const dir='results/cold15'
const out={fields,results:{}}
for(const name of fs.readdirSync(dir).filter(x=>/^CASE_0\d$/.test(x))){
 const folder=path.join(dir,name)
 if(!fs.existsSync(path.join(folder,'audit.json')))continue
 if(!fs.existsSync(path.join(folder,'control.json')))continue
 const pair=['off','on'].map(s=>JSON.parse(fs.readFileSync(path.join(folder,s,'output.json'),'utf8')).data)
 pair.push(JSON.parse(fs.readFileSync(path.join(folder,'control.json'),'utf8')))
 for(const obj of pair)for(const d of Object.values(obj))derive(d)
 out.results[name]=pair
}
fs.writeFileSync(path.join(dir,'derived.json'),JSON.stringify(out))
