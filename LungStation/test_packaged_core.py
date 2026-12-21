"""Exercise the application modules with the embedded interpreter and local fixtures."""
import json,sys,os,unittest
from pathlib import Path
from unittest.mock import Mock
root=Path(__file__).resolve().parent
os.chdir(root)
os.environ['LUNG_RESULTS']=str(root/'results')
sys.path.append(str(root))
import segment,automatic,qct,pipeline_qc,preprocess,slice_cache,faceatlas.server
import numpy as np,SimpleITK as sitk
class RuntimeChecks(unittest.TestCase):
    def test_embedded(self):
        resources=Path(sys.executable).parent.parent
        self.assertEqual(sys.flags.isolated,1)
        import site
        self.assertEqual(sys.flags.no_site,1)
        self.assertEqual(sys.flags.ignore_environment,1)
        self.assertNotIn(site.getusersitepackages(),sys.path)
        for path in sys.path:
            if Path(path)!=root:self.assertTrue(Path(path).is_relative_to(resources),path)
        for mod in (qct,automatic,pipeline_qc,preprocess,slice_cache,segment,faceatlas.server,np,sitk):
            self.assertTrue(Path(mod.__file__).is_relative_to(resources),mod.__file__)
        self.assertTrue(hasattr(sitk.Image(),'IsSameImageGeometryAs'))
    def test_driver_unavailable(self):
        torch=Mock()
        torch.__version__='2.11.0+cu128'
        torch._C._cuda_getArchFlags.return_value='sm_86 sm_120'
        torch.cuda.device_count.return_value=1
        torch.cuda.get_device_properties.side_effect=RuntimeError('driver unavailable')
        torch.cuda.is_available.return_value=False
        self.assertEqual(segment.pick_device(torch,'auto'),'cpu')
        torch.cuda.is_available.return_value=True

        self.assertEqual(segment.pick_device(torch,'auto'),'cpu')
        torch.reset_mock()
        self.assertEqual(segment.pick_device(torch,'cpu'),'cpu')
        torch.cuda.is_available.assert_not_called()
    def test_local_assets(self):
        base=Path(automatic.__file__).parent
        cfg=json.loads((base/'models.json').read_text())
        self.assertEqual((base/cfg['python']).resolve(),Path(sys.executable))
        for tid in [117,297]:
            f,=(base/cfg['weights']).glob('Dataset%d_*/*/fold_0/checkpoint_final.pth'%tid)
            self.assertGreater(f.stat().st_size,100000000)
        self.assertFalse((base/'results').exists())
    def test_alternative_archives(self):
        for i in range(1,7):
            for variant in ['native','mapped','normalized']:
                obj=qct.sample('CASE_%02d'%i,variant)
                self.assertEqual(len(obj['data']),8)
                self.assertGreater(len(obj['branches']),0)
if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromNames(['__main__','test_preprocess','test_qct','test_grid_study','test_auto','test_boundary16','test_contour17'])
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
