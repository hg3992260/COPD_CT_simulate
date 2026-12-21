"""Recheck the unchanged installed binaries after an independent cold launch."""
from release_routes import *
target=Path((ROOT/'build/routes13/installed.txt').read_text(encoding='utf8'))
deadline=time.monotonic()+900
while 'Clean exit OK' not in (logs/'riapp.txt').read_text(encoding='utf8'):
    if 'Traceback' in (logs/'riapp.err').read_text(encoding='utf8'):raise RuntimeError('Check riapp.err')
    assert time.monotonic()<deadline
    time.sleep(5)
require('riapp','Installed forced AV blocked')
require('riCore','OK',True)
call(target/'resources/runtime/python.exe','-B','-X','utf8','routes_cold.py')
files=sorted(f.relative_to(src) for f in src.rglob('*') if f.is_file())
total=0
for f in files:
    assert digest(src/f)==digest(target/f),str(f)
    total+=(src/f).stat().st_size
sha=digest(setup)
assert sha==Path(str(setup)+'.sha256').read_text(encoding='ascii').split()[0]
assert sha in (logs/'rbuild.txt').read_text(encoding='utf8')
info=dict(version='1.3.0',files=len(files),bytes=total,setup_bytes=setup.stat().st_size,sha256=sha,installedFilesMatch=True,installedGui=True,cpuCold=True)
(ROOT/'results/routes13/release.json').write_text(json.dumps(info,indent=2),encoding='utf8')
call(sys.executable,'-X','utf8','routes_report.py','--release')
call(sys.executable,'-X','utf8','routes_audit.py')
