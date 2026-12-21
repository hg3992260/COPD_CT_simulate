#!/usr/bin/env python3
# Lung Volume Change 2D Heatmap Visualization (Jupyter Notebook Edition)
# Optimized for Jupyter Notebook display
#
# Aligned with: Shima et al. (2023) Thorax 78(4):344-353
# "Subtyping emphysematous COPD by respiratory volume change distributions
#  on computed tomography" – Supplementary Material Section 1-4
#
# Reference [21]: Amelon R, et al. J Biomech 2011;44:2489-95.
# "Three-dimensional characterization of regional lung deformation"

import os
import numpy as np
import SimpleITK as sitk
import matplotlib.pyplot as plt
from datetime import datetime
import warnings

from IPython.display import display, Image as IPImage, HTML
import ipywidgets as widgets
from ipywidgets import interact, IntSlider
warnings.filterwarnings('ignore')

try:
    get_ipython().run_line_magic('matplotlib', 'inline')
    plt.rcParams['figure.facecolor'] = 'white'
    plt.rcParams['axes.facecolor'] = 'white'
    IN_JUPYTER = True
except:
    IN_JUPYTER = False


def load_ct_series(dicom_dir):
    """Load CT series from DICOM directory"""
    print(f"Loading DICOM directory: {dicom_dir}")
    reader = sitk.ImageSeriesReader()
    series_ids = reader.GetGDCMSeriesIDs(dicom_dir)
    if not series_ids:
        raise ValueError(f"No DICOM series found in directory: {dicom_dir}")
    series_id = series_ids[0]
    dicom_files = reader.GetGDCMSeriesFileNames(dicom_dir, series_id)
    reader.SetFileNames(dicom_files)
    image = reader.Execute()
    print(f"Image size: {image.GetSize()}")
    print(f"Image spacing: {image.GetSpacing()}")
    return image


def segment_lungs(ct_image, lower_thresh=-1000, upper_thresh=-400):
    """Simple lung segmentation using thresholding and morphological operations"""
    print("Performing lung segmentation ...")
    binary = sitk.BinaryThreshold(ct_image,
                                  lowerThreshold=lower_thresh,
                                  upperThreshold=upper_thresh,
                                  insideValue=1, outsideValue=0)
    binary = sitk.BinaryMorphologicalOpening(binary, kernelRadius=[2, 2, 2])
    binary = sitk.BinaryFillhole(binary)
    connected = sitk.ConnectedComponent(binary)
    relabel = sitk.RelabelComponent(connected, minimumObjectSize=1000)
    lung_mask = sitk.BinaryThreshold(relabel,
                                     lowerThreshold=1, upperThreshold=2,
                                     insideValue=1, outsideValue=0)
    print("Lung segmentation complete")
    return lung_mask


def register_images(fixed_image, moving_image, fixed_mask=None):
    """Register moving image to fixed image using B-spline registration"""
    print("Starting image registration ...")
    start_time = datetime.now()

    fixed_image = sitk.Cast(fixed_image, sitk.sitkFloat32)
    moving_image = sitk.Cast(moving_image, sitk.sitkFloat32)
    if fixed_mask is not None:
        fixed_mask = sitk.Cast(fixed_mask, sitk.sitkUInt8)

    registration = sitk.ImageRegistrationMethod()
    registration.SetMetricAsMeanSquares()

    registration.SetOptimizerAsLBFGSB(
        gradientConvergenceTolerance=1e-5,
        numberOfIterations=100,
        maximumNumberOfCorrections=5,
        maximumNumberOfFunctionEvaluations=1000,
        costFunctionConvergenceFactor=1e+7
    )

    registration.SetShrinkFactorsPerLevel(shrinkFactors=[4, 2])
    registration.SetSmoothingSigmasPerLevel(smoothingSigmas=[2.0, 1.0])
    registration.SetSmoothingSigmasAreSpecifiedInPhysicalUnits(True)

    mesh_size = [8, 8, 4]
    tx = sitk.BSplineTransformInitializer(fixed_image, mesh_size)
    registration.SetInitialTransform(tx, inPlace=False)

    if fixed_mask is not None:
        registration.SetMetricFixedMask(fixed_mask)

    registration.SetInterpolator(sitk.sitkLinear)

    def command_iteration(method):
        print(f"  {method.GetOptimizerIteration():3d}: "
              f"Metric = {method.GetMetricValue()}")

    registration.AddCommand(sitk.sitkIterationEvent,
                            lambda: command_iteration(registration))

    final_transform = registration.Execute(fixed_image, moving_image)

    end_time = datetime.now()
    duration = end_time - start_time
    print(f"Registration duration: {duration}")
    print(f"Final metric value: {registration.GetMetricValue():.6f}")

    return final_transform


def compute_volume_change_map(fixed_image, transform):
    """
    Compute volume change map using Jacobian determinant.

    Aligned with Shima et al. (2023) Supplementary Section 1-4 + Fig. E1:
      Volume change (%) = J * 100
        where J = det(I + grad(U)) is the Jacobian determinant.
        = 100  → no volume change
        < 100  → contraction
        > 100  → expansion

    Reference: Amelon et al. J Biomech 2011;44:2489-95.
    """
    print("Computing volume change map (Jacobian-based) ...")

    disp_field = sitk.TransformToDisplacementField(
        transform,
        sitk.sitkVectorFloat64,
        fixed_image.GetSize(),
        fixed_image.GetOrigin(),
        fixed_image.GetSpacing(),
        fixed_image.GetDirection()
    )

    disp_field = sitk.Cast(disp_field, sitk.sitkVectorFloat32)

    jacobian = sitk.DisplacementFieldJacobianDeterminant(disp_field,
                                                         useImageSpacing=True)

    # CRITICAL FIX: Align with Shima et al. Fig E1 definition.
    #   Paper:  volume_change_pct = J * 100
    #   (was: (J - 1) * 100)
    vol_change = jacobian * 100.0

    stats = sitk.StatisticsImageFilter()
    stats.Execute(vol_change)
    print(f"Volume change stats: "
          f"Min={stats.GetMinimum():.2f}%, Max={stats.GetMaximum():.2f}%")

    return vol_change


def display_slice_in_jupyter(slice_data, slice_mask, slice_idx,
                             vmin, vmax, save_path=None):
    """Display a single coronal slice in Jupyter with proper formatting"""
    fig, ax = plt.subplots(1, 1, figsize=(12, 8))

    masked_data = np.ma.masked_where(slice_mask == 0, slice_data)

    im = ax.imshow(masked_data, cmap='RdBu_r', vmin=vmin, vmax=vmax,
                   origin='lower', interpolation='bilinear', aspect='auto')

    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    cbar.set_label('Volume Change (%, 100 = no change)', fontsize=14)

    ax.set_title(f'Lung Volume Change - Coronal Slice {slice_idx + 1:02d}',
                 fontsize=16, fontweight='bold')
    ax.set_xlabel('Left <-> Right', fontsize=12)
    ax.set_ylabel('Inferior <-> Superior', fontsize=12)
    ax.axis('off')

    if save_path:
        plt.savefig(save_path, dpi=200, bbox_inches='tight',
                    facecolor='white')

    if IN_JUPYTER:
        plt.show()
    else:
        plt.close()
    return fig


def generate_coronal_slice_heatmaps_jupyter(volume_change_image, lung_mask,
                                            output_dir=None,
                                            display_in_notebook=True,
                                            save_images=True,
                                            vmin_percentile=1,
                                            vmax_percentile=99):
    """Generate coronal view 2D heatmaps optimized for Jupyter display"""
    print("Generating coronal 2D heatmaps ...")

    vol_change_array = sitk.GetArrayFromImage(volume_change_image)
    lung_mask_array = sitk.GetArrayFromImage(lung_mask)

    vol_change_masked = vol_change_array * lung_mask_array

    vol_change_coronal = np.transpose(vol_change_masked, (1, 0, 2))
    lung_mask_coronal = np.transpose(lung_mask_array, (1, 0, 2))

    num_slices, height, width = vol_change_coronal.shape
    print(f"Coronal slices: {num_slices}, dimensions: {height}x{width}")

    if output_dir is None:
        output_dir = os.path.join(os.path.dirname(__file__),
                                  'coronal_heatmaps_jupyter')

    if save_images and not os.path.exists(output_dir):
        os.makedirs(output_dir)
        print(f"Output directory: {output_dir}")

    valid_data = vol_change_coronal[lung_mask_coronal > 0]
    if len(valid_data) > 0:
        vmin = np.percentile(valid_data, vmin_percentile)
        vmax = np.percentile(valid_data, vmax_percentile)
    else:
        vmin, vmax = 90, 110

    print(f"Global volume change range: {vmin:.2f}% to {vmax:.2f}%"
          " (100 = no change)")

    valid_slices = []
    saved_slices = []

    for slice_idx in range(num_slices):
        slice_data = vol_change_coronal[slice_idx, :, :]
        slice_mask = lung_mask_coronal[slice_idx, :, :]

        if np.sum(slice_mask) == 0:
            continue

        valid_slices.append((slice_idx, slice_data, slice_mask))

        if save_images:
            output_filename = (f'coronal_slice_{slice_idx + 1:02d}'
                               f'_heatmap_jupyter.png')
            output_path = os.path.join(output_dir, output_filename)
            fig = display_slice_in_jupyter(
                slice_data, slice_mask, slice_idx,
                vmin, vmax, save_path=output_path)
            saved_slices.append(output_path)

        if not display_in_notebook:
            plt.close(fig)

        if (slice_idx + 1) % 10 == 0:
            print(f"  Processed {slice_idx + 1}/{num_slices} coronal slices")

    print(f"Total valid slices: {len(valid_slices)}")
    if save_images:
        print(f"Saved to: {output_dir}")

    if IN_JUPYTER and display_in_notebook:
        create_interactive_viewer(valid_slices, vmin, vmax)

    return valid_slices, saved_slices, output_dir, (vmin, vmax)


def create_interactive_viewer(valid_slices, vmin, vmax):
    """Create an interactive slice viewer for Jupyter"""
    if not valid_slices:
        print("No valid slices to display")
        return

    print("\n=== Interactive Slice Viewer ===")

    def view_slice(slice_index):
        if 0 <= slice_index < len(valid_slices):
            slice_idx, slice_data, slice_mask = valid_slices[slice_index]
            display_slice_in_jupyter(slice_data, slice_mask, slice_idx,
                                     vmin, vmax)
        else:
            print(f"Invalid slice index: {slice_index}")

    slice_slider = IntSlider(
        value=len(valid_slices) // 2,
        min=0,
        max=len(valid_slices) - 1,
        step=1,
        description='Slice:',
        style={'description_width': 'initial'}
    )
    interact(view_slice, slice_index=slice_slider)


def create_summary_montage(valid_slices, vmin, vmax,
                           output_dir=None, cols=4):
    """Create a summary montage optimized for Jupyter display"""
    print("Creating Jupyter summary montage ...")

    if not valid_slices:
        print("No valid slices for montage")
        return None

    num_slices = len(valid_slices)
    step = max(1, num_slices // (cols * 4))
    sampled_slices = valid_slices[::step]

    num_display = len(sampled_slices)
    rows = (num_display + cols - 1) // cols

    fig, axes = plt.subplots(rows, cols,
                             figsize=(cols * 3, rows * 2))
    fig.suptitle('Lung Volume Change - Coronal Slices Overview (Jupyter)',
                 fontsize=16, fontweight='bold')

    if rows == 1:
        axes = [axes] if cols == 1 else axes
    else:
        axes = axes.flatten()

    for i, (slice_idx, slice_data, slice_mask) in enumerate(sampled_slices):
        masked_data = np.ma.masked_where(slice_mask == 0, slice_data)
        im = axes[i].imshow(masked_data, cmap='RdBu_r',
                            vmin=vmin, vmax=vmax,
                            origin='lower', interpolation='bilinear',
                            aspect='auto')
        axes[i].set_title(f'Slice {slice_idx + 1:02d}', fontsize=10)
        axes[i].axis('off')

    for i in range(len(sampled_slices), len(axes)):
        axes[i].axis('off')

    plt.tight_layout()
    cbar = fig.colorbar(im, ax=axes, shrink=0.6, aspect=30)
    cbar.set_label('Volume Change (%, 100 = no change)', fontsize=12)

    if output_dir:
        montage_path = os.path.join(output_dir,
                                    'coronal_slices_montage_jupyter.png')
        plt.savefig(montage_path, dpi=150, bbox_inches='tight',
                    facecolor='white')
        print(f"Montage saved to: {montage_path}")

    return fig


def run_analysis_jupyter(insp_dir, exp_dir,
                         display_interactive=True, save_images=True,
                         vmin_percentile=1, vmax_percentile=99):
    """Main analysis function optimized for Jupyter Notebook"""
    print("=== Starting Analysis ===")
    print(f"Start time: {datetime.now()}")

    try:
        print("\n=== Step 1: Loading Volumes ===")
        insp_img = load_ct_series(insp_dir)
        exp_img = load_ct_series(exp_dir)

        print("\n=== Step 2: Lung Segmentation ===")
        lung_mask = segment_lungs(insp_img,
                                  lower_thresh=-1000, upper_thresh=-400)

        print("\n=== Step 3: Registration (Expiratory -> Inspiratory) ===")
        transform = register_images(insp_img, exp_img,
                                    fixed_mask=lung_mask)

        print("\n=== Step 4: Volume Change Map (J * 100) ===")
        volume_change = compute_volume_change_map(insp_img, transform)

        print("\n=== Step 5: Generate Coronal Heatmaps ===")
        valid_slices, saved_slices, output_dir, (vmin, vmax) = \
            generate_coronal_slice_heatmaps_jupyter(
                volume_change, lung_mask,
                display_in_notebook=display_interactive,
                save_images=save_images,
                vmin_percentile=vmin_percentile,
                vmax_percentile=vmax_percentile)

        print("\n=== Step 6: Create Summary Montage ===")
        montage_fig = create_summary_montage(
            valid_slices, vmin, vmax,
            output_dir if save_images else None)

        print(f"\n=== Analysis Complete ===")
        print(f"End time: {datetime.now()}")
        print(f"\nResults summary:")
        print(f"  - Valid coronal slices: {len(valid_slices)}")
        print(f"  - Volume change range: {vmin:.2f}% to {vmax:.2f}%")
        if save_images:
            print(f"  - Output directory: {output_dir}")
            print(f"  - Saved {len(saved_slices)} slice images")

    except Exception as e:
        print(f"Error during analysis: {e}")
        raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(
        description='Lung Volume Change Heatmap - '
                    'Aligned with Shima et al. (2023) Thorax')
    parser.add_argument('--insp_dir', required=True,
                        help='Inspiratory CT DICOM directory')
    parser.add_argument('--exp_dir', required=True,
                        help='Expiratory CT DICOM directory')
    parser.add_argument('--no-interactive', action='store_true',
                        help='Disable interactive display')
    parser.add_argument('--no-save', action='store_true',
                        help='Disable saving images')
    args = parser.parse_args()

    run_analysis_jupyter(
        args.insp_dir, args.exp_dir,
        display_interactive=not args.no_interactive,
        save_images=not args.no_save)
