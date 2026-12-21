import time,sys
from regression_routes import *
mode=sys.argv[1]
pending=sys.argv[2:]
limit=time.monotonic()+7200
while pending:
    assert time.monotonic()<limit
    finished={line.split()[0] for f in ['prA','prB'] for line in (ROOT/'logs'/(f+'.txt')).read_text().splitlines() if ' ok ' in line}
    for k in pending[:]:
        if mode=='contrast' and k in ('S02','S03','S04','S05') and not (dest/('spectral_'+k+'.json')).exists():continue
        if k+'_'+('9' if k in ('S02','S03','S04','S05') else '16' if k=='S09' else '5') in finished:
            measure(k,mode)
            pending.remove(k)
            break
    else:time.sleep(8)
print('PASS')
