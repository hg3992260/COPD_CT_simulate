"""Temporary 8-bit display planes, separate from analytic volumes."""
from pathlib import Path
import json,base64,io,sys
import numpy as np
from PIL import Image

PALETTE=np.array([[0,0,0],[49,202,142],[255,193,43],[255,68,55],[60,142,243],[174,107,233]],dtype='u1')
def save(folder,volume,maps,spacing,z):
    root=Path(folder)
    shape=volume.shape
    info=dict(shape=list(shape),spacing=list(spacing[::-1]),center=[z,shape[1]//2,shape[2]//2],layers=list(maps))
    if 'Lobes' in maps:
        np.save(root/'HU.npy',np.asarray(volume,dtype='<f4'),allow_pickle=False)
    for key,vol in [('CT',volume),*maps.items()]:
        buf=np.lib.format.open_memmap(root/(key+'.npy'),mode='w+',dtype='u1',shape=shape)
        for start in range(0,len(vol),16):
            sl=slice(start,start+16)
            a=vol[sl]
            if key=='CT':buf[sl]=np.clip((a+1350.)*.17,0,255)
            elif key=='V':buf[sl]=np.where(a>0,np.clip(np.rint(a),1,255),0)
            elif key=='LAA':buf[sl]=3*a
            else:buf[sl]=a
        del buf
    (root/'info.json').write_text(json.dumps(info))
    return info

def render(root,info,k,axis,index,overlay):
    if k=='Contour' and axis==0 and 0<=index<info['shape'][0] and 'Lobes' in info['layers']:
        label='RawLobes' if 'RawLobes' in info['layers'] else 'Lobes'
        data=[np.load(root/(key+'.npy'),mmap_mode='r')[index].tobytes() for key in ('HU',label)]
        return base64.b64encode(b''.join(data)).decode('ascii')
    if k=='ModelBoundary' and axis==0 and 0<=index<info['shape'][0] and 'ReferenceLobes' in info['layers']:
        label='RawLobes' if 'RawLobes' in info['layers'] else 'Lobes'
        def plane_at(key):return np.load(root/(key+'.npy'),mmap_mode='r')[index]
        return base64.b64encode(plane_at('HU').tobytes()+(plane_at(label)+6*plane_at('ReferenceLobes')).tobytes()).decode('ascii')
    if k=='Boundary' and axis==0 and 0<=index<info['shape'][0] and 'RawLobes' in info['layers']:
        def frame(key):return np.load(root/(key+'.npy'),mmap_mode='r')[index]
        return base64.b64encode(frame('HU').tobytes()+(frame('RawLobes')+6*frame('Lobes')).tobytes()).decode('ascii')
    if k not in info['layers'] or axis not in (0,1,2) or not 0<=index<info['shape'][axis]:raise ValueError('invalid slice')
    def plane(key):
        v=np.load(root/(key+'.npy'),mmap_mode='r')
        return v[(slice(None),)*axis+(index,)].copy()
    m=plane(k)
    if k=='V':
        colors=np.stack([np.interp(m,[50,100,150],v) for v in ([36,245,192],[86,245,39],[180,245,49])],axis=-1)
    else:colors=PALETTE[m]
    if overlay=='ct' or overlay=='mix':
        rgb=np.repeat(plane('CT')[:,:,None],3,axis=2)
        if overlay=='mix':rgb[m>0]=.4*rgb[m>0]+.6*colors[m>0]
    else:
        rgb=colors.astype('u1')
        rgb[m==0]=0
    im=Image.fromarray(rgb)
    i,j=[n for n in range(3) if n!=axis]
    if axis:im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    im=im.resize((im.width,max(1,round(im.height*info['spacing'][i]/info['spacing'][j]))))
    out=io.BytesIO();im.save(out,'PNG',compress_level=2)
    return base64.b64encode(out.getvalue()).decode('ascii')

if __name__=='__main__':
    root=Path(sys.argv[1])
    info=json.loads((root/'info.json').read_text())
    for line in sys.stdin:
        try:print(render(root,info,*json.loads(line)),flush=True)
        except Exception:print('',flush=True)
