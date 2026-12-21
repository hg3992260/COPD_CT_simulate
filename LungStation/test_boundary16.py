import os,base64,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np,SimpleITK as sitk
import qct,slice_cache
from boundary_analysis import compare_labels

class MaskSeparation(unittest.TestCase):
    def setUp(self):
        shape=(10,26,36)
        self.a=np.zeros(shape,'u1')
        for n in range(5):self.a[2:8,4:21,3+n*6:8+n*6]=n+1
        self.b=self.a.copy()
        self.b[4:7,3,3:8]=1
        self.b[5,8,13]=0
        self.b[5,8,16]=2
        self.hu=np.full(shape,-890,'f')
        self.hu[:,3]=-980
        self.hu[5,8,13]=-950
        self.ct=sitk.GetImageFromArray(self.hu)
    def test_layers(self):
        d=compare_labels(self.ct,self.hu,self.a,self.b,slice(4,7),list(range(10,0,-1)))
        self.assertEqual([r['instance'] for r in d['slices']],[6,5,4])
        self.assertEqual(d['counts'][4:],[15,15,1,0,1])
        self.assertAlmostEqual(sum(r['pp'] for r in d['slices']),d['deltaPP'])
        self.assertAlmostEqual(d['volumePP']+d['lowPP'],d['deltaPP'])
    def measure(self,enable,exp=False):
        def source(*args):
            return self.ct,{},dict(scanner='',kernel='',algorithm='',warnings=[],thickness=1)
        def model(*args,**kwargs):
            return np.where(self.a,self.a+9,0),np.zeros_like(self.a)
        with patch('qct.pp.read_series',side_effect=source),patch('qct.auto.model',side_effect=model) as network,patch('qct.auto.analyze',return_value=[]),patch('qct.refine',return_value=self.b.copy()),patch('qct.check_pair'),patch('qct.register_images',return_value=sitk.Transform(3,sitk.sitkIdentity)) as reg:
            r=qct.run(dict(insp='a',profile='native',refineLobes=enable,exp='b' if exp else ''))
            self.assertEqual(network.call_count,2 if exp else 1)
            self.assertEqual(reg.call_count,int(exp))
            return r
    def test_primary_invariance(self):
        for dual in [False,True]:
            raw=self.measure(False,dual)
            result=self.measure(True,dual)
            self.assertEqual(raw['data'],result['data'])
            self.assertIsNone(raw['boundary'])
            self.assertGreater(result['boundary']['data']['whole_lung']['LAA'],result['data']['whole_lung']['LAA'])
            self.assertEqual(raw['pics']['Lobes'],result['pics']['RawLobes'])
            self.assertEqual(raw['pics']['LAA'],result['pics']['LAA'])
    def test_slice_serialization(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)
            info=slice_cache.save(root,self.hu,dict(Lobes=self.b,RawLobes=self.a),(1,1,1),5)
            raw=base64.b64decode(slice_cache.render(path,info,'Boundary',0,5,''))
            n=self.hu[5].size
            np.testing.assert_array_equal(np.frombuffer(raw,'<f4',n),self.hu[5].ravel())
            arr=np.frombuffer(raw,'u1',offset=4*n)
            np.testing.assert_array_equal(arr%6,self.a[5].ravel())
            np.testing.assert_array_equal(arr//6,self.b[5].ravel())
if __name__=='__main__':unittest.main()
