#!/usr/bin/env python3
"""Headless run of lung volume change computation — with path fix."""
import os, sys, glob, tempfile
import numpy as np
import SimpleITK as sitk
import pydicom
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

INSP_DIR = os.environ.get('LUNG_INSP', '吸气')
EXP_DIR = os.environ.get('LUNG_EXP', '呼气')
# Use temp dir to avoid NIfTI C library Unicode path issues on Windows
NIFTI_OUT = os.path.join(tempfile.gettempdir(), 'lung_vc_nifti')
PNG_OUT = os.environ.get('LUNG_OUTPUT', 'output')
os.makedirs(NIFTI_OUT, exist_ok=True)
os.makedirs(PNG_OUT, exist_ok=True)

def log(msg):
    print(f"[{np.datetime64('now').item().strftime('%H:%M:%S')}] {msg}")

def get_dcm_meta(dicom_dir):
    dcm_files = sorted(glob.glob(os.path.join(dicom_dir, '*.dcm')))
    if not dcm_files:
        dcm_files = sorted([os.path.join(dicom_dir, f) for f in os.listdir(dicom_dir)
                           if os.path.isfile(os.path.join(dicom_dir, f))])
    ds = pydicom.dcmread(dcm_files[0], force=True)
    pid = str(getattr(ds, 'PatientID', 'UNKNOWN')).strip()
    thickness = str(getattr(ds, 'SliceThickness', '0'))
    instance_numbers = set()
    for f in dcm_files[:2000]:
        try:
            d = pydicom.dcmread(f, force=True, stop_before_pixels=True)
            ino = getattr(d, 'InstanceNumber', None)
            if ino is not None:
                instance_numbers.add(int(ino))
        except Exception:
            pass
    return {'patient_id': pid, 'slice_thickness': thickness,
            'num_slices': len(instance_numbers) if instance_numbers else len(dcm_files),
            'file_count': len(dcm_files)}

log("=== Validating DICOM pair ===")
im = get_dcm_meta(INSP_DIR)
em = get_dcm_meta(EXP_DIR)
log(f"Inspiratory: PID={im['patient_id']}, Slices={im['num_slices']}, Thickness={im['slice_thickness']} mm")
log(f"Expiratory:  PID={em['patient_id']}, Slices={em['num_slices']}, Thickness={em['slice_thickness']} mm")

log("=== Step 1: Loading CT volumes ===")
reader = sitk.ImageSeriesReader()
series_ids = reader.GetGDCMSeriesIDs(INSP_DIR)
reader.SetFileNames(reader.GetGDCMSeriesFileNames(INSP_DIR, series_ids[0]))
insp_img = reader.Execute()
log(f"Inspiratory: size={insp_img.GetSize()}, spacing={insp_img.GetSpacing()}")

series_ids = reader.GetGDCMSeriesIDs(EXP_DIR)
reader.SetFileNames(reader.GetGDCMSeriesFileNames(EXP_DIR, series_ids[0]))
exp_img = reader.Execute()
log(f"Expiratory:  size={exp_img.GetSize()}, spacing={exp_img.GetSpacing()}")

log("=== Step 2: Lung segmentation ===")
binary = sitk.BinaryThreshold(insp_img, lowerThreshold=-1000, upperThreshold=-400,
                               insideValue=1, outsideValue=0)
binary = sitk.BinaryMorphologicalOpening(binary, kernelRadius=[2, 2, 2])
binary = sitk.BinaryFillhole(binary)
connected = sitk.ConnectedComponent(binary)
relabel = sitk.RelabelComponent(connected, minimumObjectSize=1000)
lung_mask = sitk.BinaryThreshold(relabel, lowerThreshold=1, upperThreshold=2,
                                  insideValue=1, outsideValue=0)
lung_voxels = sitk.GetArrayFromImage(lung_mask).sum()
log(f"Lung mask: {lung_voxels} voxels")

log("=== Step 3: Apply lung mask to both CT volumes ===")
insp_lung   = sitk.Cast(insp_img, sitk.sitkFloat32)
exp_lung    = sitk.Cast(exp_img, sitk.sitkFloat32)
lung_mask_f = sitk.Cast(lung_mask, sitk.sitkFloat32)
insp_lung   = sitk.Multiply(insp_lung, lung_mask_f)
exp_lung    = sitk.Multiply(exp_lung, lung_mask_f)
fixed_mask  = sitk.Cast(lung_mask, sitk.sitkUInt8)
log(f"Lung-only volumes prepared; masked region: {lung_mask_f}")

log("=== Step 4: B-spline registration (lung-only) ===")
reg = sitk.ImageRegistrationMethod()
reg.SetMetricAsMeanSquares()
reg.SetOptimizerAsLBFGSB(gradientConvergenceTolerance=1e-5, numberOfIterations=100,
                          maximumNumberOfCorrections=5, maximumNumberOfFunctionEvaluations=1000,
                          costFunctionConvergenceFactor=1e+7)
reg.SetShrinkFactorsPerLevel(shrinkFactors=[4, 2])
reg.SetSmoothingSigmasPerLevel(smoothingSigmas=[2.0, 1.0])
reg.SetSmoothingSigmasAreSpecifiedInPhysicalUnits(True)
tx = sitk.BSplineTransformInitializer(insp_lung, [8, 8, 4])
reg.SetInitialTransform(tx, inPlace=False)
reg.SetMetricFixedMask(fixed_mask)
reg.SetInterpolator(sitk.sitkLinear)

def cmd_iter(method):
    log(f"  Iter {method.GetOptimizerIteration():3d}: metric={method.GetMetricValue():.6f}")
reg.AddCommand(sitk.sitkIterationEvent, lambda: cmd_iter(reg))

transform = reg.Execute(insp_lung, exp_lung)
log(f"Final metric: {reg.GetMetricValue():.6f}")

log("=== Step 5: Volume change map (J * 100) === ")
# Compute displacement field from B-spline transform
disp_field = sitk.TransformToDisplacementField(
    transform, sitk.sitkVectorFloat64,
    insp_lung.GetSize(), insp_lung.GetOrigin(),
    insp_lung.GetSpacing(), insp_lung.GetDirection())
disp_field = sitk.Cast(disp_field, sitk.sitkVectorFloat32)

# Jacobian determinant: J = det(I + ∇u)
jacobian = sitk.DisplacementFieldJacobianDeterminant(disp_field, useImageSpacing=True)

# Volume change % = J * 100  (aligned with Shima et al. Fig E1)
vol_change = jacobian * 100.0

# ── Apply lung mask: zero out all non-parenchyma voxels ──
vol_change_masked = sitk.Mask(vol_change, lung_mask, outsideValue=0.0, maskingValue=0.0)

# ── Parenchyma-only statistics ──
label_stats = sitk.LabelStatisticsImageFilter()
label_stats.Execute(vol_change, lung_mask)
parenchyma_voxel_volume = np.prod(insp_img.GetSpacing())  # mm³ per voxel
lung_volume_ml = (label_stats.GetCount(1) * parenchyma_voxel_volume) / 1000.0  # mL
log(f"Lung parenchyma volume: {lung_volume_ml:.1f} mL ({label_stats.GetCount(1)} voxels x "
    f"{parenchyma_voxel_volume:.2f} mm3/voxel)")
log(f"Parenchyma volume change (%): "
    f"min={label_stats.GetMinimum(1):.2f}, max={label_stats.GetMaximum(1):.2f}, "
    f"mean={label_stats.GetMean(1):.2f}, sigma={label_stats.GetSigma(1):.2f}")
log("  (100 = no change, <100 = contraction, >100 = expansion)")

log("=== Step 6: Saving results ===")

# Save NIfTI (masked, non-lung = 0)
sitk.WriteImage(vol_change_masked, os.path.join(NIFTI_OUT, 'volume_change.nii.gz'))
sitk.WriteImage(lung_mask, os.path.join(NIFTI_OUT, 'lung_mask.nii.gz'))
log(f"NIfTI saved to: {NIFTI_OUT}")

# Save PNG slices
vol_arr  = sitk.GetArrayFromImage(vol_change_masked)
mask_arr = sitk.GetArrayFromImage(lung_mask)

valid = mask_arr > 0
vmin = float(np.percentile(vol_arr[valid], 1))
vmax = float(np.percentile(vol_arr[valid], 99))
log(f"Display range: [{vmin:.1f}%, {vmax:.1f}%] (100 = no change)")

def save_slice(slice_2d, mask_2d, title, filename):
    fig, ax = plt.subplots(figsize=(8, 6))
    masked = np.ma.masked_where(mask_2d == 0, slice_2d)
    im_ax = ax.imshow(masked, cmap='RdBu_r', vmin=vmin, vmax=vmax,
                      origin='lower', interpolation='bilinear', aspect='auto')
    cbar = plt.colorbar(im_ax, ax=ax, shrink=0.75)
    cbar.set_label('Volume Change (%, 100 = no change)')
    ax.set_title(title, fontsize=14, fontweight='bold')
    ax.axis('off')
    plt.tight_layout()
    out_path = os.path.join(PNG_OUT, filename)
    plt.savefig(out_path, dpi=150, facecolor='white')
    plt.close()
    log(f"  Saved: {out_path}")

mid_z = vol_arr.shape[0] // 2
save_slice(vol_arr[mid_z], mask_arr[mid_z],
           f'Axial — Slice {mid_z + 1}/{vol_arr.shape[0]}', 'axial.png')

mid_y = vol_arr.shape[1] // 2
save_slice(vol_arr[:, mid_y, :].T, mask_arr[:, mid_y, :].T,
           f'Coronal — Slice {mid_y + 1}/{vol_arr.shape[1]}', 'coronal.png')

mid_x = vol_arr.shape[2] // 2
save_slice(vol_arr[:, :, mid_x].T, mask_arr[:, :, mid_x].T,
           f'Sagittal — Slice {mid_x + 1}/{vol_arr.shape[2]}', 'sagittal.png')

rows, cols = 2, 4
fig, axes = plt.subplots(rows, cols, figsize=(cols * 3, rows * 2.5))
fig.suptitle('Lung Volume Change — Montage  (J x 100, 100 = no change)', fontsize=14, fontweight='bold')
step_z = max(1, vol_arr.shape[0] // (rows * cols))
for i, ax in enumerate(axes.flat):
    z = i * step_z
    if z < vol_arr.shape[0]:
        masked = np.ma.masked_where(mask_arr[z] == 0, vol_arr[z])
        ax.imshow(masked, cmap='RdBu_r', vmin=vmin, vmax=vmax,
                  origin='lower', interpolation='bilinear', aspect='auto')
        ax.set_title(f'Axial z={z + 1}')
    ax.axis('off')
plt.tight_layout()
montage_path = os.path.join(PNG_OUT, 'montage.png')
plt.savefig(montage_path, dpi=150, facecolor='white')
plt.close()
log(f"  Saved: {montage_path}")

log("=== ALL DONE ===")
log(f"NIfTI: {NIFTI_OUT}")
log(f"PNGs:  {PNG_OUT}")
