import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import SimpleITK as sitk
import qct
from airway import sections
class TestQCT(unittest.TestCase):
 def test_prm(self):
    np.testing.assert_array_equal(qct.prm(np.array([-950,-950,-951,-951]),np.array([-856,-857,-857,-856])),[1,2,3,4])
 def test_laa(self):
    a=np.array([[[-950,-951,-960,-400]]])
    d=qct.stats(a,a<0,0.002)
    self.assertEqual(d['LAA'],50)
    self.assertEqual(d['LAAvol'],0.004)
 def test_pair(self):
    from test_ct_routes import headers
    a,b=headers('INSP',1),headers('EXP',2,'101101')
    qct.ct.attach(a)
    qct.ct.attach(b)
    with patch('qct.pp.read_series',side_effect=[(None,a[0],{}),(None,b[0],{})]):
        with self.assertRaisesRegex(ValueError,'采集时间'):
            qct.run(dict(insp='a',exp='b'))
 @unittest.skipUnless((qct.root.parent.parent/'吸气').is_dir() and (qct.root.parent.parent/'呼气').is_dir(), 'requires local paired scans')
 def test_local_pair(self):
    with self.assertRaisesRegex(ValueError,'采集时间'):qct.run(dict(insp='../吸气',exp='../呼气'))
 @unittest.skipUnless(qct.root.is_dir(), 'requires the local legacy archive')
 def test_samples(self):
    for j in range(1,7):
        data=qct.sample('CASE_0'+str(j))['data']
        self.assertEqual(len(data),8)
        self.assertAlmostEqual(data['whole_lung']['TLV'],sum(data[k]['TLV'] for k in qct.regions[3:]))
 def test_airway(self):
    lum=np.zeros((8,20,20),bool);lum[:,8:12,8:12]=True
    rows=sections(lum,qct.ndi.binary_dilation(lum)&~lum,(1,1,1),0,{})
    self.assertEqual(rows[0]['LA'],16)
 def test_registration(self):
    a=np.zeros((32,64,64),'f')
    a[5:25,10:50,10:50]=-850
    img=sitk.GetImageFromArray(a)
    with patch('qct.pp.read_series',side_effect=lambda *args:(img,{},dict(scanner='',kernel='',algorithm='',warnings=[],thickness=1))),patch('qct.check_pair'):
        result=qct.run(dict(insp='i',exp='e',auto=False,profile='native',meshLevel=3))
        self.assertEqual(result['qc']['insp']['mesh'],[2,2,2])
        self.assertEqual(result['qc']['insp']['volumeChange']['trappedML'],0)
        self.assertAlmostEqual(result['data']['whole_lung']['V'],100,places=3)
        self.assertEqual(len(result['pics']['PRM']),3)
if __name__=='__main__':unittest.main()
