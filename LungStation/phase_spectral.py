from phase_execute import *
def index(label):return json.loads((work/(label+'-index.json')).read_text(encoding='utf8'))['series']
def spec(label,j,k=None,wide=False):
    ss={int(s['SeriesNumber']):s for s in index(label) if s['SeriesNumber']}
    a=ss[j]
    p=dict(insp=a['parent'],uid=a['uid'])
    if k:
        b=ss[k]
        p.update(exp=b['parent'],expUid=b['uid'])
    if wide:p.update(profile='wide',mode='compare')
    return p
if __name__=='__main__':
    if 'negative' in sys.argv:
        spawn('S06_directory',dict(insp=str(roots['S06'])),True)
        spawn('S06_default',spec('S06',2),True)
        spawn('S06_kernels',spec('S06',2,3,True),True)
        spawn('S06_AV_qc_only',spec('S06',6,7,True),True)
        spawn('S01_energy',spec('S01',4,5,True),True)
        spawn('S01_AV_qc_only',spec('S01',5,7,True),True)
    elif 'individual' in sys.argv:
        for j in [2,3,6,7]:
            spawn(f'S06_{j}',spec('S06',j,wide=True))
    elif 'folders' in sys.argv:
        for k in roots:
            if k.startswith('S') and k!='S06':spawn(k+'_directory',dict(insp=str(roots[k])),True)
