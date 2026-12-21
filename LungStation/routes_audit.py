"""Post-install report audit. Test local links, counts, and file integrity."""
import zipfile,re,json,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
import hashlib
root=Path(__file__).resolve().parent
out=root/'results/routes13'
archive=out.parent/'LungStation-1.3.0-validation.zip'
for key in ('rcpu','rgui','rhead','riapp'):
    log=(root/'logs'/(key+'.txt')).read_text(encoding='utf8')
    assert 'Clean exit OK' in log and 'PASS' in log
info=json.loads((out/'release.json').read_text())
exe=root.parent/'dist/LungStation-Offline-1.3.0-x64.exe'
with exe.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==info['sha256']
with zipfile.ZipFile(archive) as z:
    assert len(z.namelist())==9 and z.testzip() is None
    for n in z.namelist():
        txt=z.read(n).decode('utf-8-sig')
        assert not re.search(r'[a-zA-Z]:\\|\b\d+(?:\.\d+){5,}\b',txt),n
        assert z.read(n)==(out/n).read_bytes()
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='msedge',headless=True)
    page=b.new_page()
    page.goto((out/'review.html').as_uri())
    assert page.locator('table').count()==8
    assert page.locator('tbody tr').count()==11+11+8+9+2+6+2+4
    for n in page.locator('a').evaluate_all('(els)=>els.map(e=>e.getAttribute("href"))'):assert (out/n).exists()
    assert info['sha256'] in page.locator('body').inner_text()
    for w in (1360,390):
        page.set_viewport_size({'width':w,'height':800})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    b.close()
print('PASS final delivery',info)
