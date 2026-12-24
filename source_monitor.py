"""Bounded public fetch, no login, no robots or redirect bypass."""
import urllib.parse as p, urllib.request as u, urllib.robotparser as robots
from urllib.error import HTTPError
from html.parser import HTMLParser
import json, re
DOMAINS=('104.com.tw','1111.com.tw','yes123.com.tw','taiwanjobs.gov.tw','sukiya-jp.com.tw','matsuyafoods.com.tw','518.com.tw','gov.taipei','mcdonalds.com.tw')
AGENT='SalarySourceMonitor'
def allowed(url):
 try:
  x=p.urlsplit(url); h=x.hostname or ''
  return x.scheme=='https' and not x.username and not x.password and x.port in (None,443) and any(h==d or h.endswith('.'+d) for d in DOMAINS)
 except (ValueError,TypeError):return False
class NoRedirect(u.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=u.build_opener(NoRedirect)
def read(url,limit):
 with opener.open(u.Request(url,headers={'User-Agent':AGENT+'/7.0','Accept':'text/html,text/plain,application/xhtml+xml'}),timeout=10) as f:
  data=f.read(limit+1)
  if len(data)>limit:raise ValueError('內容超過大小限制')
  return data.decode(f.headers.get_content_charset() or 'utf-8',errors='replace'), f.headers.get_content_type()
def fetch(url):
 if not allowed(url):raise ValueError('來源不在允許清單')
 purl=p.urlsplit(url); robot_url=p.urlunsplit((purl.scheme,purl.netloc,'/robots.txt','',''))
 try:
  rules,_=read(robot_url,256000)
 except HTTPError as e:
  if e.code==404:rules=''
  else:raise ValueError('robots 無法確認 (HTTP %s)'%e.code)
 except Exception as e:raise ValueError('robots 無法確認：'+str(e))
 rp=robots.RobotFileParser();rp.parse(rules.splitlines())
 if not rp.can_fetch(AGENT,url):raise ValueError('robots 不允許')
 raw,typ=read(url,2000000)
 if typ not in ('text/html','application/xhtml+xml'):raise ValueError('非 HTML 來源，人工核對')
 return raw
class Page(HTMLParser):
 def __init__(self):
  super().__init__(); self.active=False; self.buf=[]; self.items=[]; self.links=[]
 def handle_starttag(self,t,a):
  a=dict(a)
  if t=='script' and a.get('type','').lower()=='application/ld+json':self.active=True;self.buf=[]
  if t=='a' and a.get('href'):self.links.append(a['href'])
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
  t=x.get('@type',[]);t=[t] if isinstance(t,str) else t
  if isinstance(t,list) and 'JobPosting' in t:yield x
  yield from postings(x.get('@graph',[]))
def joblinks(url,links):
 host=p.urlsplit(url).hostname
 for link in links:
  u1=p.urlsplit(p.urljoin(url,link))
  if u1.hostname!=host:continue
  path=u1.path
  if not re.search(r'^/job/[A-Za-z0-9]+/?$|^/job-[A-Za-z0-9]+\.html$',path,re.I):continue
  dest=p.urlunsplit((u1.scheme,u1.netloc,path,'',''))
  if allowed(dest):yield dest
