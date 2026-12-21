# -*- coding: utf-8 -*-
"""03_vessels.py - lung vessel segmentation + CSA-binned volumes (BV1/BV5/BV5-10/BV10-15/TBV)."""
import os, json
import numpy as np, SimpleITK as sitk
from scipy import ndimage as ndi
from skimage.morphology import skeletonize

DATA = os.environ.get("LUNG_VESSEL_INPUT", "data")
OUT = os.environ.get("LUNG_VESSEL_OUTPUT", DATA)

def load(name):
    img = sitk.ReadImage(os.path.join(DATA, f"{name}_ct.nii.gz"))
    vol = sitk.GetArrayFromImage(img).astype(np.float32)
    sp = img.GetSpacing()                     # x,y,z
    return vol, (sp[2], sp[1], sp[0])          # z,y,x

def lung_envelope(lung, body=None):
    # per-slice (2D) envelope: fills the parenchyma+vessel region without bridging the
    # mediastinum along z (voxel-unit 3D closing would depend on slice thickness).
    env = np.zeros_like(lung)
    for z in range(lung.shape[0]):
        s = ndi.binary_closing(lung[z], np.ones((3,3)))
        env[z] = ndi.binary_fill_holes(s)
    if body is not None:
        env &= body
    return env

def vessel_mask(vol, env, hu_thr=-500):
    m = (vol > hu_thr) & env
    # remove tiny noise specks
    lab, n = ndi.label(m)
    sizes = ndi.sum(m, lab, range(1, n+1))
    keep_ids = np.nonzero(sizes >= 30)[0] + 1
    m = np.isin(lab, keep_ids)
    return m

def csa_stats(mask, spacing):
    """skeleton + EDT -> per-skeleton CSA; volume per bin (voxel-wise assignment)."""
    dz, dy, dx = spacing
    edt = ndi.distance_transform_edt(mask, sampling=(dz, dy, dx))
    skel = skeletonize(mask)
    # radius at skeleton points; CSA = pi r^2 (mm^2)
    r = edt[skel]
    csa_sk = np.pi * r**2
    # assign every vessel voxel to nearest skeleton voxel label
    sk_idx = np.nonzero(skel)
    lab_sk = np.zeros(mask.shape, np.int32)
    lab_sk[sk_idx] = np.arange(1, len(r)+1)
    # nearest-neighbour skeleton label map
    _, inds = ndi.distance_transform_edt(~skel, sampling=(dz,dy,dx), return_indices=True)
    nearest = lab_sk[tuple(inds)]
    vox_ml = dz*dy*dx/1000.0
    volmap = mask & (nearest > 0)
    labels = nearest[volmap]
    vols_by_sk = np.bincount(labels, minlength=len(r)+1)[1:] * vox_ml
    csa_by_sk = csa_sk
    # bins by CSA of the skeleton voxel
    bins = {"BV1": csa_by_sk < 1.0,
            "BV1_5": (csa_by_sk >= 1.0) & (csa_by_sk < 5.0),
            "BV5_10": (csa_by_sk >= 5.0) & (csa_by_sk < 10.0),
            "BV10_15": (csa_by_sk >= 10.0) & (csa_by_sk < 15.0),
            "BV15p": csa_by_sk >= 15.0,
            "BV5cum": csa_by_sk < 5.0}
    out = {k: float(vols_by_sk[v].sum()) for k,v in bins.items()}
    out["TBV"] = float(vols_by_sk.sum())
    out["n_skeleton_vox"] = int(len(r))
    out["csa_median"] = float(np.median(csa_by_sk)) if len(r) else 0.0
    return out, edt, skel
