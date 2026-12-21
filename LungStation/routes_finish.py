"""Wait for all regression workers, verify staged app, then build and test installer."""
from release_routes import *
deadline=time.monotonic()+4200
last=None
while True:
    missing=[]
    for job in ['rsingle','rspec','renh','rrest','rmore','rnegative','rroot','rcpu','rgui','rhead']:
        msg=(logs/(job+'.txt')).read_text(encoding='utf8',errors='ignore')
        token='Clean exit OK' if job in ['rcpu','rgui','rhead'] else 'PASS'
        if token not in msg:
            missing.append(job)
            if 'Traceback' in (logs/(job+'.err')).read_text(encoding='utf8',errors='ignore'):raise RuntimeError(job+' failed')
    if not missing:break
    if last!=missing:print('Awaiting',missing,time.ctime(),flush=True);last=missing
    if time.monotonic()>deadline:raise TimeoutError(missing)
    time.sleep(6)
verify()
print('Building installer',time.ctime(),flush=True)
with open(logs/'compiler13.log','w') as output:
    subprocess.run([sys.executable,'-X','utf8','build_offline.py','--installer'],check=True,stdout=output)
print('Build completed',time.ctime(),flush=True)
install()
