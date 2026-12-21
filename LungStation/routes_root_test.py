"""Read entire spectral root through the shipped discovery entry point and verify study boundaries."""
from regression_routes import *
from phase_inventory import SPECTRAL
r=invoke('root_scan',dict(discover=True,insp=str(SPECTRAL)),save=False)
assert r['studies']==9 and r['read']==21933 and r['needsReview']
expected={key:[] for key in r['plans']}
def pair_id(p):return p['first']['uid'],p['second']['uid'] if p['second'] else ''
for case in list(roots)[2:]:
    for k,items in catalog(case).items():expected[k].extend(pair_id(v) for v in items)
for k,items in r['plans'].items():
    assert sorted(map(pair_id,items))==sorted(expected[k])
    print(k,len(items))
assert not r['plans']['respiratory']
print('PASS')
