"""One read-only DICOM inventory for discovery, preview and calculation."""
from pathlib import Path
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
import base64, hashlib, io, os
import numpy as np
import pydicom


def header(path):
    try:
        return pydicom.dcmread(path, stop_before_pixels=True)
    except Exception:
        return None


def scan(folder):
    from automatic import status
    from ct_routes import CatalogError
    if not Path(folder).is_dir():
        raise CatalogError('工作目录无法访问，请检查路径和读取权限')
    paths = []
    archives = 0
    def inaccessible(_):
        raise CatalogError('部分目录无法访问，请检查读取权限再导入')
    for parent, _, files in os.walk(folder, onerror=inaccessible):
        for name in files:
            if name.lower().endswith(('.zip', '.7z', '.rar')):
                archives += 1
            else:
                paths.append(Path(parent) / name)
    groups = defaultdict(list)
    count = 0
    with ThreadPoolExecutor(4) as pool:
        for i, ds in enumerate(pool.map(header, sorted(paths)), 1):
            if i == 1 or i % 32 == 0 or i == len(paths):
                status(f'跨目录核对 DICOM |{i}/{len(paths)} 文件')
            if ds is None:
                continue
            count += 1
            if ds.get('Modality') == 'CT':
                groups[str(ds.get('SeriesInstanceUID') or '').strip()].append(ds)
    if not groups:
        if not paths and archives:
            raise CatalogError('目录中只有压缩包，请先解压，再选择包含 CT 切片的文件夹')
        if not paths:
            raise CatalogError('工作目录为空或无法读取，请选择包含 DICOM 切片的目录')
        if not count:
            raise CatalogError(f'扫描 {len(paths)} 个文件，未读到有效 DICOM 文件头。请检查文件格式及读取权限')
        raise CatalogError(f'读取到 {count} 个 DICOM 文件，未找到 Modality (0008,0060) 为 CT 的序列')
    return groups, count, len(paths)-count


def digest(ds):
    with open(ds.filename,'rb') as stream:
        return hashlib.file_digest(stream,'sha256').digest()


def prepare(group):
    """Only discard byte-identical SOP copies. Conflicting series IDs fail closed."""
    folders = Counter(Path(ds.filename).parent for ds in group)
    if len(folders)>1:
        for key in ('StudyInstanceUID','PatientID','FrameOfReferenceUID','SeriesNumber'):
            values = {str(ds.get(key) or '').strip() for ds in group}
            if len(values)>1 or (key=='StudyInstanceUID' and '' in values):
                raise ValueError('跨目录标识冲突或缺失 · '+key+'，禁止合并，请单独选择检查目录')
    unique = {}
    for ds in group:
        sop = ds.get('SOPInstanceUID')
        if not sop:
            raise ValueError('缺失必要字段 SOPInstanceUID')
        if sop in unique:
            if digest(unique[sop]) != digest(ds):
                raise ValueError('同一 SOP 实例的文件内容冲突，禁止自动取舍，请核对原始导出')
        else:
            unique[sop] = ds
    key = hashlib.sha256()
    for sop,ds in sorted(unique.items()):
        stat = Path(ds.filename).stat()
        key.update(repr((str(sop),str(ds.filename),stat.st_size,stat.st_mtime_ns)).encode())
    return list(unique.values()), dict(directories=len(folders),files=len(group),copies=len(group)-len(unique),
                                       slices=len(unique),stamp=key.hexdigest())


def summary(src):
    return f"已聚合 {src['directories']} 个目录 · {src['slices']} 层 · 跳过 {src['copies']} 份相同副本"


def absent_numbers(a,b,numbers):
    """Describe absent identifiers only. Their count is not a spatial measurement."""
    from bisect import bisect_left, bisect_right
    try:
        low,high=sorted((int(a),int(b)))
    except ValueError:
        return ''
    if high-low<2:
        return ''
    result=[]
    cursor=low+1
    for n in numbers[bisect_right(numbers,low):bisect_left(numbers,high)]+[high]:
        if n>cursor:
            result.append(str(cursor) if n==cursor+1 else f'{cursor}–{n-1}')
            if len(result)==12 and n<high:
                result.append('…')
                break
        cursor=n+1
    return '、'.join(result)


class SpacingError(ValueError):
    def __init__(self, message, headers, order, step, dz):
        super().__init__(message)
        self.pairs = []
        issues = []
        numbers = sorted({int(d.InstanceNumber) for d in headers if str(d.get('InstanceNumber','')).lstrip('-').isdigit()})
        for j in np.flatnonzero((step < .001) | (abs(step-dz)>min(.05,dz*.05))):
            a,b = (headers[order[k]] for k in (j,j+1))
            gap = float(step[j])
            ratio = gap/dz if dz > .001 else 0
            multiple = round(ratio)
            missing = multiple-1 if multiple>=2 and abs(gap-multiple*dz)<=min(.05,dz*.05) else None
            kind = '重复位置' if gap<.001 else '疑似缺层' if missing else '层距不均'
            nums = [str(d.get('InstanceNumber','?')) for d in (a,b)]
            issues.append(dict(index=int(j)+1, left=nums[0], right=nums[1], mm=round(gap,6),
                               ratio=round(ratio,4) if dz>.001 else None, estimate=missing, kind=kind, absent=absent_numbers(*nums,numbers)))
            self.pairs.append((a,b))
        self.report = dict(canForce=bool(min(step)>=.001),median=round(dz,6), issues=issues,
                           action='需补回原片或重新导出同一重建。未插值，已阻止定量。' if any(x['mm']>.001 for x in issues)
                           else '同一位置有不同实例，请核对重建版本后重新导入。已阻止定量。')


def thumbnail(ds):
    from PIL import Image
    try:
        try:
            raw = pydicom.dcmread(ds.filename)
            hu = raw.pixel_array.astype('f')*float(ds.RescaleSlope)+float(ds.RescaleIntercept)
        except (NotImplementedError,RuntimeError):
            import SimpleITK as sitk
            hu = sitk.GetArrayFromImage(sitk.ReadImage(str(ds.filename),sitk.sitkFloat32)).reshape(ds.Rows,ds.Columns)
        image = Image.fromarray(np.clip((hu+1350)*255/1500,0,255).astype('uint8'))
        sy,sx = map(float,ds.PixelSpacing)
        scale = 420/max(image.width*sx,image.height*sy)
        image = image.resize((max(1,round(image.width*sx*scale)),max(1,round(image.height*sy*scale))))
        buf = io.BytesIO()
        image.save(buf,format='PNG')
        return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')
    except Exception:
        return None


def preview(folder, uid, stamp, index):
    from preprocess import inspect
    from ct_routes import CatalogError
    group = scan(folder)[0].get(uid)
    if group:
        headers,src = prepare(group)
        if src['stamp']==stamp:
            try:
                inspect(headers)
            except SpacingError as error:
                if type(index) is int and 0<=index<len(error.pairs):
                    return dict(images=[thumbnail(ds) for ds in error.pairs[index]])
    raise CatalogError('输入已变化或异常项已失效，请重新导入')
