"""Check UI measurements, original CT planes, dual overlays and primary-only edits."""
import base64,csv,hashlib,json,time
import numpy as np
from pathlib import Path

def review(page,profile,device,args,primary,click,wait,idle,run):
    cache=profile/'offline-cache/qct'
    def view():
        folder,=list((profile/'temp').glob('lung-view-*'))
        return folder
    def read(name):
        return np.load(view()/(name+'.npy'),mmap_mode='r')
    def digest(name):
        a=read(name)
        return hashlib.sha256(a).hexdigest()
    def labels():
        return {'main':digest('RawLobes'),'reference':digest('ReferenceLobes'),'smooth':digest('Lobes'),'ct':digest('HU')}
    def devices():
        return sorted((str(p.relative_to(cache)),p.read_text()) for p in cache.glob('*/*.device'))
    def verify_measurements(rows,layer,col):
        mask=read(layer);hu=read('HU')
        assert set(np.unique(mask))==set(range(6))
        v=np.prod(info['spacing'])/1000
        values={(r[0],r[1]):float(r[col]) for r in rows if r[col]!='—'}
        for j,reg in enumerate(['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']):
            m=mask>0 if j==0 else (mask>0)&(mask<3) if j==1 else mask>=3 if j==2 else mask==j-2
            x=hu[m];low=int(np.sum(x<-950))
            for k,expected in dict(TLV=len(x)*v,LAAvol=low*v,LAA=100*low/len(x),MLD=x.mean(),PD15=np.percentile(x,15)).items():
                assert np.isclose(values[reg,k],expected,rtol=1e-7,atol=1e-7),(reg,k,values[reg,k],expected)
        w={k:y for (r,k),y in values.items() if r=='全肺'}
        assert abs(sum(w[k] for k in ['BV5','BV510','BV1015','BV15plus'])-w['TBV'])<.0001
        return w
    def quality():
        click('#qcView')
        text=page.inner_text('#qcBody')
        click('#qcDismiss')
        return text
    def ready():
        wait("document.querySelector('#boundaryDialog').open&&br.querySelector('#msg').textContent===''")
    def bd(key):return page.locator('#boundaryDialog #'+key)
    def ed(key):return page.locator('#contourDialog #'+key)
    def end():click('#boundaryDialog #done')
    def boundary():
        click('#modelBoundary');ready()
        assert main in bd('ta').inner_text() and ref in bd('tb').inner_text()
    main,ref=('3 mm','1.5 mm') if primary=='fast' else ('1.5 mm','3 mm')
    dev=devices()
    assert len(dev)==4 and all(d in ('gpu','cpu') if device=='auto' else d==device for _,d in dev),dev
    assert sum('fine291.device' in f for f,d in dev)==1
    assert page.input_value('#mapQ')=='Lobes'
    assert page.locator('#mapQ option').count()==5
    text=quality()
    assert all(s in text for s in ('主定量','参照','全肺 Dice',main,ref)),text[:420]
    info=json.loads((view()/'info.json').read_text())
    count,h,w=info['shape'];mid=info['center'][0]
    original=labels()
    assert original['main']!=original['reference']
    assert np.array_equal(read('LAA'),((read('RawLobes')>0)&(read('HU')<-950))*3)
    boundary()
    for z in [0,count-1,mid]:
        bd('z').fill(str(z+1));bd('z').press('Enter');bd('z').blur()
        ready()
        raw=base64.b64decode(page.evaluate("z=>window.lung.slice(['ModelBoundary',0,z,''])",z))
        assert np.array_equal(np.frombuffer(raw,'<f4',count=w*h).reshape(h,w),read('HU')[z])
        coded=np.frombuffer(raw,'u1',offset=4*w*h).reshape(h,w)
        assert np.array_equal(coded%6,read('RawLobes')[z])
        assert np.array_equal(coded//6,read('ReferenceLobes')[z])
    for opt in ['low','both','diff']:bd('third').select_option(opt)
    click('#boundaryDialog #numbers')
    rows=page.evaluate("Array.from(br.querySelectorAll('#metrics tbody tr'),r=>Array.from(r.cells,c=>c.textContent))")
    assert len(rows)>110,len(rows)
    for row in rows:
        if '—' not in row[5:8]:
            u,v,d=map(float,row[5:8])
            assert abs(v-u-d)<1e-7*max(1,abs(u),abs(v))
    with (profile/'paired.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['区域','代码','名称','单位','参数组',main,ref,'差值','相对变化%'])
        writer.writerows(rows)
    end()
    click('#boundaryView');ready()
    assert '平滑' in bd('tb').inner_text()
    # Reopen in the same turn, before the native dialog posts its close event.
    for target in ('modelBoundary','boundaryView'):
        assert page.evaluate("""async id=>{
            br.querySelector('#done').click()
            await document.getElementById(id).onclick()
            return document.getElementById('boundaryDialog').open
        }""",target)
        ready()
        assert page.evaluate("br.querySelector('figure canvas').width")==w
        assert ('参照' if target=='modelBoundary' else '平滑') in bd('tb').inner_text()
    end()
    stats={'primary':primary,'hashes':original,'measurements':len(rows),'slices':count,'devices':dev}
    for role,k,i in [('main','RawLobes',5),('reference','ReferenceLobes',6)]:
        stats[role]=verify_measurements(rows,k,i)
    stats['diffVoxels']=int(np.count_nonzero(read('RawLobes')!=read('ReferenceLobes')))
    print('DUAL PASS',len(rows),80,stats['diffVoxels'],time.ctime(),flush=True)
    (profile/'dual.json').write_text(json.dumps(stats,allow_nan=False),encoding='utf8')
    if 'edit' in args:
        boundary()
        click('#boundaryDialog #toEditor')
        wait("document.querySelector('#contourDialog').open&&ed.querySelector('#status').textContent!=='载入中…'&&ed.querySelector('#image').clientWidth>50")
        z=int(ed('z').input_value())-1
        before=read('RawLobes')[z].copy()
        y,x=np.argwhere(before>0)[np.count_nonzero(before)//2]
        ed('erase').click()
        box=ed('image').bounding_box()
        page.mouse.click(box['x']+(int(x)+.5)*box['width']/w,box['y']+(int(y)+.5)*box['height']/h)
        assert ed('apply').is_enabled()
        ed('undo').click();assert ed('apply').is_disabled()
        ed('redo').click();assert ed('apply').is_enabled()
        ed('apply').click()
        wait('!'+idle);wait(idle,1200)
        assert not page.locator('#contourDialog').is_visible()
        revised=labels();changed=read('RawLobes')[z]!=before
        assert changed.any() and not np.any(read('RawLobes')[z][changed])
        assert not np.any(read('Lobes')[z][changed])
        assert revised['main']!=original['main'] and revised['ct']==original['ct'] and revised['reference']==original['reference']
        assert '手工修订' in quality()
        boundary()
        assert '修订' in bd('ta').inner_text()
        end()
        stats['edited']=int(changed.sum())
        print('EDIT PASS',stats['edited'],time.ctime(),flush=True)
    if 'singles' in args:
        for mode in ('fast','fine'):
            page.select_option('#lobeMode',mode)
            run()
            assert not page.locator('#modelBoundary').is_visible()
            assert 'ReferenceLobes' not in json.loads((view()/'info.json').read_text())['layers']
            assert digest('RawLobes')==original['main' if mode==primary else 'reference']
            assert digest('HU')==original['ct'] and page.locator('#editContour').is_visible()
            assert ('Dataset291' if mode=='fine' else 'Dataset297') in quality()
            expected=stats['main' if mode==primary else 'reference']
            values=[float(v.replace(',','')) for v in page.locator('#summary b').all_inner_texts()]
            assert np.allclose(values[:3],[expected[k] for k in ['TLV','LAA','TBV']],rtol=0,atol=.001)
            stats[mode]=True
            print('SINGLE PASS',mode,time.ctime(),flush=True)
    assert devices()==dev
    (profile/'verified.json').write_text(json.dumps(stats,allow_nan=False),encoding='utf8')
