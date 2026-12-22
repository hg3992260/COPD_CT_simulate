"""Model identity, native masks, fixed registration and reference-only overlays."""
import base64,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import SimpleITK as sitk
import qct,slice_cache

class ModelChoice(unittest.TestCase):
    def setUp(self):
        self.base=np.zeros((12,30,42),'u1')
        for i in range(5):self.base[1:11,6:24,3+i*7:9+i*7]=i+1
        self.fine=self.base.copy()
        self.fine[2:9,5,3:9]=1
        self.fine[6,7,4]=2
        self.smooth=self.base.copy()
        self.smooth[6,4,3:9]=1
        hu=np.full(self.base.shape,-840,'f')
        hu[:,5]=-960
        self.img=sitk.GetImageFromArray(hu)
    def run_case(self,mode='fast',primary='fast',smooth=False,exp=False,correction=None,**extra):
        def source(*args):
            return self.img,{},dict(scanner='',kernel='',algorithm='',warnings=[],thickness=1)
        def loader(img,a,prepared=None,*,anatomy_only=False,fine=False):
            lab=self.fine if fine else self.base
            atlas=np.where(lab,lab+9,0)
            return atlas if anatomy_only else (atlas,np.zeros_like(lab))
        p=dict(insp='source',profile='native',refineLobes=smooth,exp='exp' if exp else '',
               lobeMode=mode,lobePrimary=primary,correction=correction,**extra)
        with patch('qct.pp.read_series',side_effect=source),patch('qct.auto.analyze',return_value=[]),patch('qct.refine',return_value=self.smooth.copy()),patch('qct.check_pair'),patch('qct.register_images',return_value=sitk.Transform(3,sitk.sitkIdentity)) as reg:
            result=qct.run(p,model_loader=loader)
            self.assertEqual(reg.call_count,int(exp))
            return result
    def test_mode(self):
        self.assertEqual(qct.lobe_plan({})['model'],297)
        self.assertEqual(qct.lobe_plan(dict(lobeMode='fine'))['model'],291)
        self.assertIsNone(qct.lobe_plan(dict(auto=False)))
        for p in [dict(lobeMode='bad'),dict(lobeMode='dual',lobePrimary='both')]:
            with self.assertRaises(ValueError):qct.lobe_plan(p)
    def test_both_orders(self):
        a,b=self.run_case(),self.run_case('fine')
        self.assertIsNone(b['modelBoundary'])
        self.assertNotEqual(a['data'],b['data'])
        for primary,l,r in [('fast',a,b),('fine',b,a)]:
            dual=self.run_case('dual',primary,True)
            self.assertEqual(dual['data'],l['data'])
            self.assertEqual(dual['modelBoundary']['data'],r['data'])
            self.assertNotEqual(dual['boundary']['data'],r['data'])
            self.assertEqual(dual['editor']['key'],l['editor']['key'])
            db=dual['modelBoundary']
            self.assertEqual(db['counts'][-1],1)
            self.assertAlmostEqual(db['deltaPP'],sum(s['pp'] for s in db['slices']))
            self.assertAlmostEqual(db['dice'],2*((self.base>0)&(self.fine>0)).sum()/((self.base>0).sum()+(self.fine>0).sum()))
    def test_editor_keeps_reference(self):
        before=self.run_case('dual')
        correction=dict(before['editor'],runs=[[5,7*42+4,1,1,0]])
        changed=self.run_case('dual',correction=correction)
        self.assertEqual(before['modelBoundary']['data'],changed['modelBoundary']['data'])
        self.assertNotEqual(before['data'],changed['data'])
        with self.assertRaises(ValueError):self.run_case('dual','fine',correction=correction)
        self.fine=self.base.copy()
        self.assertNotEqual(self.run_case('fine')['editor']['key'],before['editor']['key'])
    def test_respiratory_registration(self):
        for mode in ('fast','fine'):
            a=self.run_case(mode,exp=True)
            d=self.run_case('dual',mode,True,True)
            self.assertIn('fSAD',a['data']['whole_lung'])
            self.assertEqual(a['data'],d['data'])
            self.assertEqual(a['pics']['PRM'],d['pics']['PRM'])
    def test_contrast_and_spectral_are_separate_from_models(self):
        with patch('qct.ct.validate'),patch('qct.ct.record'):
            for workflow in ('contrast','spectral'):
                req=dict(workflow=workflow,other='paired')
                fast=self.run_case('fast',**req)
                fine=self.run_case('fine',**req)
                dual=self.run_case('dual',**req)
                self.assertEqual(dual['comparisonData'],fast['comparisonData'])
                self.assertEqual(dual['data'],fast['data'])
                self.assertEqual(dual['modelBoundary']['data'],fine['data'])
                self.assertEqual(dual['modelBoundary']['otherData'],fine['comparisonData'])
                self.assertNotIn('PRM',dual['pics'])
    def test_compare_without_smoothing(self):
        for smooth in (False,True):
            with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,LUNG_VIEW=tmp):
                r=self.run_case('dual',smooth=smooth,start=3,end=10)
                self.assertEqual(len(r['modelBoundary']['slices']),8)
                blob=base64.b64decode(slice_cache.render(Path(tmp),r['stack'],'ModelBoundary',0,6,''))
                coded=np.frombuffer(blob,dtype='u1',offset=self.base[6].size*4).reshape(self.base[6].shape)
                np.testing.assert_array_equal(coded%6,self.base[6])
                np.testing.assert_array_equal(coded//6,self.fine[6])
                self.assertEqual(bool(r['boundary']),smooth)

if __name__=='__main__':unittest.main()
