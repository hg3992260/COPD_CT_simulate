from cohort import cohort,qct
from pathlib import Path
import json
p=cohort/'CASE_06'
f=Path(json.loads((p/'input.json').read_text())['insp'])
while f.parent!=qct.root.parent/'测试数据':
    if f==f.parent:raise ValueError('Bad case root')
    f=f.parent
result=qct.run({'insp':str(f)})
(p/'fresh.json').write_text(json.dumps(result['data'],default=float,allow_nan=False),encoding='utf8')
print(result['note'],len(result['branches']))
