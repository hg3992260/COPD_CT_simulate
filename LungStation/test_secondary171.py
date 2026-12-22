"""Offline EXE integration check. Supply an authorized ORIGINAL/SECONDARY/AXIAL single series."""
import csv,json,sys,time
from pathlib import Path
import numpy as np
import pydicom
import test_offline as harness

def setup(profile):
    (profile/'config.json').write_text(json.dumps({'dataRoot':str(Path(sys.argv[5]).resolve())}),encoding='utf8')

def verify(page,device,profile,args):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,seconds=180):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            if errors:raise RuntimeError(errors)
            if page.evaluate(expr):return
            page.wait_for_timeout(300)
        raise TimeoutError(expr)
    def click(sel):page.locator(sel).first.click(timeout=20000)
    idle="document.querySelector('#task').hidden"
    cache=profile/'offline-cache/qct'
    assert not cache.exists()
    wait("window.__FA_READY && window.lungAtlas?.cases.length && document.getElementById('task')")
    page.evaluate("()=>{window.events=[];window.lung.progress(s=>{if(!s.startsWith('@'))events.push(s)})}")
    page.locator('#station x-tab').nth(1).click()
    wait(idle+" && (document.querySelector('#workflow').value==='single'||document.querySelector('#qcPanel').open)")
    if page.locator('#qcPanel').is_visible():raise RuntimeError(page.inner_text('#qcBody')[:260])
    assert 'SECONDARY' in page.inner_text('#routeInfo')
    assert page.input_value('#qcMode')=='mapped' and page.is_checked('#refineQ')
    started=time.monotonic()
    print('Empty cache, accepted with SECONDARY notice. Starting full analysis',time.ctime())
    click('#runQ');wait('!'+idle);wait(idle,7200)
    if page.locator('#qcPanel').is_visible():raise RuntimeError(page.inner_text('#qcBody')[:240])
    elapsed=round(time.monotonic()-started,2)
    messages=page.evaluate('events')
    (profile/'progress.log').write_text('\n'.join(messages),encoding='utf8')
    print('Completed',elapsed,page.inner_text('#summary'))
    assert sum('PyTorch ' in s for s in messages)>=2
    devices=[p.read_text() for p in cache.glob('*/*.device')]
    assert len(devices)==3 and set(devices)=={device},devices
    assert page.locator('#regional button').count()==8
    assert page.locator('#editContour').is_visible()
    click('#qcView')
    qc=page.inner_text('#qcBody')
    assert 'SECONDARY' in qc and '原始分割' in qc
    click('#qcDismiss')
    click('#boundaryView')
    page.evaluate("window.br=document.querySelector('#boundaryDialog>div').shadowRoot")
    wait("br.querySelector('#msg').textContent===''&&br.querySelector('#left').width>10")
    click('#boundaryDialog #numbers')
    rows=page.evaluate("Array.from(br.querySelectorAll('#metrics tbody tr'),r=>Array.from(r.cells,c=>c.textContent))")
    assert len(rows)>100,len(rows)
    with (profile/'parameters.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['区域','代码','名称','单位','参数组','定量','平滑','差值','相对变化%'])
        writer.writerows(rows)
    click('#boundaryDialog #done')
    values={(r[0],r[1]):float(r[5]) for r in rows if r[5]!='—'}
    assert all(np.isfinite(list(values.values())))
    print('Measurements',len(values))
    folder,=list((profile/'temp').glob('lung-view-*'))
    hu,a,b,laa,tree=[np.load(folder/(k+'.npy'),mmap_mode='r') for k in ('HU','RawLobes','Lobes','LAA','Tree')]
    info=json.loads((folder/'info.json').read_text())
    assert hu.shape==a.shape==b.shape==laa.shape==tree.shape
    assert np.array_equal(laa,((a>0)&(hu<-950))*3)
    assert set(np.unique(a))==set(np.unique(b))==set(range(6))
    assert set(np.unique(tree))==set(range(5))
    headers=[pydicom.dcmread(p,stop_before_pixels=True) for p in Path(args[0]).rglob('*') if p.is_file()]
    headers.sort(key=lambda d:float(d.ImagePositionPatient[2]))
    assert len(headers)==len(a)
    padding=0
    for z,h in enumerate(headers):
        assert list(h.ImageType)[:3]==['ORIGINAL','SECONDARY','AXIAL']
        raw=pydicom.dcmread(h.filename).pixel_array.astype('f')
        ref=raw*float(h.RescaleSlope)+float(h.RescaleIntercept)
        pad=np.zeros_like(raw,dtype=bool)
        if h.get('PixelPaddingValue') is not None:
            lo,hi=sorted([float(h.PixelPaddingValue),float(h.get('PixelPaddingRangeLimit',h.PixelPaddingValue))])
            pad=(raw>=lo)&(raw<=hi)
        padding+=int(pad.sum())
        assert np.array_equal(hu[z][~pad],ref[~pad]),('valid HU',z)
        assert np.all(hu[z][pad]==-1024),('padding HU',z)
        for key,mask in [('quantitative',a),('display',b),('low attenuation',laa),('airways/vessels',tree)]:
            assert not np.any(mask[z][pad]),('padding included',key,z)
    print('Verified HU',int(hu.size)-padding,'valid,',padding,'padding, no mask overlap')
    v=float(np.prod(info['spacing']))/1000
    for region in ['全肺','左肺','右肺','左上叶','左下叶','右上叶','右中叶','右下叶']:
        for i,mask in enumerate((a,b)):
            if region=='全肺':sel=mask>0
            elif region=='左肺':sel=(mask>0)&(mask<=2)
            elif region=='右肺':sel=mask>2
            else:sel=mask==(['左上叶','左下叶','右上叶','右中叶','右下叶'].index(region)+1)
            total=int(sel.sum());low=int(np.count_nonzero(sel&(hu<-950)))
            x=hu[sel]
            for key,expected in [('TLV',v*total),('LAAvol',v*low),('LAA',100*low/total),('MLD',float(x.mean())),('PD15',float(np.percentile(x,15)))]:
                row=next(r for r in rows if r[0]==region and r[1]==key)
                assert np.isclose(float(row[5+i]),expected,rtol=1e-7,atol=1e-7),(region,key,row[5+i],expected)
    for row in rows:
        if '—' not in row[5:8]:
            u,v,d=map(float,row[5:8])
            assert abs(v-u-d)<=1e-7*max(1,abs(u),abs(v)),row[:2]
    # Preserve de-identified label volumes only in the isolated local test profile.
    import automatic,preprocess,nibabel as nib
    source,_,_=preprocess.read_series(str(Path(headers[0].filename).parent),str(headers[0].SeriesInstanceUID))
    for name,mask in [('lobes_quantitative',a),('lobes_display',b),('airway_vessels',tree),('laa950',(laa>0).astype('u1'))]:
        file=profile/(name+'.nii.gz')
        nib.save(nib.Nifti1Image(mask.T,automatic.affine(source)),file)
        assert np.array_equal(automatic.read_mask(file,source),mask)
    summary=dict(padding=padding,validHU=int(hu.size)-padding,seconds=elapsed,devices=devices,shape=list(a.shape),spacing=info['spacing'],measured=len(values),
        whole={k:v for (r,k),v in values.items() if r=='全肺'},changed=int(np.count_nonzero(a!=b)),verified=True)
    (profile/'verified.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf8')
    print('PASS all HU planes, both masks, airway / vessel labels, 80 density and volume checks, QC warning, boundary viewer')
    assert not errors
if __name__=='__main__':
    harness.check=verify
    harness.run(setup)
