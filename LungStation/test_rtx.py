"""Hardware-independent routing tests and optional numerical device validation."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import unittest
from gpu_runtime import probe,compatible,release_check
def runtime(*caps,flags='sm_75 sm_80 sm_86 sm_90 sm_100 sm_120'):
    cuda=Mock()
    cuda.is_available.return_value=bool(caps)
    cuda.device_count.return_value=len(caps)
    cuda.get_device_properties.side_effect=lambda i:NS(major=caps[i][0],minor=caps[i][1],name='GPU '+str(i),total_memory=8*1024**3)
    return NS(cuda=cuda,_C=NS(_cuda_getArchFlags=lambda:flags),__version__='test',version=NS(cuda='12.8'))
class RTXTests(unittest.TestCase):
    def test_targets(self):
        for cc,arch in [((8,6),'sm_86'),((8,9),'sm_86'),((12,0),'sm_120')]:
            check=Mock()
            result=probe(runtime(cc),check=check)
            self.assertEqual(result['arch'],arch)
            self.assertEqual(result['device'],'gpu')
            check.assert_called_once()
    def test_legacy(self):
        old=runtime((12,0),flags='sm_75 sm_86 sm_90')
        self.assertRaises(RuntimeError,release_check,old)
        self.assertEqual(probe(old,check=Mock())['device'],'cpu')
    def test_missing_driver(self):
        self.assertEqual(probe(runtime())['device'],'cpu')
    def test_disable(self):
        t=runtime((8,6))
        self.assertEqual(probe(t,'cpu')['device'],'cpu')
        t.cuda.is_available.assert_not_called()
    def test_error(self):
        self.assertEqual(probe(runtime((12,0)),check=Mock(side_effect=RuntimeError('no kernel image')))['device'],'cpu')
    def test_second_card(self):
        check=Mock(side_effect=[RuntimeError('CUDA unavailable'),None])
        result=probe(runtime((8,6),(12,0)),check=check)
        self.assertEqual(result['device'],'gpu')
        self.assertEqual(result['index'],1)
    def test_no_cross_major(self):
        self.assertIsNone(compatible(['sm_89','sm_90','sm_120'],(8,6)))
        self.assertIsNone(compatible(['sm_90','sm_100'],(12,0)))
    def test_exact(self):
        self.assertEqual(compatible(['sm_80','sm_86','sm_89'],(8,9)),'sm_89')
if __name__=='__main__':unittest.main()
