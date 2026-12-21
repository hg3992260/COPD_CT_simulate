"""Replay only the shipped check_pair() against DICOM header fields. No patient data in CSV."""
from pathlib import Path
import csv,json,itertools
import qct
from pydicom.dataset import Dataset
root=Path(__file__).resolve().parent
work=root/'build/phase_testing';out=root/'results/phase_testing'
def header(row):
    d=Dataset()
    for field,k in [('StudyInstanceUID','study'),('PatientID','patient'),('SeriesInstanceUID','uid'),('AcquisitionTime','time')]:
        if row[k]:setattr(d,field,row[k])
    return d
def write(name,arr):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(arr[0]));w.writeheader();w.writerows(arr)
def seconds(x):
    return 3600*int(x[:2])+60*int(x[2:4])+float(x[4:])
def evaluate(label,a,b,relation):
    try:qct.check_pair(header(a),header(b));accept=True
    except ValueError:accept=False
    dt=[round(abs(seconds(t)-seconds(u)),4) for t,u in zip(a['byZ'],b['byZ']) if t and u] if a['z']==b['z'] else []
    return dict(组别=label,序列A=a['SeriesNumber'],序列B=b['SeriesNumber'],关系=relation,
                相同检查=a['study']==b['study'],相同采集编号=a['acqnum']==b['acqnum'],
                首层时间相同=a['time']==b['time'],空间层位相同=a['z']==b['z'],可比层数=len(dt),采集时间相同层数=dt.count(0),最大逐层时间差秒=max(dt,default=None),程序配对函数='放行' if accept else '拦截',
                呼吸配对判定='排除',依据='同一采集编号与首层时间' if a['acqnum']==b['acqnum'] and a['time']==b['time'] else '增强时相或未证实吸呼气')
def load(f):return json.loads(f.read_text(encoding='utf8'))
if __name__=='__main__':
    pairs=[];items=[]
    for f in sorted(work.glob('S*-detail.json')):
        k=f.name[:3];ss=load(f)
        for d in ss:
            fields=['SeriesNumber','SeriesDescription','Modality','BodyPartExamined','count','KVP','ConvolutionKernel','SliceThickness','contrast']
            # Collapse any long free text in non-CT descriptions.
            obj={name:d[name] for name in fields}
            if d['Modality']!='CT':obj['SeriesDescription']='非 CT'
            items.append(dict(case=k,**obj,headerQC=d.get('problem','通过'),analysisCandidate='byZ' in d))
        for a,b in itertools.combinations([x for x in ss if x.get('byZ')],2):
            if a['time']==b['time'] and a['acqnum']==b['acqnum']:
                role='同采集编号双核' if not a['contrast'] else '同采集编号不同能量重建'
            elif 'Arterial' in a['SeriesDescription'] and 'Venous' in b['SeriesDescription']:
                role='动静脉同标称电压' if a['KVP']==b['KVP'] else '动静脉不同标称电压'
            else:role='其他跨时相组合'
            pairs.append(evaluate(k,a,b,role))
    write('pair_screen.csv',pairs)
    write('series.csv',items)
    from collections import Counter
    print(len(items),len(pairs),Counter((p['关系'],p['程序配对函数']) for p in pairs))
