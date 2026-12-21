from paired15 import read,base,areas
from pathlib import Path
import csv,shutil,json,subprocess,collections,math
regions=['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']
def metrics():
    subprocess.run(['node','cold_metrics.mjs'],check=True)
    data=read(base/'derived.json')
    db={}
    mapping={f[0]:f for f in data['fields']}
    for name,(a,b,c) in data['results'].items():
        d=read(base/name/'audit.json')
        d.pop('proof')
        m=d['metrics']=[]
        for i,k in enumerate(areas):
            assert set(a[k]).union(b[k]).issubset(mapping),set(a[k]).union(b[k]).difference(mapping)
            for key,label,unit,group in mapping.values():
                x=a[k].get(key);y=b[k].get(key)
                if x is not None or y is not None:m.append([i,key,label,unit,group,x,y,c[k].get(key)])
        db[name]=d
    return db,mapping
def writepage(db):
    if not db:return
    shutil.copyfile('cold_view.js',base/'view/viewer.js')
    html=Path('cold_view.html').read_text(encoding='utf-8-sig').replace('__DB__',json.dumps(db,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('</','<\\/'))
    page=base/'逐层对比.html'
    page.write_text(html,encoding='utf8')
    print('Published',list(db),sum(len(r['metrics']) for r in db.values()))
if __name__=='__main__':writepage(metrics()[0])
