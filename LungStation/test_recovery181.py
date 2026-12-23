"""Verify a temporary split and recovered input against the original HU for authorized scans."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
import numpy as np
import SimpleITK as sitk
import ct_routes as ct
import preprocess as pp
import source_qc as src


def run(folder,uid=None,workspace=None):
    groups=src.scan(folder)[0]
    if not uid and len(groups)!=1:
        raise ValueError('请指定需要验证的序列 UID')
    headers,_=src.prepare(groups[uid] if uid else next(iter(groups.values())))
    order,meta=pp.inspect(headers)
    count=len(headers)
    assert count>20
    missing={count//3, count//2,count//2+1}
    original,_,original_qc=pp.read_series(folder,headers[0].SeriesInstanceUID)
    original_hash=hashlib.sha256(sitk.GetArrayViewFromImage(original)).hexdigest()
    raw_view=sitk.GetArrayViewFromImage(original)
    per_plane={num:hashlib.sha256(raw_view[j]).digest() for j,num in enumerate(original_qc['instanceNumbers'])}
    del raw_view,original,groups
    with tempfile.TemporaryDirectory(dir=workspace) as tmp:
        root=Path(tmp)
        dirs=[root/'part A',root/'part B',root/'part B'/'part C']
        for d in dirs:d.mkdir()
        def copy(j):
            shutil.copyfile(headers[order[j]].filename,dirs[j%3]/f'{count-j:04}.dcm')
        for j in range(count):
            if j not in missing:copy(j)
        try:
            ct.catalog(root)
        except ct.CatalogError as err:
            fail,=err.diagnostics['excluded']
            issues=fail['geometry']['issues']
            assert [g['estimate'] for g in issues]==[1,2],issues
            for k in (0,1):
                pics=src.preview(root,fail['uid'],fail['source']['stamp'],k)
                assert all(pics['images'])
        else:raise AssertionError('Missing data accepted')
        forced,_,forced_qc=pp.read_series(root,force=True)
        assert forced.GetSize()[2]==count-3
        assert forced.GetSpacing()[2]==meta['inputSpacing'][2]
        assert len(forced_qc['override']['issues'])==2
        planes=sitk.GetArrayViewFromImage(forced)
        assert all(hashlib.sha256(planes[j]).digest()==per_plane[num] for j,num in enumerate(forced_qc['instanceNumbers']))
        del planes,forced
        for j in missing:copy(j)
        shutil.copyfile(headers[order[0]].filename,dirs[1]/'repeated.dcm')
        plan,=ct.catalog(root)['plans']['single']
        first=plan['first']
        im,_,q=pp.read_series(first['folder'],first['uid'],first['info']['source']['stamp'])
        info=q['source']
        assert info['copies']==1 and info['directories']==3 and info['slices']==count
        assert q['inputSpacing']==meta['inputSpacing']
        raw=sitk.GetArrayViewFromImage(im)
        assert hashlib.sha256(raw).hexdigest()==original_hash
        cleaned,_=pp.normalize(im,q,'native')
        hu=sitk.GetArrayViewFromImage(cleaned)
        changed=int(np.count_nonzero(hu!=raw))
        if changed:
            lo,hi=q['paddingHU']
            assert np.all((raw==hu)|((raw>=lo)&(raw<=hi)&(hu==pp.FILL)))
        assert hu.shape[0]==count
        return dict(forcedSlices=count-3,raw=original_hash,padding=changed,slices=count,missing=[1,2],previews=4,folders=3,copies=1,
                    ct=hashlib.sha256(hu.astype('<f4',copy=False)).hexdigest())


if __name__=='__main__':
    import sys
    path=Path(sys.argv[1])
    args=json.loads(path.read_text(encoding='utf8')) if path.is_file() else dict(insp=path)
    print(json.dumps(run(args['insp'],args.get('uid'))))
