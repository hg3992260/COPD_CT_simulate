from grid_compare import *
def publish(partial=False):
    obj=collect(partial)
    src=(root/'grid_review.html').read_text(encoding='utf8')
    out=base/('preview.html' if partial else 'review.html')
    out.write_text(src.replace('__DATA__',json.dumps(obj,ensure_ascii=False,allow_nan=False,default=lambda x:x.item()).replace('</','<\\/')),encoding='utf8')
    print(len(obj['factors']),'cases',len(obj['rows']),'rows',len(obj['regional']),'region-fields')
if __name__=='__main__':publish('--partial' in sys.argv)
