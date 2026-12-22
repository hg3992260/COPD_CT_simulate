"""Capture production renderer components using only a deterministic numerical phantom."""
import json, os, sys, tempfile, mimetypes
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse
import numpy as np
import SimpleITK as sitk
from scipy.ndimage import gaussian_filter
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'LungStation'
OUT=ROOT/'docs/images'
sys.path.insert(0,str(APP))
import qct, slice_cache

def synthetic():
    rng=np.random.default_rng(17)
    y,x=np.mgrid[-192:192,-192:192]
    u=np.abs(x)
    distance=(x/182)**2+(y/143)**2
    base=np.where(distance<1, np.where(distance<.84,39,-82),-1024.)
    for k in np.arange(-1.21,1.3,.24):
        rib=((u-156*np.cos(k))/10)**2+((y-122*np.sin(k))/8)**2
        base[rib<1]=np.where(rib[rib<1]>.58,550,170)
    for cx,cy,rx,ry,v in [(0,74,24,19,377),(0,74,20,16,157),(0,95,9,10,482),
                          (0,96,6,7,37),(0,110,5,13,365),(20,51,12,12,90),
                          (17,-34,52,50,73),(0,-104,15,7,492)]:
        base[((x-cx)/rx)**2+((y-cy)/ry)**2<1]=v
    vessels=np.zeros_like(x,dtype=float)
    for side in [-1,1]:
        for _ in range(38):
            start=np.array([side*53,rng.uniform(-10,24)])
            end=np.array([side*rng.uniform(54,138),rng.uniform(-86,91)])
            t=np.linspace(0,1,180)
            xx,yy=start[:,None]+(end-start)[:,None]*t
            xx+=rng.normal(0,5)*np.sin(t*np.pi)
            vessels[yy.astype(int)+192,xx.astype(int)+192]=rng.uniform(380,1350)*(1.1-t*.8)
    vessels=gaussian_filter(vessels,.85)
    hu=[];labels=[]
    for k in range(-26,27):
        z=k/27
        region=((u-83+10*y/100)/(69+9*np.tanh(y/50)))**2+((y-6)/109)**2+z*z
        lung=(region<1)&(((x-17)/53)**2+((y+34)/52)**2>1-z*z*.5)
        lung&=((u-34)/22)**2+((y-6)/29)**2>1
        fissure=y-35*z+17*np.cos(x/38)+.3*(u-82)
        lobes=np.where(x>0,np.where(fissure>20,2,1),np.where(fissure>32,5,np.where(fissure<-23,3,4)))
        labels.append(np.where(lung,lobes,0))
        texture=rng.normal(0,50,x.shape)+gaussian_filter(rng.normal(0,180,x.shape),2)
        air=-835+texture+np.minimum(850,np.roll(vessels,k//2,axis=0))-86*np.exp(-((u-118)**2+(y+37)**2)/1550)
        im=np.where(lung,air,base+rng.normal(0,14,x.shape))
        for side in [-1,1]:
            lumen=((x-side*50)/8)**2+((y-3)/10)**2
            im[lumen<1]=np.where(lumen[lumen<1]<.6,-975,87)
        hu.append(im)
    return np.array(hu,'f'),np.array(labels,'u1')

def fixture(folder):
    hu,labels=synthetic()
    img=sitk.GetImageFromArray(hu)
    img.SetSpacing((.86,.86,4.0))
    def source(*args):
        return img,{},dict(scanner='Phantom',kernel='Synthetic',algorithm='',warnings=[],thickness=4)
    def model(*args,**kwargs):
        if kwargs.get('fine'):
            # Two deterministic boundaries on the same phantom for UI review.
            y,x=np.indices(labels.shape[1:])
            shifted=labels[:,y,np.clip(x+(4*np.cos(y/24)).round().astype(int),0,labels.shape[2]-1)]
            return np.where(shifted,shifted+9,0)
        return np.where(labels,labels+9,0),np.zeros_like(labels)
    with patch.dict(os.environ,LUNG_VIEW=str(folder)),patch('qct.pp.read_series',side_effect=source),patch('qct.auto.analyze',return_value=[]):
        res=qct.run(dict(insp='phantom',profile='native',refineLobes=True,lobeMode='dual'),model_loader=model)
    res['pics'].pop('Tree',None)
    return json.loads(json.dumps(res,default=float)),labels

def render(page,folder):
    res,labels=fixture(folder)
    page.on('pageerror',lambda e: print('PAGE',str(e)[:160]))
    page.expose_function('readPlane',lambda args:slice_cache.render(folder,res['stack'],*args))
    page.add_init_script('window.lung={slice:args=>window.readPlane(args),progress:()=>{}}')
    def serve(route):
        url=urlparse(route.request.url)
        if url.netloc!='localhost':return route.abort()
        file=(APP/url.path.lstrip('/')).resolve()
        if not file.is_relative_to(APP) or not file.is_file():return route.abort()
        if file.name=='index.html':
            html=file.read_text(encoding='utf-8-sig').replace('app://xel/','/node_modules/xel/').replace("app:","'self'").replace('<script type="module" src="js/app.js"></script>','')
            return route.fulfill(body=html,content_type='text/html;charset=utf-8')
        if file.name=='qct.js':
            js=file.read_text(encoding='utf-8-sig')+"""
window.demo=res=>{
 q('station').value='lung'
 q('station').dispatchEvent(new Event('change'))
 q('tb-case').textContent='SYNTHETIC  /  合成数据演示'
 q('atlasPath').textContent='Phantom  ·  53 层'
 q('workflow').value='single'
 q('routeInfo').textContent='单期肺 CT · 合成数据'
 q('lobeMode').value='dual'
 q('qcProfile').value='native'
 q('qcMode').value='native'
 controls()
 result=res;lastRequest={};show()
 note('合成数据演示 · Synthetic phantom · 仅展示界面')
}
"""
            return route.fulfill(body=js,content_type='text/javascript;charset=utf-8')
        return route.fulfill(path=file,content_type='text/javascript' if file.suffix=='.js' else mimetypes.guess_type(file)[0])
    page.route('**/*',serve)
    page.goto('http://localhost/renderer/index.html')
    def wait(expr):
        for _ in range(140):
            if page.evaluate('()=>!!('+expr+')'):return
            page.wait_for_timeout(80)
        raise TimeoutError(expr)
    wait("window.demo && !!customElements.get('x-tabs')")
    page.evaluate('res=>demo(res)',res)
    page.wait_for_selector('#preview img')
    wait('!document.querySelector("#savePic").disabled')
    page.wait_for_timeout(400)
    def shot(name):
        page.screenshot(path=str(OUT/(name+'.png')),animations='disabled')
    shot('dashboard')
    page.locator('#modelBoundary').click(timeout=4500)
    wait("document.querySelector('#boundaryDialog>div').shadowRoot.querySelector('#msg').textContent===''")
    shot('models')
    page.locator('#boundaryDialog #numbers').click()
    assert page.locator('#boundaryDialog #metrics tbody tr').count()>30
    page.locator('#boundaryDialog #done').click()
    page.wait_for_timeout(200)
    page.locator('#boundaryView').click(timeout=4500)
    wait("document.querySelector('#boundaryDialog>div').shadowRoot.querySelector('#msg').textContent===''")
    shot('boundary')
    page.locator('#boundaryDialog #toEditor').click()
    wait("document.querySelector('#contourDialog>div').shadowRoot.querySelector('#status').textContent==='自动分割'")
    page.locator('#contourDialog #erase').click()
    box=page.locator('#contourDialog #image').bounding_box()
    y=206
    x=int(np.flatnonzero(labels[res['stack']['center'][0],y])[0])
    def move(x,y):
        page.mouse.move(box['x']+x*box['width']/384,box['y']+y*box['height']/384,steps=8)
    move(x,y-16);page.mouse.down();move(x+2,y+14);page.mouse.up()
    page.locator('#contourDialog #add').click()
    x=int(np.flatnonzero(labels[res['stack']['center'][0],y])[-1])
    move(x-4,y);page.mouse.down();move(x-9,y+23);page.mouse.up()
    assert page.locator('#contourDialog #apply').is_enabled()
    shot('contours')

if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as folder,sync_playwright() as pw:
        browser=pw.chromium.launch()
        render(browser.new_page(viewport={'width':1480,'height':930}),Path(folder))
        browser.close()
