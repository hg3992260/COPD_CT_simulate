from phase_spectral import *
from phase_inventory import dic,np
from PIL import Image,ImageDraw
from concurrent.futures import ThreadPoolExecutor
def read(x):
    try:
        ds=dic.dcmread(x,stop_before_pixels=True,specific_tags=['SeriesInstanceUID','AcquisitionTime','ImagePositionPatient','SOPInstanceUID'])
        return ds
    except Exception:return None
def sample(k):
    ss=index(k)
    with ThreadPoolExecutor(4) as pool:
        hs=list(pool.map(read,sorted(x for x in roots[k].rglob('*') if x.is_file())))
    sample=[]
    for item in ss:
        if item['count']<120 or 'q' not in item:continue
        arr=sorted((d for d in hs if d and d.SeriesInstanceUID==item['uid']),key=lambda d:d.ImagePositionPatient[2])
        item['byZ']=[str(d.AcquisitionTime) if d.get('AcquisitionTime') else '' for d in arr]
        item['sops']=[str(d.SOPInstanceUID) for d in arr]
        ims=[]
        for frac in [.12,.45,.79]:
            d=dic.dcmread(arr[int(frac*len(arr))].filename)
            a=d.pixel_array.astype('f')*float(d.RescaleSlope)+float(d.RescaleIntercept)
            im=Image.fromarray(np.clip((a+1100)*.17,0,255).astype('u1')).resize((98,98))
            ims.append(im)
        sample.append((k+'-'+item['SeriesNumber'],ims))
    (work/(k+'-detail.json')).write_text(json.dumps(ss,ensure_ascii=False),encoding='utf8')
    return sample
if __name__=='__main__':
    sheet=Image.new('L',(4*304,9*118),22)
    draw=ImageDraw.Draw(sheet)
    for row,k in enumerate(['S01','S07','S08','S09','S02','S03','S04','S05','S06']):
        z=sample(k)
        if len(z)>4:z=[z[0],z[1],z[3],z[-1]]
        for col,(text,imgs) in enumerate(z):
            draw.text((col*304+4,row*118+2),text,fill=255)
            for idx,im in enumerate(imgs):sheet.paste(im,(col*304+idx*99,row*118+18))
        sheet.save(work/'thumbs.png')
        print(k,flush=True)
