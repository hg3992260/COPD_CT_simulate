import unittest,copy,json
from unittest.mock import patch
import numpy as np, SimpleITK as s
from pydicom.dataset import Dataset
import preprocess as pp

def stack():
    hs=[]
    for z in [2,0,1,3]:
        d=Dataset()
        d.Modality='CT';d.SOPInstanceUID='1.2.'+str(z)
        d.StudyInstanceUID='1.2.1';d.SeriesInstanceUID='1.2.2'
        d.Rows=512;d.Columns=512;d.PixelSpacing=[.7,.8]
        d.ImageOrientationPatient=[1,0,0,0,1,0]
        d.ImagePositionPatient=[0.,0.,z*.8]
        d.RescaleIntercept=-1024;d.RescaleSlope=1;d.SliceThickness=1.
        hs.append(d)
    return hs
class PreflightTests(unittest.TestCase):
    def test_order(self):
        order,q=pp.inspect(stack())
        self.assertEqual(order.tolist(),[1,2,0,3])
        self.assertEqual(q['inputSpacing'],[.8,.7,.8])
        self.assertEqual(q['thickness'],1.)
    def test_defects(self):
        for k,v in [('SOPInstanceUID','1.2.1'),('ImagePositionPatient',[0,0,0]),('ImagePositionPatient',[0,0,2.1]),('ImagePositionPatient',[1,0,1.6]),('PixelSpacing',[1,1]),('Rows',128),('RescaleSlope',0),('ConvolutionKernel','SHARP'),('RescaleType','OD'),('Modality','MR'),('PatientID','X')]:
            with self.subTest(k=k,v=v):
                ds=stack();setattr(ds[0],k,v)
                with self.assertRaises(ValueError):pp.inspect(ds)
    def test_strict(self):
        _,q=pp.inspect(stack())
        with self.assertRaises(ValueError):pp.kernel_policy(q,'strict','target')
        q.update(kernel='B31',scanner='A / B')
        pp.kernel_policy(q,'strict','A / B / B31')
        with self.assertRaises(ValueError):pp.kernel_policy(q,'strict','C / B / B31')
    def test_geometry(self):
        im=s.GetImageFromArray(np.ones((15,16,17),'f')*-810)
        im.SetSpacing((.75,.75,1));im.SetOrigin((4.,6.,-35.))
        with self.assertRaises(ValueError):pp.grid(im,[1.,1.,1.],[10,10,10])
        with patch.dict(pp.PROFILES,{'test':((1.,1.,1.),(20,20,20))}):
            q={};x,m=pp.normalize(im,q,'test')
            self.assertEqual(x.GetSize(),(20,20,20))
            self.assertTrue(np.allclose(s.GetArrayViewFromImage(x)[s.GetArrayViewFromImage(m)>0],-810))
            self.assertEqual(x.TransformPhysicalPointToIndex(im.GetOrigin())[2],2)
            self.assertEqual(set(np.unique(s.GetArrayFromImage(m))),{0,1})
            lab=pp.label_on(m,im)
            self.assertEqual(lab.GetSize(),im.GetSize())
            self.assertEqual(lab.GetOrigin(),im.GetOrigin())
    def test_no_change(self):
        x=np.arange(9000,dtype='f').reshape(10,30,30)
        im=s.GetImageFromArray(x)
        y,m=pp.normalize(im,{},'native')
        np.testing.assert_array_equal(x,s.GetArrayFromImage(y))
        self.assertIs(pp.correct(y,m,{'kernelPolicy':'audit'}),y)
    def test_bands(self):
        x=np.random.default_rng(1).normal(-800,40,(32,128,128)).astype('f')
        x[:,:10,:]=x[:,-10:,:]=0;x[:,:,:10]=x[:,:,-10:]=0
        im=s.GetImageFromArray(x);q={'kernelPolicy':'bands'}
        y=pp.correct(im,im<100,q,{'target':[10.,4.]})
        self.assertLess(np.std(s.GetArrayViewFromImage(y)[:,30:80,30:80]),40)
        self.assertTrue(all(.65<=v<=1 for v in q['bandGains']))
        self.assertTrue(y.IsSameImageGeometryAs(im))
    def test_preflight_never_segments(self):
        import qct
        im=s.Image([64,64,20],s.sitkFloat32)
        with patch('qct.pp.read_series',return_value=(im,{},dict(kernel='',scanner='A / B',warnings=[]))),patch('qct.auto.model') as model:
            res=qct.run(dict(insp='dummy',preflightOnly=True))
            self.assertEqual(res['qc']['insp']['outputSize'],[448,448,416])
            with self.assertRaises(ValueError):qct.run(dict(insp='dummy',policy='strict',expected='target'))
            model.assert_not_called()
    def test_layer_mapping(self):
        import pipeline_qc as pipe
        im=s.Image([8,8,12],s.sitkFloat32);im.SetSpacing((.7,.7,.5))
        t=pp.sample(im,pp.grid(im,(1.,1.,1.),(10,10,10)))
        lo,hi=pipe.section({'start':3,'end':10},im,t)
        self.assertEqual(hi-lo,4)
    def test_cases(self):
        from pathlib import Path
        if not (Path(__file__).parent/'results/preflight').is_dir():
            self.skipTest('requires local preflight outputs')
        paths=sorted((Path(__file__).parent/'results/preflight').glob('CASE_??.json'))
        self.assertEqual(len(paths),6)
        for p in paths:
            q=json.loads(p.read_text(encoding='utf8'))
            self.assertEqual(q['outputSize'],[448,448,416])
            self.assertEqual(q['outputSpacing'],[1,1,1])
            self.assertLess(abs(q['standard']['TLV']/q['native']['TLV']-1),.005)
            self.assertTrue(all(.65<=x<=1 for x in q['bandGains']))
if __name__=='__main__':unittest.main()
