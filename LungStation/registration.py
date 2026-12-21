import SimpleITK as sitk
def register_images(fixed_image, moving_image, mesh_size=(8, 8, 4), fixed_mask=None):
    fixed_image = sitk.Cast(fixed_image, sitk.sitkFloat32)
    moving_image = sitk.Cast(moving_image, sitk.sitkFloat32)
    if fixed_mask is not None:
        fixed_mask = sitk.Cast(fixed_mask, sitk.sitkUInt8)
    reg = sitk.ImageRegistrationMethod()
    reg.SetMetricAsMeanSquares()
    reg.SetOptimizerAsLBFGSB(gradientConvergenceTolerance=1e-5, numberOfIterations=100,
                              maximumNumberOfCorrections=5,
                              maximumNumberOfFunctionEvaluations=1000,
                              costFunctionConvergenceFactor=1e+7)
    reg.SetShrinkFactorsPerLevel(shrinkFactors=[4, 2])
    reg.SetSmoothingSigmasPerLevel(smoothingSigmas=[2.0, 1.0])
    reg.SetSmoothingSigmasAreSpecifiedInPhysicalUnits(True)
    tx = sitk.BSplineTransformInitializer(fixed_image, mesh_size)
    reg.SetInitialTransform(tx, inPlace=False)
    if fixed_mask is not None:
        reg.SetMetricFixedMask(fixed_mask)
    reg.SetInterpolator(sitk.sitkLinear)
    return reg.Execute(fixed_image, moving_image)

def compute_volume_change_map(fixed_image, transform):
    disp_field = sitk.TransformToDisplacementField(
        transform, sitk.sitkVectorFloat64,
        fixed_image.GetSize(), fixed_image.GetOrigin(),
        fixed_image.GetSpacing(), fixed_image.GetDirection())
    disp_field = sitk.Cast(disp_field, sitk.sitkVectorFloat32)
    jacobian = sitk.DisplacementFieldJacobianDeterminant(disp_field, useImageSpacing=True)
    return jacobian * 100.0
