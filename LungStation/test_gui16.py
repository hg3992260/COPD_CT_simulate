"""Black-box test of the 1.6.0 application. Run each case under a new user profile."""
from pathlib import Path
import sys,time,json,numpy as np,hashlib,traceback,csv
import test_offline as harness
root=Path('results/v16')
app=Path('../dist/LungStation-Offline-1.6.0-x64').resolve()
areas=['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']
def read(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def inputs(case):return read(Path('results/JNDX',case,'input.json'))
def config(profile):
    save(profile/'config.json',dict(dataRoot=inputs(sys.argv[-1])['insp']))
def run(page,device,profile,cases):
    case=cases[0]
    path=root/profile.name
    path.mkdir(parents=True,exist_ok=True)
    cache=profile/'offline-cache/qct'
    assert not cache.exists()
    start=time.time()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,timeout=150):
        end=time.time()+timeout
        while time.time()<end:
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(150)
        raise TimeoutError(expr)
    def click(sel):page.locator(sel).first.click(timeout=20000)
    def snap(name):page.screenshot(path=str(path/(name+'.png')))
    idle="document.getElementById('task').hidden"
    wait("window.__FA_READY&&window.lungAtlas?.cases.length>0&&document.getElementById('boundaryDialog')")
    assert page.evaluate("p=>window.lungAtlas.root.toLowerCase()===p.toLowerCase()",str(Path(inputs(case)['insp'])))
    page.evaluate("()=>{window.events=[];window.lung.progress(t=>{if(!t.startsWith('@'))events.push(t)})}")
    page.locator('#station x-tab').nth(1).click()
    wait(idle+"&&document.querySelector('#workflow').value!==''")
    if page.locator('#seriesPlan option').count()>1 or page.input_value('#workflow')!='single':
        page.evaluate("p=>{window.atlasFolder=p.insp;window.atlasUid=p.uid;document.getElementById('take').click()}",inputs(case))
        wait(idle+"&&document.querySelector('#workflow').value==='single'")
    assert page.input_value('#qcMode')=='mapped'
    assert page.is_checked('#refineQ') and page.is_checked('#autoQ')
    click('#runQ')
    wait('!'+idle)
    print(case,'running',time.ctime(),flush=True)
    wait(idle,2800)
    seconds=round(time.time()-start,2)
    if page.locator('#qcPanel').is_visible():raise RuntimeError(page.inner_text('#qcBody')[:280])
    messages=page.evaluate('events')
    (path/'events.log').write_text('\n'.join(messages),encoding='utf8')
    assert sum(x.startswith('PyTorch ') for x in messages)==2
    assert len([x for x in messages if '分块' in x])>=3
    assert page.input_value('#mapQ')=='Lobes'
    assert page.locator('#regional button').count()==8
    assert page.locator('#mapQ option').count()==4
    assert '原始分割定量' in page.inner_text('#figTitle')
    before=page.inner_text('#summary')
    for mode in ('RawLobes','LAA','Tree','Lobes'):
        page.select_option('#mapQ',mode)
        wait("!document.querySelector('#savePic').disabled")
        assert page.inner_text('#summary')==before
    click('#qcView')
    assert '平滑仅供显示' in page.inner_text('#qcBody')
    click('#qcDismiss')
    click('#boundaryView')
    page.evaluate("window.br=document.querySelector('#boundaryDialog>div').shadowRoot")
    def loaded():wait("br.querySelector('#msg').textContent==='' && br.querySelector('#left').width>10")
    loaded()
    click('#boundaryDialog #peak')
    loaded()
    peak=int(page.locator('#boundaryDialog #z').input_value())
    snap('boundary')
    click('#boundaryDialog #focus')
    assert page.locator('#boundaryDialog #home').inner_text()=='5×'
    page.locator('#boundaryDialog #third').select_option('both')
    click('#boundaryDialog #home')
    click('#boundaryDialog #next');loaded()
    click('#boundaryDialog #prev');loaded()
    assert int(page.locator('#boundaryDialog #z').input_value())==peak
    click('#boundaryDialog #numbers')
    rows=page.evaluate("""Array.from(br.querySelectorAll('#metrics tbody tr'),r=>Array.from(r.cells,c=>c.textContent))""")
    assert len(rows)>125
    snap('metrics')
    page.locator('#boundaryDialog #filter').fill('Pi10')
    assert page.locator('#boundaryDialog tbody tr').count()==1
    click('#boundaryDialog #done')
    click('#boundaryMetrics')
    assert page.locator('#boundaryDialog tbody tr').count()==len(rows)
    click('#boundaryDialog #done')
    assert page.inner_text('#summary')==before
    with (path/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['区域','代码','名称','单位','参数组','原始','平滑','差值','相对变化%'])
        writer.writerows(rows)
    print(case,'GUI passed',len(rows),peak,seconds,flush=True)
    views=list((profile/'temp').glob('lung-view-*'))
    assert len(views)==1
    stats=validate(views[0],rows,peak,case,path,page)
    devices=sorted(cache.glob('*/*.device'))
    assert len(devices)==3 and all(x.read_text()==device for x in devices)
    assert all(x.stat().st_mtime>=start-2 for x in devices)
    assert not errors,errors
    info=dict(case=case,device=device,seconds=seconds,emptyAtStart=True,profile=profile.name,files=[p.name for p in devices],summary=before,peak=peak,measured=len(rows),**stats)
    print('PASS',case,info['LAA'],info['delta'],info['slices'],flush=True)
    save(path/'verified.json',info)

def validate(folder,rows,peak,case,path,page):
    def load(k):return np.load(folder/(k+'.npy'),mmap_mode='r')
    hu,a,b,laa=map(load,['HU','RawLobes','Lobes','LAA'])
    assert hu.shape==a.shape==b.shape==laa.shape
    info=read(folder/'info.json')
    v=float(np.prod(info['spacing'])/1000)
    import preprocess,SimpleITK as sitk
    p=inputs(case)
    original,ds,q=preprocess.read_series(p['insp'],p['uid'])
    source=sitk.GetArrayViewFromImage(original)
    assert np.array_equal(hu,source)
    assert np.array_equal(laa,((a>0)&(hu<-950))*3)
    values={(r[0],r[1]):[float(s) if s!='—' else None for s in r[5:]] for r in rows}
    assert len(values)==len(rows)
    pair=[]
    for j,mask in enumerate([a,b]):
        for i,key in enumerate(areas):
            region=(mask>0) if i==0 else ((mask>0)&(mask<=2)) if i==1 else mask>=3 if i==2 else mask==i-2
            x=hu[region];l=int(np.count_nonzero(x<-950))
            for k,ref in dict(TLV=len(x)*v,LAAvol=l*v,LAA=100*l/len(x),MLD=x.mean(),PD15=np.percentile(x,15)).items():
                assert np.isclose(ref,values[key,k][j],rtol=1e-7,atol=1e-6),(i,k,ref,values[key,k][j])
            if i==0:pair.append(100*l/len(x))
        val=lambda k:values['全肺',k][j]
        assert np.isclose(val('TBV'),val('ArteryML')+val('VeinML'))
        assert np.isclose(val('TBV'),sum(val(k) for k in ('BV5','BV510','BV1015','BV15plus')))
        assert np.isclose(val('Pi10'),10*val('Slope')+val('Intercept'))
    for k in ('Pi10','WApc','LA','LD','WA','TAC'):
        assert values['全肺',k][2]==0,k
    for k,(x,y,d,r) in values.items():
        if x is not None and y is not None:
            assert abs(y-x-d)<=1e-7*max(1,abs(x),abs(y)),(k,x,y,d)
    # Validate every binary CT frame transported through the Electron slice IPC.
    checks=page.evaluate("""async n=>{
       const rows=[]
       for(let i=0;i<n;i++){
          const data=atob(await window.lung.slice(['Boundary',0,i,'']))
          const bytes=new Uint8Array(data.length)
          for(let k=0;k<bytes.length;k++)bytes[k]=data.charCodeAt(k)
          const size=bytes.length/5,hu=new Float32Array(bytes.buffer,0,size),label=bytes.subarray(size*4)
          let a=0,b=0,c=0,d=0
          for(let k=0;k<size;k++){
            if(label[k]%6){a++;if(hu[k]<-950)b++}
            if(label[k]>=6){c++;if(hu[k]<-950)d++}
          }
          rows.push([a,b,c,d])
       }
       return rows
    }""",len(hu))
    counts=np.asarray(checks)
    for z,(x,y,h) in enumerate(zip(a,b,hu)):
        low=h<-950
        expected=[(x>0).sum(),((x>0)&low).sum(),(y>0).sum(),((y>0)&low).sum()]
        assert np.array_equal(counts[z],expected)
    n,l,m,r=counts.sum(0)
    pp=100*((counts[:,3]-counts[:,1])-(l/n)*(counts[:,2]-counts[:,0]))/m
    assert np.isclose(pp.sum(),pair[1]-pair[0])
    assert peak==np.argmax(abs(pp))+1
    with (path/'slices.csv').open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.writer(f);wr.writerow(['层','实例','原始肺体素','原始低密度','平滑肺体素','平滑低密度','全肺贡献pp'])
        for i,line in enumerate(counts):wr.writerow([i+1,q['instanceNumbers'][i],*line,pp[i]])
    return dict(LAA=pair[0],smooth=pair[1],delta=pair[1]-pair[0],slices=len(hu),changed=sum(r[7]!='0' for r in rows))
if __name__=='__main__':
    harness.check=run
    for name in sys.argv[1:] or ['04','01','02','03','05','06']:
        case='CASE_'+name
        tag='new16_'+case+'_'+str(time.time_ns())
        sys.argv=['test_gui16.py',str(app),'gpu','19718',tag,case]
        harness.run(config)
