from publish15 import metrics,writepage,regions,areas,read,base,collections,Path,csv
import xlsxwriter as xl,json,math,sys
from openpyxl import load_workbook
def create(db,fields):
    assert len(fields)==167
    out=base/'六例逐项对照.xlsx'
    book=xl.Workbook(out,{'strings_to_urls':False,'strings_to_formulas':False})
    book.set_properties(dict(title='JNDX　LungStation 1.5.0　独立运行对照'))
    style={'font_name':'Microsoft YaHei','font_size':10,'valign':'vcenter','font_color':'#152E3E'}
    def fmt(**kw):return book.add_format({**style,**kw})
    title=fmt(bg_color='#0B2538',font_color='#FFFFFF',font_size=15,bold=True,indent=1)
    sub=fmt(bg_color='#E0F2F4',font_color='#1B4C58',text_wrap=True,indent=1)
    head=fmt(bg_color='#176679',font_color='#FFFFFF',text_wrap=True,bold=True,align='center')
    formats={}
    def cellfmt(shade,num=False):
        key=(shade,num)
        if key not in formats:
            formats[key]=fmt(bg_color=('#FFFFFF','#F1F6F8')[shade],num_format='0.00000000;[Red]-0.00000000;0' if num else 'General')
        return formats[key]
    hi=fmt(bg_color='#FFE8C7',font_color='#833900',bold=True)
    expected={}
    def sheet(name,desc,headers,widths,rows,freeze=2,highlight=None):
        s=book.add_worksheet(name)
        assert len(headers)==len(widths),(name,len(headers),len(widths))
        s.hide_gridlines(2);s.set_zoom(85);s.set_tab_color('#15788B')
        s.set_landscape();s.fit_to_pages(1,0);s.repeat_rows(0,2)
        s.merge_range(0,0,0,len(headers)-1,'JNDX    /    '+name+'      ·      LungStation 1.5.0',title)
        s.merge_range(1,0,1,len(headers)-1,desc,sub)
        s.set_row(0,36);s.set_row(1,34);s.set_row(2,34)
        for j,t in enumerate(headers):s.set_column(j,j,widths[j]);s.write(2,j,t,head)
        s.freeze_panes(3,freeze)
        for n,row in enumerate(rows,3):
            assert len(row)==len(widths),(name,row)
            for j,t in enumerate(row):
                s.write(n,j,t,cellfmt(n%2,isinstance(t,float)))
        s.autofilter(2,0,2+len(rows),len(headers)-1)
        if highlight is not None:s.conditional_format(3,highlight,2+len(rows),highlight,{'type':'cell','criteria':'not between','minimum':-.1,'maximum':.1,'format':hi})
        expected[name]=len(rows)
    over=[];param=[];coverage=[];layers=[];bylobe=[];launch=[];ef=[];hu=[];branches=[];brdiff=[];verify=[];net=[];qc=[]
    modes={'actual':'两次独立运行','fixed':'固定模型输出','repeat':'重复推理差'}
    for name,d in db.items():
        a,b,c=[d[k] for k in modes]
        measured=d['metrics']
        proof=read(base/name/'audit.json')['proof']
        nchange=sum(x[5]!=x[6] for x in measured)
        over.append([name,d['size'][2],a['old'],a['new'],a['delta'],b['delta'],c['delta'],a['volML'],a['lowML'],len(measured),nchange,round(proof[0]['seconds'],2),round(proof[1]['seconds'],2)])
        net.append([name,*d['network'].values(),sum(c['counts'][4:]),c['delta']])
        for i,k,label,unit,group,x,y,z in measured:
            delta=y-x if x!=None and y!=None else None
            pct=delta*100/x if x and delta!=None else None
            param.append([name,regions[i],group,k,label,unit or '—',x,y,delta,pct,'仅一侧有值' if delta is None else '变化' if delta else '相同',z,y-z if y!=None and z!=None else None,z-x if x!=None and z!=None else None])
        for scheme,key in modes.items():
            v=d[scheme]
            counts=v['counts']
            ef.append([name,key,*counts,v['lowEffect'],v['volumeEffect'],v['gainEffect'],v['lossEffect'],v['delta']])
            for i,t in enumerate(v['byLobe']):bylobe.append([name,key,regions[i+3],*t])
            for region,tag in [('add','纳入'),('drop','移出')]:
                info=v[region]
                hu.append([name,key,tag,sum(info['hist']),info['adjacent'],info['exact950'],*(info['pct'] or [None]*5),*info['hist']])
            for i,r in enumerate(v['slices']):
                layer,position=d['instances'][i]
                layers.append([name,key,i+1,layer,position,*r[:9],r[1]*100/r[0] if r[0] else None,r[3]*100/r[2] if r[2] else None,r[9]])
        active={}
        for i,k,_,_,_,x,y,z in measured:active[i,k]='双侧有值' if x!=None and y!=None else '单侧有值'
        for k,label,unit,group in fields.values():
            coverage.append([name,group,k,label,unit or '—',*[active.get((i,k),'无值') for i in range(8)]])
        branchdata=[]
        for mode,key in [('off','关闭'),('on','开启')]:
            f=base/name/mode
            outp=read(f/'output.json')
            pr=read(f/'proof.json')
            q=outp['qc']['insp']
            qc.append([name,key,str(q['inputSize']),str(q['inputSpacing']),q['thickness'],q['kernel'] or '缺失',str(q['huRange']),q['mode'],q['profile'],' / '.join(q['warnings'])])
            for row in pr['inferences']:
                native=any(x['folder']==row['folder'] and x['name']=='tree' for x in pr['inferences'])
                launch.append([name,key,pr['profile'],str(pr['emptyAtStart']),'原始' if native else '标准',row['name'],row['device'],pr['blocks'],pr['seconds'],row['sha256'],pr['labelHash'],pr['exe']])
            bd=collections.defaultdict(list)
            for row in outp['branches']:
                addr=(row['z'],row['y'],row['x'])
                bd[addr].append(row)
                branches.append([name,key,row['branch'],*addr,*[row.get(m) for m in bfields]])
            branchdata.append(bd)
        old,new=branchdata
        for addr in sorted(set(old)|set(new)):
            x,y=old[addr],new[addr]
            state='坐标唯一对应' if len(x)==len(y)==1 else '仅关闭有' if not y else '仅开启有' if not x else '多重对应'
            diffs=[]
            for k in bfields:
                l=x[0].get(k) if len(x)==1 else None
                r=y[0].get(k) if len(y)==1 else None
                diffs.append(r-l if r!=None and l!=None else None)
            brdiff.append([name,*addr,state,','.join(str(r['branch']) for r in x),','.join(str(r['branch']) for r in y),*diffs])
    sheet('六例汇总','单位为百分比的指标以百分点表示差值。独立差值 = 固定同一模型输出的处理差 + 两次推理在同一最近邻回映下的差。橙色为超过 0.1 个百分点的程序复核项。',['病例','原始层数','关闭 LAA %','开启 LAA %','独立差值','固定模型差','推理差','Δ TLV mL','Δ LAAvol mL','对照项','变化项','关闭用时 s','开启用时 s'],[15,13,18,18,17,17,17,18,18,11,11,14,14],over,1,4)
    header=['病例','区域','分组','参数','名称','单位','关闭','开启','差值','相对变化 %','状态','第二轮最近邻','边界处理差','重复推理差']
    sheet('区域逐项对比','两次均从原始 DICOM 启动，独立空缓存。差值 = 开启 − 关闭。相对变化 = 差值 / 关闭值 × 100，分母为零时留空。分解基准为第二轮模型输出的最近邻回映结果。边界处理差为开启值减基准，重复推理差为基准减关闭值。',['病例','区域','分组','参数','名称','单位','关闭','开启','差值','相对变化 %','状态','第二轮最近邻','边界处理差','重复推理差'],[14,12,18,19,29,11,22,22,22,22,14,22,22,22],param,4)
    with (base/'区域逐项对比.csv').open('w',newline='',encoding='utf-8-sig') as f:
        wr=csv.writer(f);wr.writerow(header);wr.writerows(param)
    sheet('逐层计数','看板层号从 1 开始，按 LPS 方向。低密度为 HU < −950。切片贡献使用全肺分母，各层相加得到本病例该方案的全肺差值。无肺区时层内百分比留空。',['病例','对照','层号','DICOM 实例','Z mm','前肺体素','前低密度','后肺体素','后低密度','纳入','纳入低密度','移出','移出低密度','叶间改判','前层内 %','后层内 %','贡献 / 百分点'],[14,19,11,15,16,14,14,14,14,11,15,11,15,13,17,17,20],layers,3)
    sheet('全肺变化分解','两种等价分解。分子贡献与分母贡献之和等于总差，纳入贡献与移出贡献之和也等于总差。数量为体素，贡献为百分点。',['病例','对照','前体素','前低密度','后体素','后低密度','纳入','纳入低密度','移出','移出低密度','叶间改判','分子贡献','分母贡献','纳入贡献','移出贡献','总差'],[14,19,14,14,14,14,10,14,10,14,13,17,17,17,17,17],ef,2,15)
    sheet('按叶归因','按纳入后或移出前的叶别给全肺贡献分组。肺叶内部重新归属不影响全肺计数。单叶自身的 LAA 变化见区域逐项对比。',['病例','对照','肺叶','纳入体素','其中低密度','移出体素','其中低密度','全肺贡献 / 百分点'],[15,21,15,15,15,15,15,23],bylobe,3)
    sheet('边界HU分布','HU 分箱左闭右开，恰好 −950 的体素单列供核查，已包含在 −950 至 −925 档。邻接指在对侧掩膜的三维 26 邻域内有肺体素。',['病例','对照','方向','体素数','邻接','等于−950','P5','P25','中位 HU','P75','P95','<−1000','−1000 至 −975','−975 至 −950','−950 至 −925','−925 至 −900','−900 至 −800','−800 至 −600','−600 至 −250','≥−250'],[14,20,11,11,11,13,15,15,15,15,15]+[16]*9,hu,3)
    controls=read(base/'CASE_04/controls.json')
    sheet('第4例阶梯','固定第二次模型输出，按最近邻回映后本层肺区与上下相邻肺区的关系分组。仅列存在肺区的层。',['层号','相邻层关系','前一层肺体素','本层肺体素','后一层肺体素','纳入','纳入低密度','移出','移出低密度','全肺贡献 / 百分点'],[11,23,17,17,17,12,15,12,15,23],controls['rows'],2)
    steps=[]
    for k,name in [('center','中心点三线性插值'),('sampling','无平滑 · 八点采样'),('smooth','三轴平滑 · 中心点插值'),('plane','仅平面内平滑与采样'),('both','完整三轴平滑与八点采样')]:
        entry=controls['variants'][k]
        steps.append([name,entry['LAA'],entry['delta'],entry['volML']])
    sheet('第4例方法对照','仅作归因分析。五个方案共享第二次推理的同一肺叶输出，对照基准均为最近邻回映。各方案不能直接相加。',['对照方案','LAA−950 %','较最近邻差值 / 百分点','肺容积变化 mL'],[32,23,29,23],steps,1)
    sheet('推理一致性','按体素比较本轮两次新生成的模型掩膜。原始和标准解剖列包含非肺组织。标准肺叶仅比较五叶与背景。',['病例','原始解剖差异','标准解剖差异','标准肺叶差异','气道血管差异','最近邻回映后差异','LAA 推理差 / 百分点'],[15,18,18,18,18,21,24],net,1)
    bh=['近端 LD mm','远端 LD mm','BA','长度 mm','迂曲度','截面数','LA mm²','WA mm²','LD mm','WA%','Pi mm','等效 Pi mm']
    sheet('分支原值','保留 EXE 的分支编号和采样坐标。Z 对应看板层号，X、Y 为数组下标。缺测项留空。',['病例','上采样','分支','Z','Y','X',*bh],[14,12,10,10,10,10]+[18]*len(bh),branches,3)
    sheet('分支坐标差','仅在相同采样坐标且两边各有一个分支时计算开启减关闭。坐标相同不能证明解剖同源，编号变化或缺项可在原值表核对。',['病例','Z','Y','X','匹配状态','关闭编号','开启编号',*['Δ '+t for t in bh]],[14,10,10,10,18,14,14]+[18]*len(bh),brdiff,4)
    sheet('参数覆盖','列出本版看板的全部 167 个字段。双侧表示关闭和开启两次运行均有值。无值表示当前单期数据或算法未提供，不按零处理。',['病例','分组','参数','名称','单位',*regions],[14,19,21,30,10]+[15]*8,coverage,3)
    sheet('质控记录','重建核仅核验，按原始 HU 定量。输出网格采用标准肺叶回映。警告取自每次实际输出。',['病例','上采样','原始矩阵','输入间距 mm','层厚 mm','重建核','HU 范围','模式','网格','复核提示'],[14,12,22,30,12,14,25,12,12,100],qc,2)
    sheet('运行证据','每次调用已安装的 EXE，使用全新的用户配置目录。每次记录三个新生成的模型文件。分块和秒数按整次运行统计，不重复求和。',['病例','上采样','独立配置目录','初始为空','网格','输出','设备','分块数','秒','模型输出 SHA256','肺叶结果 SHA256','程序 SHA256'],[14,12,48,13,12,13,11,10,12,70,70,70],launch,2)
    book.close()
    with (base/'汇总.json').open('w',encoding='utf8') as f:json.dump(dict(summary=over,sheets=expected),f,ensure_ascii=False,indent=2)
    wb=load_workbook(out,read_only=True,data_only=True)
    for tab,n in expected.items():assert wb[tab].max_row==n+3,(tab,n,wb[tab].max_row)
    wb.close()
    print('Workbook checked',expected)
bfields=['proximalLD','distalLD','BA','length','tortuosity','sections','LA','WA','LD','WApc','Pi','equivalentPi']
if __name__=='__main__':
    db,mapping=metrics()
    writepage(db)
    create(db,mapping)
