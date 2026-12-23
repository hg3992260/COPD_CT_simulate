# LungStation 1.8.1 开发指南

[项目概览和界面截图](../README.md) · [Windows 离线版操作说明](OFFLINE.md)

## 直接安装

**Windows x64 离线安装包 · 两卷都要下载**

[下载第 1 卷 · .001 · 1.89 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.001)　|　[下载第 2 卷 · .002 · 1.63 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.002)　|　[校验文件](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/SHA256SUMS.txt)　|　[完整发布页](https://github.com/hg3992260/COPD_CT_simulate/releases/tag/v1.8.1)

将两卷放在同一目录，用 7-Zip 从 `.001` 提取 EXE。核对校验值后安装。详见[安装和校验步骤](../README.md#下载与安装)。

## 源码运行

下列 PowerShell 命令从仓库根目录执行。建议使用独立的 Windows x64 Python 3.11 环境及 Node.js 22。开发环境需要自行准备依赖和权重。已安装离线版的使用者可直接打开程序。

```powershell
python -m pip install -r LungStation/requirements-build.txt
Set-Location LungStation
npm ci
Copy-Item config.example.json config.json
Copy-Item models.example.json models.json
```

首次配置时按实际路径编辑两个 JSON 文件。已有配置时请保留原文件。

| 字段 | 说明 |
| --- | --- |
| `config.json → dataRoot` | 本地 DICOM 根目录，建议使用单独的研究数据目录 |
| `config.json → python` | 能导入 VTK、SimpleITK、pydicom 等模块的 Python 可执行文件绝对路径 |
| `models.json → python` | 运行 TotalSegmentator 与 nnU-Net 的 Python 3.11 可执行文件绝对路径 |
| `models.json → weights` | 本地模型根目录，直接包含 `Dataset117_*`、`Dataset291_*` 和 `Dataset297_*` 三个目录 |

可以给两个 Python 字段填写同一环境。按相应许可准备 TotalSegmentator 2.18.0 的模型。模型目录下的训练器目录应有 `dataset.json`、`plans.json`、`dataset_fingerprint.json` 及 `fold_0/checkpoint_final.pth`。打包脚本要求每个任务恰好匹配一个模型目录和检查点。

```powershell
npm start
```

在开发环境运行 GPU 分割需使用兼容 GPU 的 PyTorch。程序可选择仅 CPU。Med-Atlas 的三维显示还依赖本机图形驱动。仓库中的 Med-Atlas 可选外部处理接口使用 `FA_SKILL_DIR` 定位扩展，肺部定量流程不依赖该扩展。

## 运行测试

下列命令从 `LungStation` 目录执行。无需患者影像即可运行合成测试。

```powershell
python -m unittest test_source_qc test_lobes18 test_import171 test_contour17 test_boundary16 test_refinement test_preprocess test_qct test_grid_study test_auto test_ct_routes test_rtx
node test_metrics.mjs
node test_routes_export.mjs
Push-Location engine
python -m unittest discover -s tests
Pop-Location
python -m playwright install chromium
python test_contour_ui17.py
python test_boundary_ui16.py
```

- 缺少本地双期扫描、旧版样本、六例结果、预检或网格分析输出时，相关数据回归用例会显示为跳过。
- `test_routes_export.mjs` 默认验证四种模式的合成结果。提供本地归档后，使用 `--all` 可额外核对 30 份历史结果。
- `test_editor17.py` 和 `release17.py` 属于本机离线安装验收。需要自行准备授权 DICOM、应用构建目录、存档和可写测试位置。安装验收会执行静默安装。早期带版本号的批处理和报告脚本依赖对应版本的数据布局。
- 运行 `python ../tools/render_readme.py` 可重新生成四张 README 截图。脚本读取本地 Xel、前端模块与程序生成的体模，在临时目录内建立浏览缓存。该演示使用预设分割，不运行模型。

### 1.8.0 模型验收

`segment.py` 使用 TotalSegmentator 2.18.0。快速模式使用 total 快速模型 297。精细模式从 total 的全视野配置中仅选择 291 器官子模型，按 1.5 mm 推理，避免依赖快速模型进行裁剪。缓存中 `fine291.nii.gz` 与 `anatomy.nii.gz` 独立保存。手工修订对 291 使用独立的模型指纹，快速模式兼容原有的 297 修订文件。

```powershell
$app = "../dist/LungStation-Offline-1.8.1-x64"
python test_gui18.py $app gpu 19600 check18 "D:\Data\Axial" edit singles
python test_gui18.py $app gpu 19601 reverse18 "D:\Data\Axial" edit singles reverse
```

使用新的配置目录和已授权的单序列胸部 CT，需能覆盖 1 mm 标准网格分析，包含完整肺叶、气道与肺血管。可用含 `insp` 和 `uid` 的本地 JSON 指定序列。`reverse` 选择精细主定量。`edit` 测试擦除、撤销、重做和重算。`singles` 用本轮独立生成的预测分别重走快速和精细模式，核验单模式和双模型的定量标签逐体素相同。测试产生的 CSV 和运行记录只保留在本地。

### 1.8.1 跨目录导入验收

`source_qc.py` 在用户选择的根目录内按照 SeriesInstanceUID 建立候选组。相同 SOP 的副本只有通过整文件 SHA-256 比对才能去重。不同患者、检查、参考坐标、矩阵或重建参数不一致时保留拒绝结果。双期配对沿用原有独立检查。导入后通过实例标识、路径、大小及修改时间核对清单变化。此清单摘要不代表全量像素校验和。

层距按方向余弦叉积对应的法向投影排序计算。相对中位层距的偏差超过 0.05 mm 和中位层距的 5% 二者中的较小值时拦截。只读预览在用户选择异常后重新核对清单，使用窗宽 1500 HU、窗位 −600 HU。单独报告未读到的实例号段，几何估计不依赖编号是否连续。

```powershell
python -m unittest test_source_qc
python test_gui181.py "../dist/LungStation-Offline-1.8.1-x64" cpu 19748 qc181-check
```

可运行 `python test_recovery181.py <单个CT目录或输入JSON>`，验证模拟缺层、强制模式每层 HU、补片和去重。对授权的单一完整胸部序列还可运行 `python test_force181.py <安装目录> auto 19821 force-check <单序列目录>`，在临时目录复制并移除三层，执行真实强制分割与定量。临时副本仅用于本地测试。

桌面脚本合成一个 243 张的非整数倍缺口和一组多处整倍数缺口，检查预览切换、混合目录、补回原片、精确去重及导入后移除末层的拦截。新版 README 截图取自该脚本的 `qc181.png`。可选环境变量 `LS_BUILD_ROOT` 指定打包输出目录。

### 导入质控验收

以下示例在本目录执行，需安装 Playwright 和测试依赖。每次运行应使用新的测试目录名和空闲端口。第一项使用合成 DICOM。第二项需要本地授权的单组轴位 CT，目录中只放该组切片，按患者坐标 Z 轴递增排列后与 LPS 体数据一致，ImageType 前三项为 `ORIGINAL / SECONDARY / AXIAL`。

```powershell
$app = "../dist/LungStation-Offline-1.8.1-x64"
python test_import_ui171.py $app cpu 19744 import-check
python test_secondary171.py $app gpu 19745 full-check "D:\Data\Axial"
```

无独显时将 `gpu` 改为 `cpu`。完整测试从空缓存启动，逐层核对有效 HU 和填充区，回读标签图，分别复算两套边界下八个区域的五项容积与密度值。测试目录 `build/offline` 中的结果仅供本地核验。质控示例截图来自第一项的 `rejected.png`。

在已组装程序目录且七例完整测试通过后，可用 `python release18.py package check1 check2 check3 check4 check5 check6 check7` 指定七个真实的测试配置目录名并编译安装包，再用 `python release18.py install D:/` 在独立临时目录静默安装并逐文件核对 SHA-256。验证安装不创建快捷方式及卸载注册表项。测试目录路径写在 `build/offline/installed18.txt`。

## 构建 Windows 离线版

```powershell
npm run build:win
```

构建脚本需要 Windows x64、可访问的 `rcedit-x64.exe`、Pillow、`curl.exe`，以及具备完整运行库的 Python 3.11 环境。将 `models.json` 指向环境根目录下的 `python.exe`。打包脚本按 `sys.base_prefix` 复制运行库，普通 venv 的解释器和基础环境路径可能不一致。首次构建需要联网下载编译工具及指定版本的 wheel。

1. [prepare_rtx.py](prepare_rtx.py) 下载并校验 PyTorch 2.11.0 和 torchvision 0.26.0 的 CUDA 12.8 Windows wheel。
2. [bundle_runtime.py](bundle_runtime.py) 收集解释器、依赖、动态库和三套本地模型。
3. [build_offline.py](build_offline.py) 组装 Electron，检查模型、GPU 运行库和禁止打包的数据文件，调用 [offline.iss](offline.iss) 生成安装包。

输出位于仓库根目录的 `dist/LungStation-Offline-1.8.1-x64.exe` 和同名目录。免安装使用时保留完整目录。开发机的 `config.json`、`models.json`、病例、缓存与结果目录不应加入版本控制。

## 主要模块

| 任务 | 源文件 |
| --- | --- |
| 工作站、进程和临时缓存 | [main.js](main.js)、[preload.js](preload.js)、[slice_cache.py](slice_cache.py) |
| 自动识别和质控 | [ct_routes.py](ct_routes.py)、[preprocess.py](preprocess.py)、[pipeline_qc.py](pipeline_qc.py) |
| 推理与间距处理 | [segment.py](segment.py)、[automatic.py](automatic.py)、[density_protocol.py](density_protocol.py) |
| 形态、密度和通气 | [qct.py](qct.py)、[trees.py](trees.py)、[registration.py](registration.py) |
| 修订与边界检查 | [contour.js](renderer/js/contour.js)、[contour_edits.py](contour_edits.py)、[boundary_analysis.py](boundary_analysis.py) |
| 参数看板与导出 | [qct.js](renderer/js/qct.js)、[metrics.js](renderer/js/metrics.js)、[routes_export.js](renderer/js/routes_export.js) |
