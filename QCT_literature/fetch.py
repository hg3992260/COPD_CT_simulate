import json,csv,urllib.request as r,xml.etree.ElementTree as E,time
d=json.load(open('search.json',encoding='utf8'))
ids=sorted(set(i for q,a in d.values() for i in a))
print(len(ids))
out=[]
for n in range(0,len(ids),100):
 time.sleep(.5)
 b=r.urlopen('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&retmode=xml&id='+','.join(ids[n:n+100]),timeout=25).read()
 for x in E.fromstring(b).findall('PubmedArticle'):
  def t(p):return ''.join(x.find(p).itertext()) if x.find(p)!=None else ''
  i=t('.//PMID')
  out.append([i,t('.//PubDate/Year') or t('.//PubDate/MedlineDate')[:4],t('.//ArticleTitle'),t('.//ISOAbbreviation'),t('.//ArticleId[@IdType="doi"]'), '、'.join(k for k,(q,a) in d.items() if i in a),'https://pubmed.ncbi.nlm.nih.gov/'+i+'/', ' '.join(''.join(y.itertext()) for y in x.findall('.//AbstractText'))])
with open('PubMed.csv','w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow('PMID Year Title Journal DOI Topics URL'.split());w.writerows(a[:-1] for a in out)
json.dump(out,open('abstracts.json','w',encoding='utf8'),ensure_ascii=False)
print(len(out))
