"""Fetch the pinned build-only Tools.InnoSetup package into the workspace."""
import zipfile,urllib.request,hashlib,shutil
from pathlib import Path
path=Path('build/offline')
path.mkdir(exist_ok=True,parents=True)
pkg=path/'tools.innosetup.6.7.3.nupkg'
with urllib.request.urlopen('https://api.nuget.org/v3-flatcontainer/tools.innosetup/6.7.3/'+pkg.name,timeout=50) as src, pkg.open('wb') as out:
    shutil.copyfileobj(src,out)
if hashlib.sha256(pkg.read_bytes()).hexdigest()!='f780898e402ff80612cc8d9fcb8c6e02932bd1cb4c900ffdaa31f9341cfb49f4':
    raise ValueError('Unexpected compiler package digest')
with zipfile.ZipFile(pkg) as z:
    for name in z.namelist():
        if name.startswith('tools/') and '..' not in Path(name).parts:z.extract(name,path/'compiler')
    print([x for x in z.namelist() if 'iscc.exe' in x.lower()])
