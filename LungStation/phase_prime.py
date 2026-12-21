"""Run unchanged native segmentation on additional phases for the regression cache."""
import sys,json,time
from pathlib import Path
import automatic as auto, preprocess as pp,SimpleITK as s
work=Path(__file__).resolve().parent/'build/phase_testing'
for code in sys.argv[1:]:
    k,j=code.split('_')
    r=next(x for x in json.loads((work/(k+'-index.json')).read_text(encoding='utf8'))['series'] if x['SeriesNumber']==j)
    print(code,'start',time.strftime('%H:%M:%S'),flush=True)
    im,_,q=pp.read_series(r['parent'],r['uid'])
    raw,support=pp.normalize(im,dict(q),'native')
    auto.model(raw,s.GetArrayViewFromImage(raw))
    print(code,'ok',time.strftime('%H:%M:%S'),flush=True)
    del im,raw,support
