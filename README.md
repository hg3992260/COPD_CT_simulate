# LungStation · COPD CT

[![CI](https://github.com/hg3992260/COPD_CT_simulate/actions/workflows/blank.yml/badge.svg)](https://github.com/hg3992260/COPD_CT_simulate/actions/workflows/blank.yml)
![Version](https://img.shields.io/badge/version-1.8.1-137a7f)
![Offline](https://img.shields.io/badge/Windows_x64-CPU_%7C_NVIDIA_GPU-235068)

**LungStation 1.8.1** 是一款在本机运行的肺部 CT 科研工作站。通过 Med-Atlas 浏览 DICOM，在肺部 CT 参数看板完成质控、自动分割、定量及逐层轮廓修订。支持单期、吸呼双期、能谱对照和增强多期。

*Offline chest CT research workstation with DICOM browsing, quantitative analysis, paired registration and editable lung contours.*

**Windows x64 离线安装包 · 两卷都要下载**

[下载第 1 卷 · .001 · 1.89 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.001)　|　[下载第 2 卷 · .002 · 1.63 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.002)　|　[校验文件](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/SHA256SUMS.txt)　|　[完整发布页](https://github.com/hg3992260/COPD_CT_simulate/releases/tag/v1.8.1)

[下载与安装](#下载与安装) · [源码运行与构建](LungStation/README.md) · [离线版使用说明](LungStation/OFFLINE.md) · [轮廓编辑](#编辑肺组织轮廓) · [旧版热力图工具](legacy/README.md)

![肺部 CT 参数看板，显示合成五肺叶掩膜、分区统计和参数列表](docs/images/dashboard.png)

> 下方质控示例使用合成 DICOM。其余截图由[演示脚本](tools/render_readme.py)用合成体模和预设肺叶标签在实际界面中生成。数值用于说明操作流程，不能用于评估模型精度。项目仅供科研，未经临床诊断验证。

## 1.8.1 跨目录导入与缺层复核

在 **Med-Atlas** 选择包含同一检查所有子目录的上级目录，切换到 **肺部 CT 参数看板**。从 Atlas 取单个序列时，程序也会在所选根目录内查找同一序列 UID 的原片。每次计算前重新读取并核对清单，原始文件始终留在原处。

| 导入情况 | 程序处理 | 下一步 |
|---|---|---|
| 同一序列分散在多个目录 | 逐层核对身份、坐标及重建信息，按实际空间位置排序 | 在质控报告中核对目录数、文件数和唯一层数 |
| 同一 SOP 实例有多份副本 | 只跳过字节完全一致的副本 | 发现内容冲突时核对原始导出 |
| 层距异常或位置重复 | 当前序列暂停定量，列出全部异常点 | 点 **预览** 并排看缺口两端原片，补回原片或重新导出后再导入 |
| 同时存在合格和不合格序列 | 仅合格序列可选 | 在左侧 **导入明细** 中查看排除原因，可导出 CSV 或 JSON |

![1.8.1 合成 CT 的层间距异常明细与两侧原片预览](docs/images/qc181.png)

示例使用 243 张合成切片。实例 118 与 99 相距 11.875 mm，中位层距为 1.25 mm，二者之比为 9.5。表格会提示未读到的实例号 100–117，空间缺层数量显示“无法推断”。只有间距接近中位层距的整数倍时才估计缺层数。程序不会插值补层或把估计值用于定量。

### 层距质控开关

左侧导入区的 **层距质控** 默认开启。关闭后会重新扫描当前目录，在单期模式选择序列并点击 **开始计算**。也可在异常明细中点击 **关闭层距质控 · 强制计算**，直接选中相应序列。开关在当前会话中保持关闭，重新打开程序后恢复默认。开启质控后会重新核验当前输入。

强制计算保留实有切片和原始 HU，按物理位置排序，并以中位层距构建等距工作网格。缺口会被压缩，异常小间隔会被拉开。程序不生成缺失层。质控报告列出异常间隔、原始跨度和计算跨度，结果和 CSV 会标注估算状态。肺容积、密度分布、气道和血管连续性可能受到影响。该模式只用于单期科研探索，不对缺层输入进行双期配准或多序列对照。

患者或检查信息冲突、不同实例占据同一位置、方向或矩阵不兼容、无法读取像素等情况仍会阻止计算。

**完整性边界**　仅根据已读切片无法可靠发现整套均匀抽层或首次导入前的首尾缺失。与扫描设备或 PACS 的原始清单核对后再使用。预览只显示实际存在的切片，导出的异常明细不包含预览图。

## 1.8.0 肺叶分割与双模型对照

在 **肺部 CT 参数看板 → 计算前质控 → 肺叶分割模型** 选择模式。默认使用 3 mm 快速模型。模型间距与 CT 分析网格分别设置，1.5 mm 精细模型的名称描述推理间距，精度仍需按具体数据验证。

| 模式 | 肺叶模型 | 定量与编辑 |
| --- | --- | --- |
| 3 mm 快速 | TotalSegmentator Dataset297 | 默认，保留既往定量流程 |
| 1.5 mm 精细 | TotalSegmentator Dataset291 器官模型 | 使用全视野预测的五肺叶，允许手工修订 |
| 双模型对照 | 两套肺叶预测独立生成 | 选择 3 mm 或 1.5 mm 作为主定量，另一套保持自动预测 |

![合成体模上的双模型对照，左侧为主定量，中间为未修改的参照，右侧标出边界变化](docs/images/models.png)

1. 选择自动分割和双模型对照，核对主定量后点击 **开始计算**。工作站沿用同一份 CT、气道和血管分割。原生网格上的辅助解剖分析仍使用 Dataset297。气道和肺血管由 Dataset117 生成。
2. 点击 **模型对照**，逐层比较两套定量轮廓。右侧可切换体素变化、低于 −950 HU 的变化和双线叠加。点击贡献曲线或最大贡献按钮可定位争议层。全肺 Dice 表示两个模型间的重合程度，无法直接判定哪个更准确。
3. 进入 **参数差异** 按区域筛选，使用 **逐层 CSV** 和 **差异 CSV** 导出。双模型差值按参照减当前主定量计算，百分数之差以百分点表示。常规表格附带 `lobe_mode`、`lobe_dataset`、`lobe_reference`、`lobe_reference_value` 和 `lobe_reference_minus_primary`，与增强或能谱的序列对照分开。
4. 从对照页进入修订，编辑当前主定量轮廓后应用并重算。参照标签保持不变。若要切换主定量，请先保存修订文件，再更改模型并重新计算。修订文件需匹配原始影像、网格、模型及自动分割。
5. 勾选 2× 平滑后，还可通过 **平滑对照** 和 **平滑差异** 单独检查显示层。关闭平滑仍可进行双模型对照。吸呼双相中复用本次配准和呼气掩膜，双模型比较仅切换吸气肺区。对照图像显示主序列选定层段。

纵向研究建议保持模型、重建核和定量网格一致。切换模型可能改变 LAA−950%、肺叶体积及肺内血管统计。双模型会增加计算耗时与临时磁盘占用。

## 1.7.1 导入质控修复

- 修正了部分原始轴位 CT 被误判为衍生图像的问题。逐层按位置解析 [Image Type (0008,0008)](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.html#sect_C.7.6.1.1.2)。前三项为 `ORIGINAL / SECONDARY / AXIAL` 时，第二项不再单独触发拒绝。通过其余质控后可继续计算，界面会提示复核重建来源和重建核。
- 仍排除 `DERIVED`、定位像、MPR、MIP 等图像。存在可用序列时，可以展开查看被排除的序列。全部被拒绝时，质控窗口逐组显示序列号、文件数和原因。间距异常会给出相邻实例号、实测层距和中位层距，便于回查原始导出。
- 仅有压缩包、目录为空、未读到 DICOM 或未找到 CT 时，界面分别给出处理建议。导入成功后仍需确认期相和重建类型。

![合成 DICOM 质控示例，显示一组 MPR 和一组疑似缺层的序列](docs/images/import-qc.png)

## 从 DICOM 到定量结果

1. 在 **Med-Atlas** 选择本地工作目录，切换到 **肺部 CT 参数看板**。检查自动识别出的序列、期相和重建类型。也可以直接在看板导入目录。
2. 选择分析模式和层段。运行计算前质控，核对层位、间距、方向、HU 变换、目标网格覆盖和重建核。吸呼配对还需人工确认。
3. 保持自动分割开启，选择自动设备或仅 CPU，点击 **开始计算**。任务窗口显示当前步骤、分块进度和用时。
4. 在三视图核对结果，选择全肺、左右肺或五个肺叶。可查看质控报告、导出区域与分支 CSV，或保存当前层 PNG。

| 模式 | 输入条件 | 计算方式 |
| --- | --- | --- |
| 单期肺 CT | 一条可用的轴位 CT 序列 | 独立分割和区域定量 |
| 吸呼双期 | 同一检查，明确吸气与呼气标记，独立采集 | 吸气固定、呼气移动。B 样条配准后计算 PRM 和 Jacobian 相关参数 |
| 能谱对照 | 同一采集、同一时相、几何一致的两套 HU 重建 | 共用主序列掩膜，按区域比较密度 |
| 增强多期 | 可识别时序的不同增强期 | 各期独立分割，比较区域汇总值 |

增强或能谱标记与吸呼配对冲突时会阻止呼吸分析。信息不足时应复核采集记录。动脉期和静脉期不能代替吸气与呼气。

## 编辑肺组织轮廓

![编辑器展示两处示范修改。青色和黄色分别标出自动与修订边界，绿色和红色标出补入和移除区域](docs/images/contours.png)

从看板或逐层边界页进入 **编辑轮廓**。编辑对象是主序列的轴位定量掩膜。修改只作用于实际编辑的层。

| 操作 | 方法 |
| --- | --- |
| 调整肺外缘、叶间界 | 按住分割线拖动，用作用半径控制影响范围 |
| 补画、擦除 | 邻近肺叶模式只填空白，指定肺叶可以改判已有标签 |
| 查看片层 | 滚轮翻层，右键平移，按住空格查看 CT |
| 撤销或还原 | Ctrl+Z 撤销，Ctrl+Y 重做，也可还原本层或全部 |
| 更新参数 | 点击 **应用并重算**，再从质控报告核对层号、体素数、肺容积和 LAA 变化 |
| 跨会话使用 | 切换检查或退出前先 **保存修订**，下次完成匹配的自动分割后载入 JSON |

应用时保留原 DICOM 及自动分割缓存。吸呼双期会按修订的固定肺区重新配准。若取消重算，旧结果与草稿仍可使用。修订文件绑定序列、影像、网格及自动标签，重新推理后标签有变化时须重新核对。独立对照期、旧存档和外部掩膜不提供直接编辑入口。

## 分开查看定量和显示边界

![逐层边界复核，原始定量、平滑显示和改变的体素并排显示，下方显示每层对全局差值的贡献](docs/images/boundary.png)

默认使用未平滑的主模型自动分割定量，应用修订后改用修订掩膜。显示层可使用三轴 2 倍采样和类别投票。切换显示图层不会改变定量结果。

- **逐层边界** 同步浏览定量掩膜、平滑掩膜和变动体素，可定位对全局 LAA 差值贡献最大的层。
- **参数差异** 按区域比较平滑与当前定量的结果。百分数的绝对差以百分点表示。
- **质控报告** 区分手工修订造成的变化和显示平滑造成的变化。常规 CSV 通过 `quantification_mask` 标记使用的定量掩膜。

## 参数与解释

| 类别 | 代表指标 | 需要核对的条件 |
| --- | --- | --- |
| 肺实质 | TLV、LAA−950%、低密度体积、平均密度、Perc15 | 每个区域以该区域肺容积为分母，低密度阈值为 HU < −950 |
| 肺血管 | BV1、BV5、BV5–10、BV10–15、TBV 及比例 | 截面积分组受分辨率限制，条件不足时 BV1 留空 |
| 气道 | LA、LD、WA、WA%、TAC、Pi10 | TAC 为骨架路径估计，Pi10 依赖有效分支及拟合 |
| 呼吸功能 | PRM 分区、V、Jac、覆盖率、折叠率 | 仅用于通过配对检查的吸呼数据，需复核配准与有效区域 |

[参数定义](LungStation/renderer/js/metrics.js)包含 167 个字段，涵盖自动测量、推导结果和外部观测。实际输出取决于模式、分辨率和有效结构。缺失值保留为空。默认核名核验保留原始重建核，频带抑制属于实验选项。

## 下载与安装

**Windows x64 离线安装包 · 两卷都要下载**

[下载第 1 卷 · .001 · 1.89 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.001)　|　[下载第 2 卷 · .002 · 1.63 GB](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/LungStation-Offline-1.8.1-x64.7z.002)　|　[校验文件](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/SHA256SUMS.txt)　|　[完整发布页](https://github.com/hg3992260/COPD_CT_simulate/releases/tag/v1.8.1)

1. 将 `LungStation-Offline-1.8.1-x64.7z.001` 和 `LungStation-Offline-1.8.1-x64.7z.002` 保存在**同一文件夹**，保留原文件名。若浏览器自动添加了 `(1)` 或其他后缀，请先恢复文件名。
2. 使用 [7-Zip](https://www.7-zip.org/) 打开 **`.001`**，选择“提取”。7-Zip 会自动读取第二卷。`.002` 无需单独解压。GitHub 自动提供的 `Source code` 压缩包仅含源码。
3. 提取后应得到 `LungStation-Offline-1.8.1-x64.exe`，大小为 **3,519,689,402 字节**。安装程序未做数字签名，运行前建议按下方说明核对 SHA-256。
4. 先退出旧版程序。双击 EXE 安装，再从开始菜单打开 **LungStation Offline 1.8**。下载、解压与安装文件若放在同一磁盘，建议至少预留 **15 GB**，另为 DICOM 数据和计算缓存留出空间。
5. 在 **Med-Atlas** 选择本地 DICOM 目录，切换到 **肺部 CT 参数看板**，核对序列后开始计算。

<details>
<summary>在 Windows PowerShell 中核对 SHA-256</summary>

将 [SHA256SUMS.txt](https://github.com/hg3992260/COPD_CT_simulate/releases/download/v1.8.1/SHA256SUMS.txt) 与两卷及解压出的 EXE 放在同一目录。在该目录打开 PowerShell，执行以下命令。

```powershell
Get-Content -LiteralPath .\SHA256SUMS.txt | ForEach-Object {
    $expected, $name = $_ -split '\s+', 2
    $actual = (Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($actual -ne $expected) { throw "校验失败 $name" }
    Write-Output "通过 $name"
}
```

三项均显示“通过”后再安装。若某一卷失败，请重新下载该卷并重新解压。原始 EXE 的 SHA-256 为

```text
909f65234fd1d8870adfb03ff6ece102dfdddc7dae2e2ffbce470c9b444eab9c
```

</details>

安装包已包含 Python、PyTorch、CUDA 运行库和模型权重，安装和计算支持离线使用。“正在启动内置计算引擎”表示正在启动随软件安装的计算进程。使用 NVIDIA GPU 需要兼容的显卡驱动。没有独显时可选择“仅 CPU”。

### 源码与数据

- **从源码运行**　请按[开发指南](LungStation/README.md)准备环境和权重。模型已打包在上述离线安装程序中。Git 源码不含安装包、权重、患者影像、病例报告或本机配置。[v1.0 Release](https://github.com/hg3992260/COPD_CT_simulate/releases/tag/v1.0) 对应早期热力图程序。
- **数据管理**　工作目录、结果、修订 JSON 和模型缓存均可能包含敏感研究信息。请在获授权的本地环境保管，提交问题时仅使用合成或已获授权公开的数据。

## 源码导航

| 目录 | 内容 |
| --- | --- |
| [LungStation](LungStation/) | Electron 主进程、QCT 管线、测试与 Windows 打包 |
| [renderer](LungStation/renderer/) · [engine](LungStation/engine/) | Xel 界面、Med-Atlas 浏览及体绘制 |
| [tools](tools/) | 批量量化、气道测量、报告和演示素材生成 |
| [QCT_literature](QCT_literature/) | 研究主题检索、摘要抓取与整理脚本 |
| [legacy](legacy/) | v1.0 PyCt6 热力图程序和历史说明 |

项目许可见 [LICENSE](LICENSE)。第三方依赖和预训练权重各自适用其许可条款。
