import urllib.parse as u,urllib.request as r,json,time,csv,pathlib
topics="""黏液栓|mucus plug*;mucus plugging;airway-occluding mucus
小气道功能分图|parametric response mapping;PRM;fSAD;disease probability measure
气道肺大小失衡|dysanapsis;airway-to-lung
气道几何|airway fractal;airway tapering;airway tortuosity;airway surface area;PiSlope
血管重塑|vascular pruning;vascular rarefaction;vascular morphology;arterial pruning;pulmonary vascular volume;pulmonary artery to aorta;BV5/TBV
肺实质分型|emphysema subtype*;emphysema pattern*;emphysema distribution;emphysema heterogeneity;low attenuation cluster*
间质异常|interstitial lung abnormalit*;interstitial lung abnormalities
肌肉与体成分|body composition;pectoralis;skeletal muscle;sarcopenia;myosteatosis
冠脉钙化|coronary artery calcification;coronary calcium
AI与影像组学|deep learning;radiomics;foundation model*;self-supervised
低剂量与重建|low dose;low-dose;reconstruction kernel;deep learning reconstruction;harmonization
双能与光子计数|dual energy;dual-energy;photon counting;photon-counting
支气管扩张|bronchiectasis;bronchoarterial
纵向变化|longitudinal;annualized;FEV1 decline;lung function decline"""
base='(COPD[tiab] OR "chronic obstructive pulmonary disease"[tiab]) AND (CT[tiab] OR "computed tomography"[tiab] OR HRCT[tiab]) AND ("2024/01/01"[dp] : "2026/12/21"[dp])'
def get(api,**kw):
 for i in range(4):
  time.sleep(.45+i)
  try:return json.load(r.urlopen('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'+api+'.fcgi?'+u.urlencode(dict(kw,db='pubmed',retmode='json')),timeout=15))
  except Exception as e:print(e,flush=True)
 raise RuntimeError
d={}
for line in topics.splitlines():
 name,terms=line.split('|')
 q=base+' AND ('+' OR '.join('"'+t+'"[tiab]' for t in terms.split(';'))+')'
 a=get('esearch',term=q,retmax=9999)['esearchresult']
 d[name]=[q,a['idlist']]
 print(name,a['count'],flush=True)
 pathlib.Path('search.json').write_text(json.dumps(d,ensure_ascii=False),encoding='utf8')
