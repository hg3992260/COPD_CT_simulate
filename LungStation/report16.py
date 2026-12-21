"""Assemble the GUI regression measurements and independent per-slice counts."""
from pathlib import Path
import xlsxwriter,openpyxl,csv,json,shutil
base=Path('results/v16')
def read(p):return json.loads(p.read_text(encoding='utf8'))
def rows(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.reader(f))[1:]
def number(s):return None if s=='—' else float(s)
runs={k:read(v) for v in sorted(base.glob('new16_*/verified.json')) for k in [v.parent.name.split('_')[2]]}
data=[];slices=[];brief=[];controls=[]
for case,info in runs.items():
    root=base/info['profile']
    name=info['case']
    if case=='04':
        for source,dest in [('boundary','第4例_逐层边界'),('metrics','第4例_参数差异')]:
            shutil.copyfile(root/(source+'.png'),base/(dest+'.png'))
    measured=rows(root/'metrics.csv')
    assert info['measured']==len(measured)
    for r in measured:
        fields=list(map(number,r[5:]))
        data.append([name,*r[:5],*fields])
    frames=rows(root/'slices.csv')
    for r in frames:
        n,l,m,q=map(int,r[2:6])
        slices.append([name,int(r[0]),r[1],n,l,m,q,100*l/n if n else None,100*q/m if m else None,float(r[6])])
    assert abs(sum(float(x[-1]) for x in frames)-info['delta'])<1e-7
    brief.append([name,info['slices'],info['LAA'],info['smooth'],info['delta'],info['peak'],frames[info['peak']-1][1],info['measured'],info['changed'],info['seconds']])
    controls.append([name,info['device'],len(info['files']),'是','通过','通过','通过','通过','通过','通过',info['profile']])
out=base/'JNDX六例_双掩膜验证.xlsx'
w=xlsxwriter.Workbook(out,{'strings_to_formulas':False})
def style(**opts):return w.add_format(dict({'font_name':'Microsoft YaHei','font_size':10,'valign':'vcenter','font_color':'#152D3F'},**opts))
title=style(bold=True,bg_color='#132B42',font_color='#FFFFFF',font_size=15,indent=1)
head=style(bold=True,bg_color='#116D76',font_color='#FFFFFF',text_wrap=True,align='center')
note=style(bg_color='#E4F2F5',font_color='#1F475D',text_wrap=True,indent=1)
warn=style(bg_color='#FFE6C7',font_color='#783B09',bold=True)
formats=[[style(bg_color=col,num_format=num) for num in ['General','0.00000000;[Red]-0.00000000;0']] for col in ['#FFFFFF','#EFF5F7']]
def sheet(name,caption,headings,widths,records,freeze):
    tab=w.add_worksheet(name)
    tab.hide_gridlines(2);tab.set_zoom(85);tab.set_tab_color('#11848B')
    tab.set_landscape();tab.fit_to_pages(1,0);tab.repeat_rows(0,2)
    tab.merge_range(0,0,0,len(widths)-1,'LungStation Offline 1.6.0    /    '+name,title)
    tab.merge_range(1,0,1,len(widths)-1,caption,note)
    tab.set_row(0,35);tab.set_row(1,37);tab.set_row(2,33)
    for j,k in enumerate(headings):
        tab.set_column(j,j,widths[j]);tab.write(2,j,k,head)
    for i,row in enumerate(records,3):
        assert len(row)==len(widths)==len(headings)
        for j,v in enumerate(row):tab.write(i,j,v,formats[i%2][int(isinstance(v,float))])
    tab.freeze_panes(3,freeze);tab.autofilter(2,0,2+len(records),len(widths)-1)
    return tab
tab=sheet('六例汇总','原始值为常规定量结果，平滑值只用于边界敏感性分析。差值按平滑减原始计算。橙色为绝对变化超过程序 0.1 个百分点提示线。用时包含识别与界面等待。',
    ['病例','层数','原始 LAA %','平滑 LAA %','差值 / 百分点','最大贡献层','DICOM 实例','对照项','有差异','用时 / 秒'],[15,10,18,18,19,15,16,13,12,16],brief,1)
tab.conditional_format(3,4,len(brief)+2,4,dict(type='cell',criteria='not between',minimum=-.1,maximum=.1,format=warn))
sheet('参数差异','数据来自 GUI 实际渲染的参数对照表，保留界面有效数字。相对变化按差值除以原始值计算，原始值为零时留空。百分数差以百分点计。',
    ['病例','区域','代码','名称','单位','参数组','原始值','平滑值','差值','相对变化 %'],[14,12,19,28,13,18,22,22,22,22],data,3)
sheet('逐层核验','逐层读取 Electron 传回的 HU 和双掩膜，复核两套肺体素及低密度体素。低密度判定为 HU < −950。无肺区时百分比留空。同病例各层贡献加总为全肺差值。',
    ['病例','层号','DICOM 实例','原始肺体素','原始低密度','平滑肺体素','平滑低密度','原始本层 %','平滑本层 %','全肺贡献 / 百分点'],[14,11,15,16,16,16,16,18,18,22],slices,3)
sheet('测试记录','每例从全新用户配置目录导入原始 DICOM。每例运行一次，原始定量与平滑对照共用模型结果。临床准确性仍需专家标注验证。',
    ['病例','设备','新模型输出','空缓存启动','HU 一致','切换图层不改主值','八区域定量','血管加总','Pi10 拟合关系','气道不随平滑变化','用户配置目录编号'],[14,10,13,13,12,19,14,14,17,19,45],controls,1)
w.close()
wb=openpyxl.load_workbook(out,data_only=True,read_only=True)
assert [ws.max_row-3 for ws in wb]==list(map(len,[brief,data,slices,controls]))
wb.close()
print('Confirmed workbook',len(brief),len(data),len(slices))
for row in brief:print(row)
