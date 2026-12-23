"""Conservative structured JobPosting verification; no login or access bypass."""
import json,re,datetime, pathlib, urllib.parse, urllib.request, concurrent.futures
from html.parser import HTMLParser
ROOT=pathlib.Path(__file__).resolve().parents[1]
class LD(HTMLParser):
 def __init__(self): super().__init__(); self.active=False; self.buf=[]; self.items=[]
 def handle_starttag(self,t,a):
  if t=='script' and dict(a).get('type','').lower()=='application/ld+json': self.active=True; self.buf=[]
 def handle_data(self,d):
  if self.active:self.buf.append(d)
 def handle_endtag(self,t):
  if t=='script' and self.active:
   self.active=False
   try:self.items.append(json.loads(''.join(self.buf)))
   except ValueError:pass

def postings(x):
 if isinstance(x,list):
  for a in x:yield from postings(a)
 elif isinstance(x,dict):
  if 'JobPosting' in ([x.get('@type')] if isinstance(x.get('@type'),str) else x.get('@type',[])):yield x
  yield from postings(x.get('@graph',[]))

def allowed(u):
 p=urllib.parse.urlparse(u); h=p.hostname or ''
 return p.scheme=='https' and any(h==d or h.endswith('.'+d) for d in ['104.com.tw','1111.com.tw','yes123.com.tw','taiwanjobs.gov.tw','sukiya-jp.com.tw','matsuyafoods.com.tw','518.com.tw'])

def evaluate(r, jobs, brand, today):
 # Only existing single-store leads with unambiguous structured salary, location and expiry.
 if r.get('verified') or r.get('review') or r.get('status')!='current' or r.get('grade')=='C':return None,'既有審核／歷史／高風險，保留'
 if not r.get('storeName') or not r.get('city'):return None,'缺少明確門市或地區'
 role={'一般兼職':'一般兼職','兼職':'一般兼職','一般全職':'一般正職','全職':'一般正職','一般正職':'一般正職','儲備幹部':'儲備幹部'}.get(r.get('roleName'))
 if not role:return None,'職務需人工辨識'
 if any(r.get(k) for k in ['attendanceBonus','nightAllowance','holidayAllowance','otherAllowance','performanceBonus','roleAllowance','regionAllowance']):return None,'含津貼或條件，需複核'
 if len(jobs)!=1:return None,'非單一結構化職缺'
 j=jobs[0]; title=str(j.get('title','')); org=str(j.get('hiringOrganization',{}).get('name','')); desc=str(j.get('description',''))
 if brand.lower() not in (title+' '+org).lower() or r['storeName'] not in title:return None,'品牌／門市未明確吻合'
 if re.search('夜班|大夜|深夜|假日|輪班|工程師|主管|副店長|店長|全勤|津貼|獎金|考核|最高',title+' '+desc):return None,'班別或薪資條件需複核'
 if not any(t in title for t in {'一般兼職':['兼職','計時','工讀'],'一般正職':['正職','全職'],'儲備幹部':['儲備幹部']}[role]):return None,'職務未吻合'
 if role!='儲備幹部' and '儲備' in title:return None,'職務衝突'
 loc=j.get('jobLocation',[]); loc=loc if isinstance(loc,list) else [loc]; cities=[str(a.get('address',{}).get('addressLocality','')) for a in loc if isinstance(a,dict)]
 if len(cities)!=1 or cities[0].replace('臺','台')!=r['city'].replace('臺','台'):return None,'地區未吻合'
 posted=str(j.get('datePosted',''))[:10]; expiry=str(j.get('validThrough',''))[:10]
 try:
  if not (datetime.date.fromisoformat(posted)<=today<=datetime.date.fromisoformat(expiry)) or posted[:4]!=str(today.year):return None,'刊登日期／有效期不符'
 except ValueError:return None,'缺少有效日期'
 if re.search(r'20\d{2}\s*年|生效|到職日起|調薪',title+' '+desc):return None,'年度或生效條件需複核'
 b=j.get('baseSalary',{}); v=b.get('value',{}) if isinstance(b,dict) else {}; unit='hourly' if role=='一般兼職' else 'monthly'
 if not isinstance(v,dict) or b.get('currency')!='TWD' or v.get('unitText')!=('HOUR' if unit=='hourly' else 'MONTH'):return None,'幣別／單位不符'
 lo=v.get('minValue',v.get('value')); hi=v.get('maxValue',v.get('value'))
 if not isinstance(lo,(int,float)) or lo<=0 or lo!=r.get('salaryMin') or hi!=r.get('salaryMax',lo) and not (r.get('salaryMax') is None and hi==lo):return None,'薪資金額未完全吻合'
 if lo<(205 if today.year>=2027 else 196) and unit=='hourly':return None,'低於已知最低時薪，待查'
 return dict(year=str(today.year),role=role,scope=r['city']+r['storeName'],amount=lo,unit=unit,basis='公開招募起薪',url=r['sourceUrl'],checked=str(today),effective='',state='現行有效',grade='B',notes='自動核對單一 JobPosting：'+title+'；刊登 '+posted+'；有效至 '+expiry,validThrough=expiry,method='auto_structured'), '結構化證據吻合'

def main():
 seed=json.loads((ROOT/'data.js').read_text().removeprefix('window.SEED=').rstrip(';\n')); today=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date(); path=ROOT/'review-results.json'; old=json.loads(path.read_text()) if path.exists() else {}; prev={str(x['id']):x for x in old.get('results',[])}; names={b['id']:b['name'] for b in seed['brands']}; rows=[r for r in seed['salaries'] if not r.get('verified')]; urls=sorted({r.get('sourceUrl') for r in rows if r.get('sourceUrl') and allowed(r['sourceUrl'])}); cursor=int(old.get('cursor',0))%max(1,len(urls)); batch=(urls[cursor:]+urls[:cursor])[:12]
 def fetch(u):
  try:
   # Honor robots.txt, fail closed if unavailable.
   import urllib.robotparser
   p=urllib.parse.urlparse(u); rp=urllib.robotparser.RobotFileParser(p.scheme+'://'+p.netloc+'/robots.txt'); rp.read()
   if not rp.can_fetch('SalarySourceMonitor',u):return [],'robots 不允許'
   with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'SalarySourceMonitor/1.0'}),timeout=12) as f:
    if not allowed(f.geturl()):return [],'轉址來源不在允許清單'
    h=LD();h.feed(f.read(2000000).decode(f.headers.get_content_charset() or 'utf-8',errors='replace'))
   return list(postings(h.items)),None
  except Exception as e:return [],str(e)[:180]
 import socket;socket.setdefaulttimeout(12)
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool: fetched=dict(zip(batch,pool.map(fetch,batch)))
 for r in rows:
  u=r.get('sourceUrl'); key=str(r['id'])
  if u not in fetched:
   if not u or not allowed(u):prev[key]={'id':r['id'],'status':'pending','reason':'缺少可查核來源或不在允許清單'}
   continue
  jobs,err=fetched[u]; review,reason=(None,err) if err else evaluate(r,jobs,names[r['brandId']],today); prev[key]={'id':r['id'],'status':'approved' if review else 'error' if err else 'pending','reason':reason,'checked':str(today),'review':review}
 path.write_text(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cursor':(cursor+len(batch))%max(1,len(urls)),'total_urls':len(urls),'batch_urls':len(batch),'results':list(prev.values())},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
