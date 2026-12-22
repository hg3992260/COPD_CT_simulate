"""Synthetic single-frame series for the secondary reconstruction and exclusion checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import unittest
from pydicom.dataset import FileDataset,FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian,CTImageStorage
import ct_routes as ct
import preprocess as pp

def fixture(folder,number,kind='SECONDARY',gap=False):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    for i in range(4):
        path=folder/f'{number}_{i}.dcm'
        meta=FileMetaDataset()
        meta.MediaStorageSOPClassUID=CTImageStorage
        meta.MediaStorageSOPInstanceUID=f'2.25.7.{number}.{i+1}'
        meta.TransferSyntaxUID=ExplicitVRLittleEndian
        d=FileDataset(path,{},file_meta=meta,preamble=bytes(128))
        d.SOPInstanceUID=meta.MediaStorageSOPInstanceUID
        d.SOPClassUID=CTImageStorage
        d.Modality='CT';d.PatientID='TEST'
        d.StudyInstanceUID='2.25.7';d.SeriesInstanceUID=f'2.25.7.{number}'
        d.InstanceNumber=i+1;d.SeriesNumber=number
        d.Rows=d.Columns=128;d.ImageType=['ORIGINAL',kind,'AXIAL']
        if kind=='MPR':d.ImageType=['DERIVED','SECONDARY','MPR']
        d.ImagePositionPatient=[0.,0.,1.25*(i+int(gap and i>=2))]
        d.ImageOrientationPatient=[1,0,0,0,1,0]
        d.PixelSpacing=[.75,.75];d.SliceThickness=1.25
        d.RescaleSlope=1;d.RescaleIntercept=-1024;d.RescaleType='HU'
        d.SamplesPerPixel=1;d.PhotometricInterpretation='MONOCHROME2'
        d.BitsAllocated=d.BitsStored=16;d.HighBit=15;d.PixelRepresentation=0
        x=np.zeros((128,128),dtype='<u2');x[30:100,30:100]=1024
        d.PixelData=x.tobytes()
        d.save_as(path,enforce_file_format=True)

class HeaderChecks(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)
    def test_secondary_full_read(self):
        fixture(self.path,7)
        c=ct.catalog(self.path)
        self.assertEqual(c['recommended'],'single')
        s=c['plans']['single'][0]['first']
        self.assertIn(ct.SECONDARY_NOTE,s['info']['evidence'])
        img,_,q=pp.read_series(s['folder'],s['uid'])
        self.assertIn(ct.SECONDARY_NOTE,q['warnings'])
        self.assertEqual(img.GetSize(),(128,128,4))
        self.assertEqual(list(q['huRange']),[-1024,0])
    def test_primary(self):
        fixture(self.path,3,'PRIMARY')
        f=ct.catalog(self.path)['plans']['single'][0]['first']
        self.assertFalse(f['info']['secondaryAxial'])
        self.assertNotIn(ct.SECONDARY_NOTE,pp.read_series(f['folder'],f['uid'])[2]['warnings'])
    def test_all_failed_and_mixed(self):
        fixture(self.path,5,'MPR');fixture(self.path,8,gap=True)
        with self.assertRaises(ct.CatalogError) as err:ct.catalog(self.path)
        for text in ('#5','#8','ImageType','MPR','实例 2 与 3','2.5000 mm'):
            self.assertIn(text,str(err.exception))
        fixture(self.path,9)
        out=ct.catalog(self.path)
        self.assertEqual(len(out['excluded']),2)
        self.assertEqual(len(out['plans']['single']),1)
        with self.assertRaisesRegex(ct.CatalogError,'MPR'):ct.catalog(self.path,'2.25.7.5')
        with self.assertRaisesRegex(ValueError,'MPR'):pp.read_series(self.path,'2.25.7.5')
    def test_every_slice(self):
        fixture(self.path,3)
        series=[ct.read_header(p) for p in self.path.iterdir()]
        for flags in (['SECONDARY'],['DERIVED','PRIMARY','AXIAL'],['ORIGINAL','SECONDARY','OTHER'],
                      ['ORIGINAL','SECONDARY','AXIAL','MIP'],['ORIGINAL','PRIMARY','LOCALIZER'],
                      ['ORIGINAL','PRIMARY','REFORMATTED'],['ORIGINAL','PRIMARY','MPR']):
            series[-1].ImageType=flags
            self.assertTrue(ct.evidence(series)['derived'],flags)
    def test_secondary_does_not_override_pair_safety(self):
        from test_ct_routes import headers,verify
        a,b=headers('INSP',1),headers('EXP',2)
        for d in [*a,*b]:d.ImageType=['ORIGINAL','SECONDARY','AXIAL']
        verify(a,b)
        b[-1].ContrastBolusAgent='Contrast'
        with self.assertRaisesRegex(ValueError,'期相标记冲突'):verify(a,b)
        del b[-1].ContrastBolusAgent
        for d in b:d.ProtocolName='CTPA'
        with self.assertRaisesRegex(ValueError,'禁止吸呼'):verify(a,b)
    def test_multi_frame_reports_tag_even_with_one_file(self):
        fixture(self.path,5)
        d=ct.read_header(next(self.path.iterdir()))
        d.NumberOfFrames=120
        with self.assertRaisesRegex(ValueError,'NumberOfFrames'):pp.inspect([d])
    def test_empty_or_compressed(self):
        with self.assertRaisesRegex(ct.CatalogError,'为空'):ct.catalog(self.path)
        (self.path/'a.zip').touch()
        with self.assertRaisesRegex(ct.CatalogError,'解压'):ct.catalog(self.path)
        (self.path/'b.txt').touch()
        with self.assertRaisesRegex(ct.CatalogError,'DICOM 文件头'):ct.catalog(self.path)
if __name__=='__main__':unittest.main()
