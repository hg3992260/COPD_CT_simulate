import base64,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np,SimpleITK as sitk
import contour_edits as e, slice_cache, qct

class Contours(unittest.TestCase):
    def setUp(self):
        self.labels=np.zeros((10,26,36),dtype='u1')
        for n in range(5):self.labels[2:8,4:21,3+n*6:8+n*6]=n+1
        self.hu=np.where(self.labels,-880,-991).astype('f')
        self.img=sitk.GetImageFromArray(self.hu)
        self.support=np.ones_like(self.labels)
        self.key=e.fingerprint(self.img,'123',self.hu,self.labels)
        self.change=dict(key=self.key,format=e.FORMAT,runs=[[3,3*36+3,5,0,1],[5,4*36+3,4,1,0],[6,4*36+3,1,1,2]])
    def test_bound_to_original(self):
        self.assertNotEqual(self.key,e.fingerprint(self.img,'456',self.hu,self.labels))
        self.assertNotEqual(self.key,e.fingerprint(self.img,'123',self.hu+1,self.labels))
        self.assertNotEqual(self.key,e.fingerprint(self.img,'123',self.hu,self.labels+1))
        self.img.SetSpacing([1,2,3])
        self.assertNotEqual(self.key,e.fingerprint(self.img,'123',self.hu,self.labels))
    def test_fail_closed(self):
        row=self.change['runs'][0]
        self.support[7,0,0]=0
        def bad(req):
            with self.assertRaises(ValueError):e.apply(self.labels,self.support,req,self.key,2,8)
        for m in [None,{},dict(self.change,key='wrong'),dict(self.change,format='new')]:bad(m)
        for rows in [[row,row],[[7,0,1,0,2]],[[1,0,1,0,1]],[[8,0,1,0,1]],[[2,-1,2,0,3]],[[4,0,999,0,2]],[[4,0,1,3,0]],[[4,0,1,0,6]],[[4,0,1,0,True]]]:
            bad(dict(self.change,runs=rows))
        bad(dict(self.change,runs=[[z,y*36+3,5,1,0] for z in range(2,8) for y in range(4,21)]))
    def test_scope_and_immutability(self):
        base=self.labels.copy()
        smooth=base.copy();smooth[2,3,3]=1
        qc=dict(warnings=[],refinement={'factor':2})
        edited,show,info=e.revise(self.img,dict(SeriesInstanceUID='123'),self.hu,self.labels,smooth,sitk.GetImageFromArray(self.support),qc,self.change,2,8)
        self.assertEqual(qc['manualContour']['slices'],[4,6,7])
        self.assertEqual(qc['manualContour']['voxels'],10)
        self.assertAlmostEqual(qc['manualContour']['deltaML'],.001)
        self.assertEqual(info,self.change)
        self.assertEqual(show[2,3,3],1)
        np.testing.assert_array_equal(edited[3:],show[3:])
        np.testing.assert_array_equal(self.labels,base)
        np.testing.assert_array_equal(smooth[3:],base[3:])
    def test_transport(self):
        for refine in [False,True]:
            with tempfile.TemporaryDirectory() as path:
                maps=dict(Lobes=self.labels)
                if refine:maps.update(Lobes=self.labels*0,RawLobes=self.labels)
                info=slice_cache.save(path,self.hu,maps,[1,1,1],3)
                raw=base64.b64decode(slice_cache.render(Path(path),info,'Contour',0,3,''))
                self.assertEqual(raw,self.hu[3].tobytes()+self.labels[3].tobytes())
    def test_comparison_mask_policy(self):
        from test_ct_routes import headers
        import ct_routes
        for mode in ['spectral','contrast']:
            if mode=='spectral':
                first,second=headers('Venous mixed',1),headers('Venous high energy',2)
                for a,b in zip(first,second):
                    b.AcquisitionNumber=a.AcquisitionNumber
                    b.AcquisitionTime=a.AcquisitionTime
            else:first,second=headers('Arterial',1),headers('Venous',2)
            ct_routes.attach(first);ct_routes.attach(second)
            def source(folder,*args):
                return self.img,(first if folder=='a' else second)[0],dict(scanner='',kernel='',algorithm='',warnings=[],thickness=1)
            def model(*args,**kwargs):
                return np.where(self.labels,self.labels+9,0),np.zeros_like(self.labels)
            with patch('qct.pp.read_series',side_effect=source),patch('qct.auto.model',side_effect=model),patch('qct.auto.analyze',return_value=[]),patch('qct.refine',side_effect=lambda *args,**kwargs:self.labels.copy()),patch('qct.register_images') as reg:
                p=dict(insp='a',other='b',workflow=mode,profile='native')
                base=qct.run(p)
                edited=qct.run(dict(p,correction=dict(base['editor'],runs=self.change['runs'])))
                self.assertAlmostEqual(edited['data']['whole_lung']['TLV']-base['data']['whole_lung']['TLV'],.001)
                delta=edited['comparisonData']['whole_lung']['TLV']-base['comparisonData']['whole_lung']['TLV']
                self.assertAlmostEqual(delta,.001 if mode=='spectral' else 0)
                self.assertNotIn('manualContour',edited['qc']['other'])
                reg.assert_not_called()
    def test_recompute(self):
        def source(*args):
            return self.img,dict(SeriesInstanceUID='123'),dict(scanner='',kernel='',algorithm='',warnings=[],thickness=1)
        def model(*args,**kwargs):
            return np.where(self.labels,self.labels+9,0),np.zeros_like(self.labels)
        with patch('qct.pp.read_series',side_effect=source),patch('qct.auto.model',side_effect=model),patch('qct.auto.analyze',return_value=[]),patch('qct.refine',side_effect=lambda *args,**kwargs:self.labels.copy()),patch('qct.check_pair'),patch('qct.register_images',return_value=sitk.Transform(3,sitk.sitkIdentity)) as reg:
            for dual in [False,True]:
                p=dict(insp='a',profile='native',refineLobes=dual,exp='b' if dual else '')
                base=qct.run(p)
                edited=qct.run(dict(p,correction=self.change))
                if dual:
                    fixed=sitk.GetArrayFromImage(reg.call_args.kwargs['fixed_mask'])
                    self.assertEqual(fixed[3,3,3],1)
                    self.assertEqual(fixed[5,4,3],0)
                self.assertEqual(edited['qc']['insp']['quantificationMask'],'manual')
                self.assertAlmostEqual(edited['data']['whole_lung']['TLV']-base['data']['whole_lung']['TLV'],.001)
                self.assertAlmostEqual(edited['data']['whole_lung']['LAAvol'],.005)
                restored=qct.run(dict(p,correction=dict(self.change,runs=[])))
                self.assertEqual(restored['data'],base['data'])
                self.assertEqual(restored['editor'],base['editor'])
