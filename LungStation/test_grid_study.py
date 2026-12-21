import unittest
import numpy as np
import SimpleITK as s
from grid_compare import collect,read,base
from density_protocol import transfer,audit
class MappingTests(unittest.TestCase):
 def test_mapping(self):
    raw=s.Image([40,42,44],s.sitkFloat32)
    raw.SetOrigin([-10.,-6.,50.]);raw.SetSpacing([.5,.5,.5])
    std=s.Image([22,24,26],s.sitkFloat32)
    std.SetOrigin([-11.,-7.,49.])
    atlas=np.zeros((26,24,22),'u1')
    atlas[4:15,4:10,2:11]=10
    atlas[4:15,4:10,11:15]=14
    support=s.Image(std.GetSize(),s.sitkUInt8)+1
    support.CopyInformation(std)
    valid=s.Image(raw.GetSize(),s.sitkUInt8)+1;valid.CopyInformation(raw)
    valid[10,10,10]=0
    mapped=transfer(raw,std,atlas,support,valid)
    self.assertEqual(set(np.unique(mapped)),{0,1,5})
    self.assertEqual(mapped[10,10,10],0)
    self.assertEqual(mapped[10,10,11],1)
    self.assertEqual(mapped[10,10,22],5)
    self.assertEqual(mapped[0,0,0],0)
 def test_strict_threshold(self):
    hu=np.array([-951,-950,-949,-990])
    orig=np.array([1,1,0,0]);new=np.array([1,1,1,1])
    r=audit(hu,orig,new,[1,1,1])
    self.assertEqual(r['nativeLAA'],50)
    self.assertEqual(r['delta_pp'],0)
    self.assertEqual(r['gainedLowML'],.001)
 def test_mode_guard(self):
    import pipeline_qc
    for opts in [dict(auto=False),dict(profile='fine'),dict(profile='native'),dict(policy='bands')]:
        with self.assertRaises(ValueError):pipeline_qc.plan(dict(opts,mode='mapped'),{})
    with self.assertRaises(ValueError):pipeline_qc.plan(dict(mode='mapped'),{'exp':None})
 @unittest.skipUnless(base.is_dir(), 'requires local grid analysis outputs')
 def test_complete_study(self):
    data=collect()
    self.assertEqual(len(data['summary']),167)
    self.assertEqual(len(data['factors']),6)
    for f in data['factors']:
        self.assertAlmostEqual(f['up']-f['down'],f['nearest']-f['both'])
        self.assertLess(abs(f['mapped_delta']),abs(f['grid_delta']))
        self.assertLess(abs(f['mapped_delta']),.5)
        self.assertTrue(read(base/f['case']/'checks.json')['valid'])
if __name__=='__main__':unittest.main()
