"""V7 public salary monitor. No API key needed for inbox/known source mode."""
from __future__ import annotations
import datetime as dt, hashlib, json, os, pathlib, re, urllib.parse as urlparse
from concurrent.futures import ThreadPoolExecutor
from source_monitor import allowed, fetch, Page, postings, joblinks
ROOT=pathlib.Path(__file__).resolve().parent
TZ=dt.timezone(dt.timedelta(hours=8))
CORE={1,2,3,4,5,6,7,8,9,10,11,13,14}
ROLES=['一般兼職','夜班兼職','一般正職','夜班正職','儲備幹部','副店長','店長','區域主管','儲備店長','經驗正職','儲備組長','儲備副店長','餐廳襄理','正職／儲備混合']
CITIES=set('台北市 新北市 基隆市 桃園市 新竹市 新竹縣 苗栗縣 台中市 彰化縣 南投縣 雲林縣 嘉義市 嘉義縣 台南市 高雄市 屏東縣 宜蘭縣 花蓮縣 台東縣 澎湖縣 金門縣 連江縣'.split())
ALIAS={1:['sukiya','すき家'],2:['hamasushi','はま寿司','濱壽司'],3:['松屋','matsuya'],4:['吉野家','yoshinoya'],5:['宇奈','unatoto'],6:['やよい軒','彌生軒','yayoi'],7:['大戶屋','大戸屋','ootoya'],8:['丸龜製麵','丸亀製麵','marugame'],9:['壽司郎','スシロー','sushiro'],10:['藏壽司','くら寿司','kurasushi'],11:['爭鮮迴轉壽司','爭鮮迴轉'],13:['合點壽司','がってん寿司'],14:['magictouch','点爭鮮','點爭鮮'],15:['麥當勞',"mcdonald's"],16:['摩斯漢堡','mosburger'],17:['肯德基','kfc'],18:['必勝客','pizzahut'],19:['王品','石二鍋','西堤'],20:['瓦城'],21:['八方雲集'],22:['三商巧福','三商炸雞','三商餐飲']}
def norm(s): return re.sub(r'\s+','',str(s or '')).replace('臺','台').lower()
def read_json(p,default):
 if not p.exists(): return default
 return json.loads(p.read_text(encoding='utf-8'))
def write_json(p,data):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def clean_url(u):
 if not isinstance(u,str) or len(u)>1500 or not allowed(u):return ''
 p=urlparse.urlsplit(u)
 # Some yes123/TaiwanJobs job identifiers live in the query; retain them.
 pairs=[(k,v) for k,v in urlparse.parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in {'from','agent','mid','ref','source'}]
 return urlparse.urlunsplit((p.scheme,p.netloc,p.path,urlparse.urlencode(sorted(pairs)), ''))
def get_date(x):
 try:return dt.date.fromisoformat(str(x)[:10])
 except (ValueError,TypeError):return None
def role_of(t):
 t=norm(t)
 if re.search(r'總公司|行政|工廠|中央廚房|物流|會計|招募專員|人資|工程|身心障礙|實習|廚師|清潔員|洗碗',t):return None
 if any(x in t for x in ['儲備店長','儲備副店長','儲備組長','襄理','副店長','區經理','店長','經理','副理']):return None # management roles require manual scope check
 if '儲備幹部' in t:return '儲備幹部'
 night=bool(re.search('大夜|深夜|夜班',t))
 pt=bool(re.search('兼職|計時|工讀',t));ft=bool(re.search('全職|正職|正社員',t))
 if pt==ft:return None
 return ('夜班' if night else '一般')+('兼職' if pt else '正職')
def brand_of(title):
 t=norm(title); m=[i for i,a in ALIAS.items() if any(norm(x) in t for x in a)]
 return m[0] if len(m)==1 else None
def inspect_job(j,today):
 title=str(j.get('title',''))[:300]; b=brand_of(title); role=role_of(title)
 if not b or not role:return None,'品牌／門市職務未唯一確認（僅標題辨認）'
 desc=re.sub('<[^>]*>',' ',str(j.get('description','')))
 # Conservative: exclude any conditional pay, rotation, training or future announcement.
 if re.search(r'含.{0,5}(津貼|獎金|全勤|加班|績效)|包含|輪調|調動|考核|試用|培訓|訓練期間|假日加給|最高可|調薪|生效|面議|時段|[0-9]+元[/／]時加給',title+' '+desc):
  return None,'存在津貼／輪調／培訓等條件，待人工複核'
 loc=j.get('jobLocation');loc=loc if isinstance(loc,list) else [loc]
 if len(loc)!=1 or not isinstance(loc[0],dict):return None,'非單一地區'
 a=loc[0].get('address');a=a if isinstance(a,dict) else {}
 city=next((norm(a.get(k)) for k in ('addressRegion','addressLocality') if norm(a.get(k)) in CITIES),'')
 street=str(a.get('streetAddress') or '').strip()[:180]
 country=a.get('addressCountry')
 if isinstance(country,dict):country=country.get('name')
 if not city or not street or (country and norm(country) not in ('tw','taiwan','台灣','中華民國','taiwan,provinceofchina')):return None,'地區／地址未確認'
 posted=get_date(j.get('datePosted'));expiry=get_date(j.get('validThrough'))
 if not posted or not expiry or not posted<=today<=expiry or posted.year!=today.year:return None,'刊登或有效期限不明／跨年度'
 sal=j.get('baseSalary');sal=sal if isinstance(sal,dict) else {};v=sal.get('value');v=v if isinstance(v,dict) else {}
 unit='hourly' if '兼職' in role else 'monthly'
 if sal.get('currency')!='TWD' or v.get('unitText')!=('HOUR' if unit=='hourly' else 'MONTH'):return None,'薪資幣別／單位無法確認'
 lo=v.get('minValue',v.get('value'));hi=v.get('maxValue',v.get('value'))
 bounds=(150,1000) if unit=='hourly' else (20000,300000)
 if any(type(x) not in (int,float) or not bounds[0]<=x<=bounds[1] for x in (lo,hi)) or hi<lo:return None,'薪資數值異常或缺少區間'
 return dict(brandId=b,role=role,city=city,scope=city+'｜'+street,amount=lo,rangeMax=hi,unit=unit,posted=str(posted),validThrough=str(expiry),title=title),'單一職缺結構化欄位核對通過'
def inspect_url(u,today):
 try:
  html=fetch(u);page=Page();page.feed(html)
  jobs=list(postings(page.items));links=list(dict.fromkeys(joblinks(u,page.links)))[:12]
  v,why=inspect_job(jobs[0],today) if len(jobs)==1 else (None,'非單一結構化職缺（清單／官網需人工）')
  return {'status':'ok','reason':why,'evidence':v,'links':links,'hash':hashlib.sha256(html.encode()).hexdigest()}
 except Exception as e:return {'status':'error','reason':str(e)[:180],'evidence':None,'links':[]}
def normalize_candidate(x,brands):
 if not isinstance(x,dict):return None
 u=clean_url(x.get('url'));b=x.get('brandId');role=x.get('role')
 if not u or type(b)!=int or b not in brands or b==12 or role not in ROLES:return None
 # Treat AI amounts as leads only; never publish without independent structured evidence.
 amount=x.get('amount');hi=x.get('rangeMax',amount);unit=x.get('unit')
 if type(amount) not in (float,int) or type(hi) not in (float,int) or not (0<amount<=hi<=1000000):amount=hi=None
 return dict(url=u,brandId=b,role=role,amount=amount,rangeMax=hi,unit=unit if unit in ('hourly','monthly') else '',city=str(x.get('city') or '')[:40],title=str(x.get('title') or '')[:160],notes=str(x.get('notes') or '')[:300],effective=str(x.get('effective') or '')[:10],source='ChatGPT 搜尋線索')
def stable_id(key):
 return 700000000000+int(hashlib.sha256(key.encode()).hexdigest()[:11],16)
def row_for(u,v,today):
 # ID identifies one source and one salary scope/amount, allowing changed salary to be appended.
 key='|'.join(map(str,[u,v['brandId'],v['role'],v['scope'],v['amount'],v['rangeMax'],v['unit'],today.year]))
 rId=stable_id(key)
 review={k:v[k] for k in ('role','scope','amount','rangeMax','unit','posted','validThrough')}
 review.update(year=str(today.year),basis='公開招募起薪',url=u,checked=str(today),effective='',state='現行有效',grade='B',notes='自動核對單一公開職缺結構化資料；非內部核定薪資。',method='v7_structured',marketV4=True,sourceType='結構化職缺原頁')
 return dict(id=rId,brandId=v['brandId'],roleName=v['role'],city=v['city'],storeName=v['scope'],salaryMin=v['amount'],salaryMax=v['rangeMax'],payType=v['unit'],sourceUrl=u,rawText=v['title'],verified=True,grade='B',marketV4=True,review=review)
def load_seed():
 return json.loads((ROOT/'data.js').read_text().removeprefix('window.SEED=').rstrip(';\n'))
def run(today=None, inspector=inspect_url, mode=None):
 now=dt.datetime.now(TZ);today=today or now.date();mode=mode or os.environ.get('RUN_MODE','manual')
 full=mode=='manual' or today.weekday()==0 or today.day==1
 seed=load_seed();brands={b['id'] for b in seed['brands']}
 path=ROOT/'auto-data.json';state=read_json(path,dict(rows=[],leads=[],checks={},runs=[],changes=[]))
 rows={r['id']:r for r in state.get('rows',[])};leads={x['url']:x for x in state.get('leads',[])};checks=state.get('checks',{});changes=state.get('changes',[])
 inbox_path=ROOT/'ai-inbox.json'
 inbox_error=''
 try:
  inbox=read_json(inbox_path,{'candidates':[]})
  if not isinstance(inbox,dict) or not isinstance(inbox.get('candidates'),list):
   raise ValueError('expected object with candidates list')
 except (ValueError,OSError) as exc:
  inbox_error=str(exc)[:180];inbox={'candidates':[]}
 incoming=inbox.get('candidates',[]) if isinstance(inbox,dict) else []
 if not isinstance(incoming,list):incoming=[]
 added_leads=0;rejected_inbox=0
 for x in incoming:
  c=normalize_candidate(x,brands)
  if not c:rejected_inbox+=1;continue
  u=c['url'];old=leads.get(u)
  # New amounts or source notes require another check; unchanged inbox is idempotent.
  if old is None:
   leads[u]={**c,'first_seen':str(today),'status':'pending','reason':'等待來源核對'};added_leads+=1
  elif any(c[k]!=old.get(k) for k in ('amount','rangeMax','role','brandId','effective','unit','city')):
   leads[u]={**old,**c,'status':'pending','reason':'搜尋線索內容不同，待複核','checked':''}
 # prioritize unverified leads and stale sources; daily includes a rotating non-core subset.
 known={}
 for r in seed['salaries']+list(rows.values()):
  v=r.get('review') or {};u=clean_url(v.get('url') or r.get('sourceUrl'))
  if u:known.setdefault(u,set()).add(r['brandId'])
 core_urls=[u for u,b in known.items() if b&CORE];other_urls=[u for u in known if u not in core_urls]
 rank=lambda u:(checks.get(u,{}).get('last_checked',''),u)
 queue=sorted((u for u,x in leads.items() if x.get('status')!='approved' and (not x.get('checked') or (today-(get_date(x['checked']) or today)).days>=2)),key=lambda u:(bool(leads[u].get('checked')),rank(u)))
 # total max 24 or 40, sized to bound runtime; retries rotate rather than starve rest.
 n=40 if full else 24; q=queue[:n//2]
 q+=sorted(core_urls,key=rank)[:(n-len(q))*3//4]
 q+=sorted(other_urls,key=rank)[:n-len(q)]
 q=list(dict.fromkeys(q));q+=sorted([u for u in known if u not in q],key=rank)[:n-len(q)]
 approved=0;changed=0;errors=0;newrows=0
 # Existing V6 source records retained. Changes only from exact same source/role/scope/unit.
 with ThreadPoolExecutor(max_workers=5) as pool:
  results=list(pool.map(lambda u:inspector(u,today),q))
 for u,res in zip(q,results):
  prev=checks.get(u,{})
  checks[u]={'last_checked':now.isoformat(),'status':res['status'],'reason':res['reason'],'hash':res.get('hash') or prev.get('hash'),'changed_since':prev.get('changed_since')}
  if res['status']=='error':errors+=1
  v=res.get('evidence')
  lead=leads.get(u)
  if lead and v and lead.get('brandId'):
   mismatch=lead['brandId']!=v['brandId'] or lead['role']!=v['role'] or (lead.get('amount') is not None and lead['amount']!=v['amount']) or (lead.get('rangeMax') is not None and lead['rangeMax']!=v['rangeMax']) or (lead.get('unit') and lead['unit']!=v['unit']) or (norm(lead.get('city')) in CITIES and norm(lead['city'])!=v['city']) or (get_date(lead.get('effective')) and get_date(lead['effective'])>today)
   if mismatch:v=None;res['candidate_mismatch']=True;res['reason']='搜尋線索與來源薪資／年度／職務／地區不吻合，需人工'
  if lead:
   lead.update(status='approved' if v else 'error' if res['status']=='error' else 'pending',grade='B' if v else 'D',reason=res['reason'],checked=str(today))
  checks[u]['reason']=res['reason']
  checks[u]['grade']='B' if v else 'D'
  for link in res.get('links',[]):
   link=clean_url(link)
   if link and link not in known and link not in leads and len(leads)<4000:
    leads[link]={'url':link,'status':'pending','first_seen':str(today),'reason':'雇主頁發現職缺連結','source':'來源連結'};added_leads+=1
  if not v:
   if res['status']=='ok' and not res.get('candidate_mismatch'):
    for old in rows.values():
     if old['review']['url']==u and old['review']['state']=='現行有效':old['review']['state']='待複核'
   continue
  nr=row_for(u,v,today)
  # Prior current rows from exact same job, same scope, same unit; no inference across stores.
  for old in rows.values():
   ov=old['review']
   if old['id']!=nr['id'] and old['brandId']==nr['brandId'] and ov['url']==u and ov['role']==v['role'] and ov['scope']==v['scope'] and ov['unit']==v['unit'] and ov['state'] in ('現行有效','待複核'):
    ov['state']='歷史';ov['supersededAt']=str(today)
    if ov['amount']!=v['amount'] or ov['rangeMax']!=v['rangeMax']:
     changes.append({'date':str(today),'brandId':v['brandId'],'role':v['role'],'scope':v['scope'],'old':ov['amount'],'new':v['amount'],'oldMax':ov['rangeMax'],'newMax':v['rangeMax'],'unit':v['unit'],'url':u});changed+=1
  if nr['id'] not in rows:newrows+=1
  rows[nr['id']]=nr;approved+=1
  checks[u]['changed_since']=None
 runlog=dict(at=now.isoformat(),mode='週／月深度' if full else '每日核心',source_count=len(q),known_sources=len(known),inbox_received=len(incoming),inbox_present=inbox_path.exists(),inbox_error=inbox_error,new_leads=added_leads,rejected_inbox=rejected_inbox,verified=approved,new_rows=newrows,changes=changed,errors=errors,status='partial' if errors or inbox_error or not inbox_path.exists() or rejected_inbox or len(q)<len(known) or any(x.get('status')!='approved' for x in leads.values()) else 'complete',inbox_generated=str(inbox.get('generated_at') or '')[:40] if isinstance(inbox,dict) else '')
 runlog['lead_grades']={g:sum(1 for x in leads.values() if x.get('grade','D')==g) for g in ('A','B','C','D')}
 state.update(version=7,updated_at=now.isoformat(),rows=list(rows.values()),leads=list(leads.values()),checks=checks,changes=changes,runs=([runlog]+state.get('runs',[]))[:100])
 write_json(path,state)
 print(json.dumps(runlog,ensure_ascii=False))
 summary=os.environ.get('GITHUB_STEP_SUMMARY')
 if summary:
  with open(summary,'a',encoding='utf-8') as f:f.write('## V7 薪資監測\n\n'+ '\n'.join('- '+str(k)+': '+str(v) for k,v in runlog.items())+'\n')
 return state
if __name__=='__main__':run()
