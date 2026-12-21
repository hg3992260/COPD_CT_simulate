"""Compile de-identified phase validation artifacts from unmodified workstation output."""
from pathlib import Path
import sys,math,json,csv,statistics
root=Path(__file__).resolve().parent
out=root/'results/phase_testing'
work=root/'build/phase_testing'
def read(path):return json.loads(path.read_text(encoding='utf8'))
def get(name):return read(out/(name+'.json'))
def csvfile(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(name,rows):
    with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        columns=list(dict.fromkeys(k for row in rows for k in row))
        w=csv.DictWriter(f,fieldnames=columns);w.writeheader();w.writerows(rows)
keys=['IN','EX','S01_7','S02_2','S03_2','S04_2','S05_2','S06_2','S07_7','S08_7','S09_18']
names={'IN':'本地 · 吸气目录','EX':'本地 · 呼气目录'}
def aggregate(partial=False):
    series=csvfile(out/'series.csv')
    pairs=csvfile(out/'pair_screen.csv')
    assert len(pairs)==99 and len(series)==118 and sum(int(s['count']) for s in series)==21933
    items=[read(f) for f in sorted(work.glob('S*-index.json'))]
    assert len(items)==9 and all(d['zipmatch'] and d['read']==d['files'] for d in items)
    assert len(set(v['study'] for d in items for v in d['series']))==9
    assert sum(r['程序配对函数']=='放行' for r in pairs)==77
    assert sum(r['关系'].startswith('动静脉') and r['程序配对函数']=='放行' for r in pairs)==33
    assert sum(r['analysisCandidate']=='True' for r in series)==46
    metadata={r['key']:r for r in csvfile(root/'results/grid_study/summary.csv')}
    rows=[];fields=[];regions=[];controls=[];cases={};checks=[];branches=[];grid=[]
    for key in keys:
        if partial and not (out/(key+'.json')).is_file():continue
        r=get(key);assert r['status']=='ok',key
        q=r['qc']['insp'];d=r['data']['whole_lung']
        single=key in names
        group=key.split('_')[0]
        number=2 if key=='IN' else 3 if key=='EX' else int(key.split('_')[1])
        role='本地同采集重建' if single else '肺窗 · 未标增强' if number==2 else '增强静脉期 · 混合能'
        info=dict(case=group,series=number,type=role,kernel=q['kernel'],profile=q['profile'],mode=q['mode'],
                  slices=q['inputSize'][2],thickness=q['thickness'],interval=q['inputSpacing'][2],field_mm=q['inputSpacing'][0]*q['inputSize'][0],
                  regions=len(r['data']),fields=len(d),seconds=r['elapsed'],warnings=' / '.join(q['warnings']))
        assert not set(d).intersection(('fSAD','V','Jac','ExpTLV','Trap','Emph','Normal'))
        assert set(r['pics'] if 'pics' in r else [])==set()
        assert d['Nbranch']==len(r['branches'])
        assert not any({'Normal','Emph','EE','fSAD','Jac','ExpTLV','ExpMLD','EI','Trap','V'}&row.keys() for row in r['data'].values())
        assert all(math.isfinite(v) for row in r['data'].values() for v in row.values())
        for k in ('TLV','LAAvol'):
            for groupnames in (['left_lung','right_lung'],[rgn for rgn in r['data'] if rgn.endswith('_lobe')]):
                assert math.isclose(sum(r['data'][g][k] for g in groupnames),d[k],abs_tol=.01)
        assert math.isclose(d['TBV'],d['ArteryML']+d['VeinML'],abs_tol=.01)
        branches.extend(dict(case=group,series=number,**b) for b in r['branches'])
        c=q['comparison']['whole_lung']
        assert math.isclose(c['native']['LAA'],d['LAA'],abs_tol=.0001)
        a=q.get('labelAudit',{})
        grid.append(dict(case=group,series=number,profile=q['profile'],mode=q['mode'],original_mask_LAA=a.get('nativeLAA',d['LAA']),
            reported_LAA=d['LAA'],grid_LAA=c['processed']['LAA'],delta_grid_pp=c['deltaLAA'],delta_mask_pp=a.get('delta_pp'),mask_dice=a.get('lungDice')))
        assert math.isclose(d['TBV'],d['BV5']+d['BV510']+d['BV1015']+d['BV15plus'],abs_tol=.001)
        for name in ('LA','WA','LD','WApc'):
            assert math.isclose(d[name],statistics.median(x[name] for x in r['branches']),abs_tol=1e-6)
        if 'Pi10' in d:
            pts=[(v['Pi'],math.sqrt(v['WA'])) for v in r['branches'] if 6<=v['Pi']<=20]
            assert len(pts)==d['Nfit']
            x,y=zip(*pts)
            slope,intercept=statistics.linear_regression(x,y)
            assert math.isclose(statistics.correlation(x,y)**2,d['R2'],abs_tol=1e-5)
            assert math.isclose(d['Pi10'],intercept+10*slope,abs_tol=1e-5)
        for a,b in [('BV5','TBV'),('BV10','TBV'),('TBV','TLV'),('BV5','TLV'),('VC5','TVC'),('VC10','TVC')]:
            name=a+('pc' if b=='TVC' else b)
            if name in d:assert math.isclose(d[name],100*d[a]/d[b],abs_tol=1e-5)
        for k in ('TLV','LAA','LAAvol','MLD','PD15','TBV','BV5','Nbranch','TAC','Pi10','Nfit','R2'):
            info[k]=d.get(k)
        rows.append(info)
        cases[group]=dict(title=names.get(group,group)+' · 序列 '+str(number),rows=[])
        for region,row in r['data'].items():
            assert math.isclose(100*row['LAAvol']/row['TLV'],row['LAA'],abs_tol=1e-5)
            regions.append(dict(case=group,series=number,region=region,**row))
            for k,v in row.items():
                x=metadata.get(k,{})
                fields.append(dict(case=group,series=number,region=region,key=k,name=x.get('name',k),value=v,unit=x.get('unit','')))
                cases[group]['rows'].append([region,k,x.get('name',k),v,x.get('unit','')])
        if not single:
            control=out/(group+'_fixed.json')
            if control.exists():controls.append(read(control))
    for f in sorted(out.glob('*.json')):
        r=read(f)
        if not isinstance(r,dict) or 'status' not in r:continue
        key=r['key']
        if key in keys:kind='单期完整流程'
        elif key.startswith('phantom'):kind='合成 DICOM 双期流程'
        elif key=='local_dual':kind='本地双期完整请求'
        else:kind='仅预检'
        checks.append(dict(test=key,stage=kind,status=r['status'],reason=r.get('reason',''),seconds=r['elapsed'],
                           warnings=' / '.join(r.get('qc',{}).get('insp',{}).get('warnings',[]))))
    fixed=get('local_fixed_roi')
    assert fixed['equal_slices']['AcquisitionTime']==46 and fixed['equal_slices']['AcquisitionNumber']==46
    if not partial:
        assert len(rows)==11 and len(controls)==9 and len(checks)==28
        blocked=[r for r in pairs if r['程序配对函数']=='拦截']
        assert len(blocked)==22 and sum(r['可比层数']==r['采集时间相同层数'] for r in blocked)==14
        assert max(float(r['最大逐层时间差秒']) for r in blocked)==.749
        assert len(regions)==88
        assert all('相近层数' in get('S%02d_directory_qc'%i)['reason'] for i in range(1,10))
        assert all('采集时间' in get(k)['reason'] for k in ['local_dual','S06_kernels_qc','S01_energy_qc'])
        assert '目标视野不足' in get('S06_default_qc')['reason']
        for c in controls:
            assert abs(c['delta_pp']-c['enter_pp']+c['exit_pp'])<1e-5
        assert len(get('boundaries')['pair'])==7 and len(get('boundaries')['prm'])==9
        assert get('local_dual')['status']=='blocked'
        for i in range(1,10):assert get('S%02d_directory_qc'%i)['status']=='blocked'
        for k in ['S06_kernels_qc','S01_energy_qc','S06_default_qc']:assert get(k)['status']=='blocked'
        for k in ['S06_AV_qc_only_qc','S01_AV_qc_only_qc']:assert get(k)['status']=='ok' and 'data' not in get(k)
        for k in ['phantom_2','phantom_3']:
            assert abs(get(k+'_check')['class_sum']-100)<.001
        assert len(fields)==sum(len(r['rows']) for r in cases.values())
    write('single_runs',rows);write('all_fields',fields);write('regions',regions);write('same_roi',controls)
    write('local_roi',fixed['roi']);write('checks',checks);write('branches',branches);write('grid',grid)
    print('single',len(rows),'fields',len(fields),'regions',len(regions),'controls',len(controls),'checks',len(checks))
    ph=[dict(get(k)['data']['whole_lung'],**get(k+'_check')) for k in ['phantom_2','phantom_3']]
    return dict(cases=cases,summary=rows,fixed=controls,local=fixed,checks=checks,grid=grid,phantoms=ph)
if __name__=='__main__':
    partial='--partial' in sys.argv
    obj=aggregate(partial)
    if (root/'phase_review.html').exists():
        report=(root/'phase_review.html').read_text(encoding='utf-8-sig')
        (out/('preview.html' if partial else 'review.html')).write_text(report.replace('__DATA__',json.dumps(obj,ensure_ascii=False,allow_nan=False).replace('</','<\\/')),encoding='utf8')
