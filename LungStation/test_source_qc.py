"""Synthetic CT tests for directory aggregation, rejection and original-plane previews."""
from pathlib import Path
import base64, io, shutil, unittest, tempfile
from PIL import Image
import numpy as np
import pydicom
import ct_routes as ct
import preprocess as pp
from source_qc import preview, SpacingError
from test_import171 import fixture


def mock_series(folder, exact=True):
    """Model the observed 9.5-fold gap without using patient pixels or metadata."""
    folder=Path(folder)
    with tempfile.TemporaryDirectory() as tmp:
        fixture(tmp,310,'PRIMARY')
        ds=pydicom.dcmread(next(Path(tmp).iterdir()))
    ids=list(range(1,100,2))+list(range(118,503,2)) if exact else [1,2,4,5,6,9,10,11]
    yy,xx=np.mgrid[-1:1:128j,-1:1:128j]
    for i in ids:
        ds.SOPInstanceUID=ds.file_meta.MediaStorageSOPInstanceUID=f'2.25.7.310.{i}'
        ds.InstanceNumber=i
        ds.ImagePositionPatient=[0,0,-i*(.625 if exact else 1.25)]
        z=.55+.09*np.cos(i/30)
        hu=np.where((xx/.86)**2+(yy/.74)**2<1,45,-1024)
        lung=((abs(xx)-.34)/.28)**2+((yy+.02)/z)**2<1
        hu[lung]=-830+(np.cos(xx[lung]*i)*50).astype(int)
        hu[(xx**2+(yy-.48)**2)<.009]=360
        ds.PixelData=(hu+1024).astype('<u2').tobytes()
        ds.save_as(folder/f'{i:04}.dcm',enforce_file_format=True)


class Checks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def reject(self):
        with self.assertRaises(ct.CatalogError) as raised:
            ct.catalog(self.root)
        return raised.exception.diagnostics['excluded'][0]

    def split(self):
        a,b=self.root/'A',self.root/'B'
        fixture(a,310)
        b.mkdir()
        for file in sorted(a.glob('*.dcm'))[::2]:
            file.rename(b/file.name)
        return a,b

    def test_join_and_read(self):
        a,b=self.split()
        self.assertEqual(len(list(b.iterdir())),2)
        path=next(a.iterdir())
        shutil.copy2(path,b/path.name)
        ref=ct.catalog(self.root)['plans']['single'][0]['first']
        q=pp.read_series(ref['folder'],ref['uid'],ref['info']['source']['stamp'])[2]
        self.assertEqual(q['source']['copies'],1)
        self.assertEqual(q['source']['directories'],2)
        self.assertEqual(q['instanceNumbers'],['1','2','3','4'])
        self.assertEqual(pp.read_series(self.root)[2]['inputSize'][-1],4)
        file=b/'310_0.dcm'
        file.unlink()
        with self.assertRaisesRegex(ValueError,'清单已改变'):
            pp.read_series(self.root,ref['uid'],q['source']['stamp'])

    def test_uid_collision(self):
        a,b=self.split()
        path=next(a.iterdir())
        ds=pydicom.dcmread(path)
        for k,other,reason in [('PatientID','B','标识冲突'),('StudyInstanceUID','2.25.123','标识冲突'),
                               ('ConvolutionKernel','B','字段不一致'),('FrameOfReferenceUID','2.25.99','标识冲突')]:
            h=pydicom.dcmread(path)
            setattr(h,k,other)
            h.save_as(path)
            self.assertIn(reason,self.reject()['reason'])
            ds.save_as(path)
        ds.PixelData=bytes(len(ds.PixelData))
        ds.save_as(b/path.name)
        self.assertIn('内容冲突',self.reject()['reason'])

    def test_non_integer_gap(self):
        mock_series(self.root)
        x=self.reject()
        self.assertIn('实例 118 与 99，实测层距 11.8750 mm，中位层距 1.2500 mm',x['detail'])
        self.assertEqual(x['count'],243)
        issue,=x['geometry']['issues']
        self.assertIsNone(issue['estimate'])
        self.assertEqual(issue['ratio'],9.5)
        self.assertEqual(issue['absent'],'100–117')
        args=(self.root,x['uid'],x['source']['stamp'],0)
        a,b=preview(*args)['images']
        self.assertNotEqual(a,b)
        for pic in (a,b):
            Image.open(io.BytesIO(base64.b64decode(pic.split(',')[1]))).verify()
        with self.assertRaises(SpacingError):
            pp.read_series(self.root,x['uid'])
        (self.root/'0099.dcm').unlink()
        with self.assertRaisesRegex(ct.CatalogError,'失效'):
            preview(*args)

    def test_multiple_and_mixed(self):
        mock_series(self.root,False)
        x=self.reject()
        self.assertEqual([i['estimate'] for i in x['geometry']['issues']],[2,1])
        fixture(self.root/'other',311)
        cat=ct.catalog(self.root)
        self.assertEqual(len(cat['plans']['single']),1)
        self.assertEqual(len(cat['excluded']),1)
        self.assertEqual(len(cat['excluded'][0]['geometry']['issues']),2)
        with self.assertRaisesRegex(ct.CatalogError,'选定序列'):
            ct.catalog(self.root,x['uid'])

    def test_force_spacing(self):
        mock_series(self.root)
        x=self.reject()
        self.assertTrue(x['geometry']['canForce'])
        c=ct.catalog(self.root,force=True)
        plan,=c['plans']['single']
        self.assertTrue(plan['first']['info']['forced'])
        image,_,q=pp.read_series(self.root,x['uid'],force=True)
        self.assertEqual(image.GetSpacing()[2],1.25)
        self.assertEqual(image.GetSize()[2],243)
        self.assertAlmostEqual(q['override']['originalSpan']-q['override']['workingSpan'],10.625)
        self.assertIn('强制计算',q['warnings'][0])
        a=__import__('SimpleITK').GetArrayFromImage(image)
        self.assertEqual(len(q['instanceNumbers']),243)
        for j,k in enumerate(q['instanceNumbers']):
            raw=pydicom.dcmread(self.root/f'{int(k):04}.dcm').pixel_array
            np.testing.assert_array_equal(raw.astype('f')-1024,a[j])
        with self.assertRaises(SpacingError):
            pp.read_series(self.root,x['uid'],force='false')

    def test_force_safety(self):
        fixture(self.root,310)
        path=self.root/'310_1.dcm'
        h=pydicom.dcmread(path)
        h.ImagePositionPatient=[0,0,0]
        h.save_as(path)
        with self.assertRaisesRegex(ct.CatalogError,'重复层位置'):
            ct.catalog(self.root,force=True)
        h.PatientID='Other'
        h.save_as(path)
        with self.assertRaisesRegex(ct.CatalogError,'PatientID'):
            ct.catalog(self.root,force=True)

    def test_duplicate_position(self):
        fixture(self.root,310)
        path=self.root/'310_1.dcm'
        h=pydicom.dcmread(path)
        h.ImagePositionPatient=[0,0,0]
        h.save_as(path)
        self.assertEqual(self.reject()['geometry']['issues'][0]['kind'],'重复位置')

    def test_partial_recovery(self):
        a,b=self.split()
        with self.assertRaises(ct.CatalogError):ct.catalog(a)
        self.assertEqual(len(ct.catalog(self.root)['plans']['single']),1)
        path=b/'310_2.dcm'
        raw=path.read_bytes()
        path.unlink()
        self.assertIn('geometry',self.reject())
        path.write_bytes(raw)
        self.assertEqual(pp.read_series(self.root)[2]['source']['slices'],4)

if __name__=='__main__':unittest.main()
