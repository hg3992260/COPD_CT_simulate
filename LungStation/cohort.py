from pathlib import Path
import qct, json,subprocess,sys
import SimpleITK as s
from dicom_input import choose
base=Path(__file__).resolve().parent
cohort=base/'results'/'JNDX'
def prepare():
    cases=[]
    for folder in sorted((qct.root.parent/'测试数据').iterdir()):
        if not folder.is_dir():continue
        n,loc,uid,ds=choose(str(folder))
        case='CASE_%02d'%([417,349,509,383,331,289].index(n)+1)
        print(case,n,'slices',flush=True)
        path=cohort/case
        path.mkdir(parents=True,exist_ok=True)
        if (path/'input.json').exists() and json.loads((path/'input.json').read_text())['uid']!=uid:
            raise ValueError('既有病例目录对应其他序列，请使用新的输出目录')
        if not (path/'image.nii.gz').exists():
            img,_=qct.series(loc,uid)
            s.WriteImage(img,str((path/'image.nii.gz').relative_to(base)))
        (path/'input.json').write_text(json.dumps(dict(insp=loc,uid=uid)),encoding='utf8')
        cases.append(path)
    assert len(set(cases))==6
    return sorted(cases)
if __name__=='__main__':
    cases=prepare()
    subprocess.run([json.loads((base/'models.json').read_text())['python'],'-u','segment.py',*cases],check=True)
