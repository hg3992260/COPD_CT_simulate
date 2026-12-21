import unittest
import numpy as np
from pathlib import Path
import json
from cohort import cohort
from trees import vascular,plane
from automatic import affine
import SimpleITK as s

class AutomaticTests(unittest.TestCase):
 def test_bin_resolution(self):
    m=np.zeros((24,24,24),np.uint8)
    m[3:20,6:9,6:9]=3;m[3:20,16,16]=4
    d={'TLV':10}
    vascular(m,m>0,np.ones(3),d)
    self.assertNotIn('BV1',d)
    self.assertAlmostEqual(d['TBV'],np.count_nonzero(m)/1000)
    self.assertAlmostEqual(d['TBV'],d['BV5']+d['BV510']+d['BV1015']+d['BV15plus'])
 def test_contour(self):
    z,y,x=np.indices((30,70,70))
    a=(x-35)**2+(y-35)**2
    lum=a<100
    out=plane(lum,(a>=100)&(a<144),np.array([15,35,35]),np.array([1,0,0]),np.ones(3)*.25,lum&False)
    self.assertAlmostEqual(out[0],lum[15].sum()/16)
    self.assertAlmostEqual(out[3],100*out[1]/(out[0]+out[1]))
    self.assertGreater(out[5],0)
    self.assertIsNone(out[4])
 def test_affine(self):
    img=s.Image([3,4,5],s.sitkUInt8);img.SetSpacing([.6,.7,1]);img.SetOrigin([10,20,30])
    np.testing.assert_allclose(affine(img)@[1,1,1,1],[-10.6,-20.7,31,1])
 @unittest.skipUnless(cohort.is_dir(), 'requires the local six-case archive')
 def test_complete(self):
    paths=list(cohort.glob('CASE_*'))
    self.assertEqual(len(paths),6)
    for p in paths:
        r=json.loads((p/'result.json').read_text(encoding='utf8'))
        self.assertTrue(r['batch'])
        d=r['data']['whole_lung']
        self.assertEqual(set(r['pics']),{'LAA','Lobes','Tree'})
        self.assertFalse(set(d)&{'BV1','fSAD','EE','PiSlope','V'})
        self.assertEqual(d['Nfit'],sum(6<=b['Pi']<=20 for b in r['branches']))
        self.assertAlmostEqual(d['Pi10'],d['Slope']*10+d['Intercept'])
        self.assertGreater(d['Nbranch'],0)
        self.assertEqual(len(r['data']),8)
        self.assertEqual(len(d),60+('Noise' in d))

if __name__=='__main__':unittest.main()
