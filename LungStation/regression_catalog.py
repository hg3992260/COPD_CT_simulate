from phase_inventory import roots,ROOT
from pathlib import Path
import time,sys,json,itertools
import ct_routes as ct
from collections import Counter
work=ROOT/'build/routes13'
work.mkdir(exist_ok=True,parents=True)
if __name__=='__main__':
    old=ct.evidence
    seen={}
    def collect(h):
        a=old(h);seen[a['uid']]=a;return a
    ct.evidence=collect
    for key in (sys.argv[1:] or roots):
        print(key,'start',time.strftime('%H:%M:%S'),flush=True)
        p=ct.catalog(roots[key]);rows=p['plans']['single']
        pairs=[]
        for first,second in itertools.combinations(rows,2):
            a,b=[seen[x['first']['uid']] for x in (first,second)]
            if min(a['info']['count'],b['info']['count'])<120:continue
            try:ct.validate(a,b,'respiratory')
            except ValueError as e:reason=str(e)
            else:raise AssertionError('false respiratory pair')
            pairs.append(dict(case=key,a=a['info']['number'],b=b['info']['number'],block=reason))
        p['pairs']=pairs
        (work/(key+'.json')).write_text(json.dumps(p,ensure_ascii=False),encoding='utf8')
        print(key,p['read'],p['recommended'],{k:len(v) for k,v in p['plans'].items()},len(pairs),flush=True)
