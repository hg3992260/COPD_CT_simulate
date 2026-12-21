export const groups={
'肺实质与分布':`TLV 肺容积 mL
LAA LAA−950 %
LAAvol 低密度体积 mL
PD15 Perc15 HU
MLD 平均肺密度 HU
Clusters 低密度簇数 个
MaxCluster 最大低密度簇 mL
Hetero 五叶LAA标准差 pp
UpperLower 上下叶均值差 pp
ULratio 上下肺负荷比
CPRatio 中央外周比
Dvalue 簇尺度指数
CLE 小叶中心型 %
PLE 全小叶型 %
PSE 间隔旁型 %
Diffuse 弥漫型 %
Texture 纹理熵 bit
ClusterMedian 簇体积中位数 mL`,
'双相与 PRM':`Jac Jacobian均值
V V平均值 %
Vsd V标准差 pp
Trap 配准区呼气LAA−856 %
ExpMLD 配准区呼气密度 HU
EI E/I密度比
ExpTLV 原始呼气肺容积 mL
EIVol 呼吸容积比
Normal PRM正常 %
fSAD PRM小气道 %
Emph PRM肺气肿 %
EE PRM排空型 %
NormalVol 正常体积 mL
fSADVol 小气道异常体积 mL
EmphVol 肺气肿体积 mL
EEVol 排空型体积 mL
PRMHetero 分叶fSAD标准差 pp
Coverage 有效覆盖 %
Folds 非正Jacobian %`,
'气道形态':`LA 管腔面积 mm²
LD 等效内径 mm
WA 管壁面积 mm²
WApc WA占比 %
TAC 骨架路径估计 支
Pi10 分支拟合估计 mm
PiSlope 身高校正斜率
Slope 原始斜率
Intercept 回归截距 mm
R2 拟合优度
Nfit 拟合分支 支
Nbranch 有效分支 支
Dysanapsis 气道肺大小比
AirwaySurface 表面积容积比 1/mm
BA 邻近动脉比估计
Tapering 管径变化估计 %
Tortuosity 气道迂曲度
AirwayFD 气道分形维数
Bronch 支扩分支数 支
BronchLobes 支扩受累肺叶 叶
Peripheral 外周可见比例 %
LumenML 管腔总体积 mL
WallML 管壁总体积 mL
MainLumenML 主连通管腔 mL`,
'肺血管与心脏':`BV1 分辨率受限＜1 mL
BV5 CSA＜5 mL
BV510 CSA5–10 mL
BV1015 CSA10–15 mL
BV10 CSA＜10 mL
BV15plus CSA≥15 mL
ArteryML 肺内动脉 mL
VeinML 肺内静脉 mL
TBV 血管总体积 mL
BV5TBV BV5/TBV %
BV10TBV BV10/TBV %
BV5TLV BV5/TLV %
TBVTLV TBV/TLV %
TVC 骨架路径估计 个
VC5 CSA≤5计数 个
VC10 CSA≤10计数 个
VC5pc VC≤5/TVC %
VC10pc VC≤10/TVC %
PA 主肺动脉直径 mm
Ao 升主动脉直径 mm
PAAo PA/Ao
VT 血管迂曲度
VFD 血管分形维数
CAC 冠脉钙化分数 AU`,
'黏液栓':`MPS 受累肺段评分 分
PlugCount 栓子数 个
PlugVol 栓子体积 mL
PlugLength 栓子长度 mm
PlugSegments 受累肺段 段
PlugLobes 受累肺叶 叶
PlugDensity 栓子密度 HU
DistalfSAD 远端fSAD %
DistalTrap 远端气体陷闭 %
DistalV 远端V %`,
'体成分与间质':`Height 身高 cm
PMA 胸肌面积 cm²
PMI 胸肌指数 cm²/m²
PMD 胸肌密度 HU
ESMCSA T12椎旁肌面积 cm²
ESMlevel T12参考层 层
ESMhu T12椎旁肌密度 HU
ESMI 竖脊肌指数 cm²/m²
SMI 骨骼肌指数 cm²/m²
SAT 皮下脂肪 cm²
IMAT 椎旁肌内脂肪 cm²
MFF 肌肉脂肪浸润 %
ILA 间质异常 %
QIA 定量间质异常 %
HAA 高密度区 %
Reticular 网格影 %
Subpleural 胸膜下异常 %
Combined 气肿间质共存 %`,
'ePRM 与随访':`Tier0 等级0 %
Tier1 等级1 %
Tier2 等级2 %
Tier3 等级3 %
MeanTier 平均等级
TierSD 等级异质性
Progress 进展体积 mL
Recovery 改善体积 mL
FEVdecline 年FEV1下降 mL/y
Exacerbations 急性加重 次
Synthetic 合成呼气fSAD %
PredFEV1 AI预测FEV1 L
Transition00 等级0→0 %
Transition01 等级0→1 %
Transition02 等级0→2 %
Transition03 等级0→3 %
Transition10 等级1→0 %
Transition11 等级1→1 %
Transition13 等级1→3 %
Transition20 等级2→0 %
Transition21 等级2→1 %
Transition22 等级2→2 %
Transition30 等级3→0 %
Transition31 等级3→1 %
Transition32 等级3→2 %
Transition33 等级3→3 %
Transition12 等级1→2 %
Transition23 等级2→3 %`,
'重建与质控':`ICC 绝对一致性
Bias 平均偏差
LoAlo 一致性下限
LoAhi 一致性上限
CV 变异系数 %
RC 重复性系数
Dice 掩膜重叠
Flip 体素翻转率 %
Uncertainty 测量不确定度
CTDIvol CT剂量指数 mGy
DLP 剂量长度积 mGy·cm
SliceThickness 层厚 mm
Spacing 层间距 mm
Noise 体外空气噪声 HU`,
'肺功能':`FEV1 第一秒用力呼气量 L
FVC 用力肺活量 L
Ratio FEV1/FVC %
FEV1pred FEV1预计值占比 %
DLCO 弥散量预计值占比 %
MEF25 最大呼气流量25 L/s
MEF50 最大呼气流量50 L/s
MEF75 最大呼气流量75 L/s
R5R20 脉冲振荡 kPa·s/L
Walk 六分钟步行 m
CAT CAT评分 分
mMRC 呼吸困难 分`
}
export const fields=Object.entries(groups).flatMap(([g,s])=>s.split('\n').map(line=>[...line.split(' ').concat('','').slice(0,3),g]))
export function derive(d){
 const add=(k,v)=>{if(d[k]==null&&Number.isFinite(v))d[k]=v}
 add('BV10',d.BV5+d.BV510)
 for(const [k,a,b] of [['BV5TBV','BV5','TBV'],['BV10TBV','BV10','TBV'],['BV5TLV','BV5','TLV'],['TBVTLV','TBV','TLV'],['VC5pc','VC5','TVC'],['VC10pc','VC10','TVC'],['Ratio','FEV1','FVC'],['EIVol','ExpTLV','TLV'],['PAAo','PA','Ao']])if(d[b]>0)add(k,d[a]/d[b]*(['PAAo','EIVol'].includes(k)?1:100))
 if(d.Height>0){add('PMI',d.PMA/(d.Height/100)**2);add('ESMI',d.ESMCSA/(d.Height/100)**2)}
 add('WApc',100*d.WA/(d.WA+d.LA));add('LD',2*Math.sqrt(d.LA/Math.PI))
 add('Pi10',d.Slope*10+d.Intercept)
 add('MeanTier',(d.Tier0*0+d.Tier1+2*d.Tier2+3*d.Tier3)/100)
}
