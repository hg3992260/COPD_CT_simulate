"""Positive and adversarial controls for DICOM routing."""
import unittest
import ct_routes as ct
from pydicom.dataset import Dataset
from unittest.mock import patch
import qct
def headers(name,j,clock=None):
    seq=[]
    for i in range(3):
        d=Dataset()
        d.SeriesDescription=name
        d.PatientID='TEST';d.StudyInstanceUID='2.25.1';d.SeriesInstanceUID='2.25.10'+str(j)
        d.AcquisitionNumber=j;d.AcquisitionDate='20261201';d.AcquisitionTime=clock if clock is not None else f'101{j}0{i}'
        d.FrameOfReferenceUID='2.25.22';d.KVP='120';d.ConvolutionKernel='F20'
        seq.append(d)
    return seq
def verify(a,b,mode='respiratory'):
    ct.attach(a);ct.attach(b)
    if mode=='respiratory':qct.check_pair(a[0],b[0])
    else:ct.validate(ct.record(a[0]),ct.record(b[0]),mode)
class RoutingTests(unittest.TestCase):
    def setUp(self):self.a,self.b=headers('INSP',1),headers('EXP',2)
    def test_explicit_breath(self):
        for a,b in [('吸气相','呼气相'),('INSPIRATORY','EXPIRATORY'),('inspiration','expiration')]:
            verify(headers(a,1),headers(b,2))
    def test_generic_and_reversed(self):
        for x,y in [('INSP','Lung'),('EXP','INSP'),('Lung','Med'),('INSP EXP','EXP'),('INSP ART','EXP')]:
            with self.assertRaises(ValueError):verify(headers(x,1),headers(y,2))
    def test_time(self):
        for v in ['101101.9','', '101099','abc']:
            with self.assertRaises(ValueError):verify(self.a,headers('EXP',2,v))
    def test_contrast(self):
        for label in ['Arterial','静脉期','动脉期','阶段 增强','CTA','PVP','VenousPhase','dual energy','70 keV','Post contrast','Delayed']:
            with self.subTest(label=label),self.assertRaises(ValueError):verify(self.a,headers('EXP '+label,2))
    def test_hidden_markers(self):
        for k,v in [('ContrastBolusAgent','Contrast'),('ContrastBolusVolume','40'),('StudyDescription','胸部增强'),('ProtocolName','CTPA'),('ImageType',['ORIGINAL','AXIAL','VENOUS']),('MultienergyCTAcquisition','YES')]:
            b=headers('EXP',2);setattr(b[-1],k,v)
            with self.assertRaises(ValueError):verify(self.a,b)
    def test_mismatch(self):
        for k,v in [('StudyInstanceUID','2.25.99'),('PatientID','X'),('SeriesInstanceUID','2.25.101'),('AcquisitionNumber',1),('AcquisitionDate','20260101')]:
            b=headers('EXP',2)
            for h in b:setattr(h,k,v)
            with self.assertRaises(ValueError):verify(self.a,b)
    def test_contrast_order(self):
        verify(headers('Arterial',1),headers('Venous',2),'contrast')
        verify(headers('Venous',1),headers('Delayed',2),'contrast')
        with self.assertRaises(ValueError):verify(headers('Venous',1),headers('Arterial',2),'contrast')
    def test_energy(self):
        a,b=headers('Venous mixed',1),headers('Venous high energy',2)
        with self.assertRaises(ValueError):verify(a,b,'spectral')
        for d,e in zip(a,b):
            e.AcquisitionNumber=1;e.AcquisitionTime=d.AcquisitionTime
        verify(a,b,'spectral')
        with self.assertRaises(ValueError):verify(a,b)
        for d in b:d.FrameOfReferenceUID='2.25.23'
        with self.assertRaises(ValueError):verify(a,b,'spectral')
    def test_route_injection(self):
        for req in [dict(workflow='contrast',exp='e'),dict(workflow='single',exp='e'),dict(workflow='spectral',exp='e',other='b'),dict(workflow='respiratory',other='b')]:
            with self.assertRaises(ValueError):qct.run(dict(insp='a',**req))
    def test_preflight_and_calculation(self):
        for pre in [False,True]:
            with patch('qct.pp.read_series',side_effect=[(None,headers('动脉期',1)[0],{}),(None,headers('静脉期',2)[0],{})]),patch('qct.register_images') as reg,patch('qct.auto.model') as model:
                with self.assertRaisesRegex(ValueError,'禁止吸呼'):qct.run(dict(insp='a',exp='v',preflightOnly=pre,paired=True))
                reg.assert_not_called();model.assert_not_called()
if __name__=='__main__':unittest.main()
