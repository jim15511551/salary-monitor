import json, pathlib, hashlib, urllib.request, urllib.parse, re, datetime, concurrent.futures
from html.parser import HTMLParser
root=pathlib.Path(__file__).resolve().parents[1]
class Text(HTMLParser):
 def __init__(self): super().__init__(); self.skip=0; self.parts=[]
 def handle_starttag(self,t,a):
  if t in ('script','style'): self.skip+=1
 def handle_endtag(self,t):
  if t in ('script','style'): self.skip=max(0,self.skip-1)
 def handle_data(self,d):
  if not self.skip: self.parts.append(d)
def main():
 seed=json.loads((root/'data.js').read_text().removeprefix('window.SEED=').rstrip(';\n'))
 path=root/'monitor.json'; old=json.loads(path.read_text()) if path.exists() else {}; prev={x['url']:x for x in old.get('sources',[])}
 urls=sorted({r['review']['url'] for r in seed['salaries'] if r.get('review',{} ) and r['review'].get('url') and urllib.parse.urlparse(r['review']['url']).scheme=='https'})
 def check(url):
  p=prev.get(url,{}); result={'url':url,'hash':p.get('hash'),'status':'error'}
  try:
   req=urllib.request.Request(url,headers={'User-Agent':'SalarySourceMonitor/1.0 (public source availability check)'})
   with urllib.request.urlopen(req,timeout=15) as f: raw=f.read(2000000).decode(f.headers.get_content_charset() or 'utf-8',errors='replace')
   parser=Text(); parser.feed(raw); text=' '.join(' '.join(parser.parts).split()); matches=re.findall(r'.{0,35}(?:時薪|月薪|起薪|薪資|待遇|年終).{0,70}',text)[:30]; digest=hashlib.sha256('\n'.join(matches or [text]).encode()).hexdigest(); result.update(hash=digest,status='baseline' if not p.get('hash') else 'changed' if digest!=p['hash'] else 'unchanged',excerpts=matches)
  except Exception as e: result['error']=str(e)[:250]
  return result
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool: rows=list(pool.map(check,urls))
 path.write_text(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':rows},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
