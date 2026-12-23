"""V3: structured evidence, explicit non-approval reasons, bounded discovery."""
import json,re,datetime,pathlib,concurrent.futures,collections
from source import allowed,fetch,Page,postings,joblinks
ROOT=pathlib.Path(__file__).resolve().parents[1]
TZ=datetime.timezone(datetime.timedelta(hours=8))
def norm(s):return re.sub(r'\s+','',str(s or '')).replace('臺','台').lower()
def role_of(s):
 s=norm(s)
 if re.search('行政|工程師|總公司|辦公室|會計|人資|物流|假日|實習',s):return None
 if re.search('儲備店長|副店長|區經理|區域主管|店長|襄理|副理|經理',s):return None
 if '儲備幹部' in s:return '儲備幹部'
 night=bool(re.search('大夜|深夜|夜班',s))
 pt=bool(re.search('兼職|計時|工讀',s));ft=bool(re.search('全職|正職',s))
 if pt==ft:return None
 return ('夜班' if night else '一般')+('兼職' if pt else '正職')
def brand_ids(text,brands):
 t=norm(text)
 matched=[]
 for b in brands:
  aliases=[b['name']]+b.get('aliases','').split('、')
  aliases=[norm(a) for a in aliases if a and '善商' not in a]
  if any(a and a in t for a in aliases):matched.append(b['id'])
 return matched
def valid_job(j,brands,today):
 title=str(j.get('title','')); org=j.get('hiringOrganization') or {}; org=org if isinstance(org,dict) else {}
 matches=brand_ids(title+' '+str(org.get('name','')),brands)
 if len(matches)!=1:return None,'品牌未明確唯一'
 role=role_of(title)
 if not role:return None,'職務未明確或非門市職務'
 desc=str(j.get('description',''))
 if re.search(r'含全勤|含津貼|含獎金|含加班|含績效|包含全勤|包含津貼|另含|最高可|考核後|調薪|生效|20[0-9]{2}\s*年',title+' '+desc):return None,'薪資條件／年度需人工複核'
 loc=j.get('jobLocation',[]);loc=loc if isinstance(loc,list) else [loc]
 if len(loc)!=1 or not isinstance(loc[0],dict):return None,'地點不唯一'
 addr=loc[0].get('address') or {}
 if not isinstance(addr,dict):return None,'地區資料不足'
 city=next((str(addr.get(k) or '').replace('臺','台') for k in ('addressRegion','addressLocality') if re.fullmatch(r'[\u4e00-\u9fff]{2,3}[縣市]',str(addr.get(k) or ''))),'')
 if not re.fullmatch(r'[\u4e00-\u9fff]{2,3}[縣市]',city):return None,'缺少明確縣市'
 street=str(addr.get('streetAddress') or '').strip()
 if not street:return None,'缺少完整門市地址'
 posted=str(j.get('datePosted',''))[:10];expiry=str(j.get('validThrough',''))[:10]
 try:
  if not (datetime.date.fromisoformat(posted)<=today<=datetime.date.fromisoformat(expiry)):return None,'刊登日期／有效期限不符'
 except ValueError:return None,'缺少有效日期'
 b=j.get('baseSalary') or {}; v=b.get('value',{}) if isinstance(b,dict) else {}
 unit='hourly' if '兼職' in role else 'monthly'
 if not isinstance(v,dict) or b.get('currency')!='TWD' or v.get('unitText')!=('HOUR' if unit=='hourly' else 'MONTH'):return None,'缺少明確新台幣薪資及單位'
 lo=v.get('minValue',v.get('value'));hi=v.get('maxValue',v.get('value'))
 if any(type(x) not in (int,float) or not 0<x<10000000 for x in (lo,hi)) or hi<lo:return None,'薪資區間無法確認'
 return dict(brandId=matches[0],role=role,city=city,scope=city+'｜'+street,amount=lo,maximum=hi,unit=unit,posted=posted,validThrough=expiry,title=title),'結構化職缺資料明確'
def evaluate(r,jobs,brands,today):
 if r.get('verified') or r.get('review') or r.get('status') not in ('current','needs_review') or r.get('grade')=='C':return None,'歷史／高風險／已有審核，保留'
 if len(jobs)!=1:return None,'非單一結構化職缺'
 v,reason=valid_job(jobs[0],brands,today)
 if not v:return None,reason
 if v['brandId']!=r['brandId'] or v['role']!=role_of(r.get('roleName')):return None,'品牌或職務不吻合'
 if r.get('city') and norm(r['city'])!=norm(v['city']):return None,'地區不吻合'
 if r.get('storeName') and norm(r['storeName']) not in norm(v['title']+' '+v['scope']):return None,'門市不吻合'
 if any(r.get(k) for k in ['attendanceBonus','nightAllowance','holidayAllowance','otherAllowance','performanceBonus','roleAllowance','regionAllowance']):return None,'原始資料含津貼，需複核'
 if re.search('含全勤|含津貼|含獎金|含加班|最高可',str(r.get('rawText',''))):return None,'原始薪資條件需複核'
 if r.get('payType')!=v['unit'] or r.get('salaryMin')!=v['amount'] or (r.get('salaryMax') if r.get('salaryMax') is not None else r.get('salaryMin'))!=v['maximum']:return None,'原始薪資金額／單位未吻合'
 return dict(year=str(today.year),role=v['role'],scope=v['scope'],amount=v['amount'],unit=v['unit'],basis='公開招募起薪',url=r['sourceUrl'],checked=str(today),effective='',state='現行有效',grade='B',notes='單一結構化職缺：'+v['title']+'；上限 '+str(v['maximum'])+'；刊登 '+v['posted']+'；有效至 '+v['validThrough'],validThrough=v['validThrough'],method='auto_structured'),'結構化證據吻合'
def inspect(u):
 try:
  page=Page();page.feed(fetch(u));return list(postings(page.items)),list(joblinks(u,page.links)),None
 except Exception as e:return [],[],str(e)[:180]
def main():
 seed=json.loads((ROOT/'data.js').read_text().removeprefix('window.SEED=').rstrip(';\n'))
 today=datetime.datetime.now(TZ).date(); path=ROOT/'review-results.json';old=json.loads(path.read_text()) if path.exists() else {}
 prev={str(x['id']):x for x in old.get('results',[])}; brands=seed['brands'];rows=[r for r in seed['salaries'] if not r.get('verified')]
 urls=sorted({u for r in seed['salaries'] for u in [r.get('sourceUrl'),(r.get('review') or {}).get('url')] if allowed(u or '')})
 cursor=int(old.get('cursor',0))%max(1,len(urls));batch=(urls[cursor:]+urls[:cursor])[:12]
 discovered={x['url']:x for x in old.get('discoveries',[]) if allowed(x.get('url','')) and x.get('url') not in urls}
 extras=sorted(discovered,key=lambda u:(discovered[u].get('checked',''),u))[:4]
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:fetched=dict(zip(batch+extras,pool.map(inspect,batch+extras)))
 seen=dict(old.get('url_checks',{}))
 for u,(jobs,links,err) in fetched.items():
  if u in urls:seen[u]={'checked':str(today),'status':'error' if err else 'ok','reason':err or '已讀取'}
  for link in links[:12]:
   if link not in urls and link not in discovered and len(discovered)<250:discovered[link]={'url':link,'source':u,'status':'pending','reason':'新職缺連結，尚未檢查'}
  if u in discovered:
   try:v,reason=valid_job(jobs[0],brands,today) if len(jobs)==1 else (None,'非單一結構化職缺')
   except Exception:v,reason=None,'結構化格式需人工確認'
   discovered[u].update(checked=str(today),status='error' if err else 'lead' if v else 'pending',reason=err or reason,evidence=v)
 for r in rows:
  u=r.get('sourceUrl');key=str(r['id'])
  if not allowed(u or ''):
   prev[key]={'id':r['id'],'status':'pending','reason':'缺少可查核來源或不在允許清單'};continue
  if u not in fetched:continue
  jobs,_,err=fetched[u]
  try:review,reason=(None,err) if err else evaluate(r,jobs,brands,today)
  except Exception as e:review,reason=None,'結構化格式需人工確認'
  prev[key]={'id':r['id'],'status':'approved' if review else 'error' if err else 'pending','reason':reason,'checked':str(today),'review':review}
 next_cursor=(cursor+len(batch))%max(1,len(urls))
 result={'version':3,'checked_at':datetime.datetime.now(TZ).isoformat(),'cursor':next_cursor,'total_urls':len(urls),'batch_urls':len(batch),'url_checks':seen,'results':list(prev.values()),'discoveries':list(discovered.values())}
 tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2));tmp.replace(path)
if __name__=='__main__':main()
