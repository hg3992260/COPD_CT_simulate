import numpy as np,SimpleITK as sitk,unittest
import density_protocol as dp
from lobe_refine import refine

def sphere(n,spacing):
    image=sitk.Image((n,n,n),sitk.sitkUInt8)
    image.SetSpacing((spacing,)*3)
    image.SetOrigin((-(n-1)*spacing/2,)*3)
    xyz=(np.arange(n)-(n-1)/2)*spacing
    d2=sum((c-o)**2 for c,o in zip(np.ix_(xyz,xyz,xyz),(.17,-.2,.31)))
    return image,(d2<12.1**2),np.sqrt(d2)

class BoundaryChecks(unittest.TestCase):
    def test_sphere(self):
        source,seg,_=sphere(40,1)
        target,truth,distance=sphere(100,.4)
        atlas=seg.astype('u1')*10
        valid=target+1
        before=dp.transfer(target,source,atlas,source+1,valid)
        hu=np.where(truth,-900,-1000)
        original=hu.copy()
        stats={}
        after=refine(hu,before,target,valid,stats,source,atlas,source+1)
        np.testing.assert_array_equal(hu,original)
        def metrics(x):
            z,y,t=np.nonzero(x)
            radius=distance[z,y,t]
            outer=np.where(x>0,distance,0).max(axis=0)
            return (int(np.count_nonzero(x!=truth)),float(np.std(outer[outer>10.5])))
        a,b=metrics(before),metrics(after)
        print("Sphere disagreement voxels and radial SD (mm)",a,b)
        self.assertLess(b[0],a[0])
        self.assertLess(b[1],a[1])
    def test_labels_support(self):
        img,seg,_=sphere(40,1)
        valid=img+1
        valid[18,18,18]=0
        before=np.where(seg,np.where(np.indices(seg.shape)[1]<20,1,5),0).astype('u1')
        q={}
        out=refine(np.zeros_like(seg),before,img,valid,q)
        self.assertEqual(set(np.unique(out)),{0,1,5})
        self.assertEqual(out[18,18,18],0)
        self.assertEqual(q['refinement']['samples'],8)
if __name__=='__main__':unittest.main()
