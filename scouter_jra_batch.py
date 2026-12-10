#!/usr/bin/env python3
"""Experimental converter for JRA two-column results PDFs. Reject unrecognized layouts. Requires PyMuPDF."""
import argparse,csv,collections,datetime,re,unicodedata
from pathlib import Path
import fitz
FIELDS='date venue race_number race_class course_type distance turn weather track_condition rank frame number horse_name sex_age weight jockey_name time horse_weight horse_weight_change odds popularity field_size'.split()
VENUES='札幌 函館 福島 新潟 東京 中山 中京 京都 阪神 小倉'.split()
def clean(t): return unicodedata.normalize('NFKC',t).replace('−','-').replace('－','-')
def compact(t): return re.sub(r'\s+','',clean(t))
def parse(path):
 out=[]
 with fitz.open(path) as doc:
  for p in doc:
   spans=[]
   for b in p.get_text('rawdict')['blocks']:
    for l in b.get('lines',[]):
     for s in l['spans']:
      cs=s['chars'];x,y=cs[0]['origin'];spans.append((x,y,''.join(c['c'] for c in cs)))
   for off in [0,411.03]:
    anchors=[(y,t) for x,y,t in spans if abs(x-off-21)<1.5 and re.fullmatch('[1-8]',t) and y>70]
    if not anchors:continue
    anchors.sort()
    header=clean(p.get_text('text',clip=fitz.Rect(off,0,off+410,anchors[0][0]-7)))
    m=re.search(r'\d{5}(\d{1,2})月\s*(\d{1,2})日\s*(晴|曇|雨|小雨|雪|小雪)(.*?)\((\d{4})年\s*\d+('+ '|'.join(VENUES)+r')\)\s*第\d+日\s*第(\d+)競走',header,re.S)
    if not m:raise ValueError(f'header: {header[:200]!r}')
    mo,day,weather,going,year,venue,rno=m.groups(); date=datetime.date(int(year),int(mo),int(day)).isoformat()
    cond=re.findall('稍重|不良|重|良',going); going='・'.join(cond)
    tail=header[m.end():];dist=re.search(r'(\d[,\d]{2,4})',tail);course=re.search(r'\((ダート|芝)([^)]*)\)',tail)
    if not dist or not course or not going:raise ValueError('course or going')
    surface=course[1];turn=course[2].strip('・');surface,turn=('障害','') if 'ダート' in turn or '障害' in tail.split('発走')[0] else (surface,turn)
    race_class=re.search(r'(?:障害)?[234]歳(?:以上)?(?:未勝利|新馬|[123]勝クラス)|[123]勝クラス',compact(tail))
    if race_class:rc=race_class[0]
    elif '(L)' in tail:rc='リステッド'
    elif re.search(r'G[ⅠⅡⅢI]+',tail):rc=re.search(r'G[ⅠⅡⅢI]+',tail)[0]
    else:rc='オープン' if 'オープン' in tail else ''
    if not rc:raise ValueError('race class')
    rows=[];prev=''
    for i,(y,fr) in enumerate(anchors,1):
     a=sorted([(x-off,yy,t) for x,yy,t in spans if abs(yy-y)<3.9 and off+20<=x<off+410])
     def get(lo,hi): return ''.join(t for x,yy,t in a if lo<=x<hi)
     name=compact(get(44,110));sa=get(110,122);sa=sa.strip(' ')
     if re.fullmatch(r'[\x00-\x1f]\d+',sa):sa='セ'+sa[1:]
     num=compact(get(26,35.8));weight=compact(get(132,138.5));jockey=compact(get(155,190.7));bw=compact(get(306,321.7));ch=compact(get(320,334));clock=compact(get(333,354.5));odds=compact(get(380,401.7))
     # body-weight and change may be emitted in one span
     bc=compact(get(306,333));bm=re.fullmatch(r'(\d{3})([+\-]\d+|±0|―|—|-)?',bc)
     if not bm:raise ValueError(f'{rno} {name}: body {bc!r}')
     bw,chg=bm.groups();chg={'±0':'0','―':'','—':'','-':''}.get(chg,chg or '').lstrip('+')
     if clock=='〃':clock=prev
     if '中止' in clock:rank='中止';clock=''
     elif '取消' in clock:rank='取消';clock=''
     elif '除外' in clock:rank='除外';clock=''
     elif '失格' in clock:rank='失格';clock=''
     else:rank=str(i);prev=clock
     if not re.fullmatch(r'[1-8]',fr) or not re.fullmatch(r'\d{1,2}',num) or not name or not re.fullmatch(r'[牡牝セ]\d+',sa) or not re.fullmatch(r'\d{2}(?:\.\d)?',weight) or not jockey or not re.fullmatch(r'\d+(?:\.\d+)',odds) or (rank.isdigit() and not re.fullmatch(r'\d+:\d{2}\.\d',clock)):raise ValueError(f'{rno} {i} {name!r} {sa!r} {num!r} {weight!r} {jockey!r} {clock!r} {odds!r}')
     rows.append(dict(zip(FIELDS,[date,venue,rno,rc,surface,dist[0].replace(',',''),turn,weather,going,rank,fr,num,name,sa,weight,jockey,clock,bw,chg,odds,'',str(len(anchors))])))
    # Official popularity is a special PDF glyph. Infer only where odds order is unambiguous.
    odds_counts=collections.Counter(float(r['odds']) for r in rows)
    for r in rows:
     o=float(r['odds']);r['popularity']=str(1+sum(v for k,v in odds_counts.items() if k<o)) if odds_counts[o]==1 else ''
    if len({r['number'] for r in rows})!=len(rows):raise ValueError('duplicate horse number')
    # Check the printed field size against the number of rows.
    footer=clean(p.get_text('text',clip=fitz.Rect(off,anchors[-1][0]+2,off+410,min(p.rect.height,anchors[-1][0]+60))))
    sizes=re.findall(r'\((\d+)頭\)',footer)
    if not sizes or int(sizes[0])!=len(rows):raise ValueError(f'{rno} field size {sizes} != {len(rows)}')
    out+=rows
 if sorted(set(int(r['race_number']) for r in out))!=list(range(1,13)):raise ValueError('not 12 complete races')
 return out

# Download only links published in the official annual index. Serial, small trial by default.
import json, time, urllib.request, urllib.parse, html.parser, hashlib
BASE='https://www.jra.go.jp/datafile/seiseki/report/2026.html'
class Links(html.parser.HTMLParser):
 def __init__(self): super().__init__(); self.urls=set()
 def handle_starttag(self,tag,attrs):
  if tag!='a': return
  u=urllib.parse.urljoin(BASE,dict(attrs).get('href','')); q=urllib.parse.urlsplit(u)
  if q.scheme=='https' and q.netloc=='www.jra.go.jp' and re.fullmatch(r'/datafile/seiseki/report/2026/2026-\d+(?:sapporo|hakodate|fukushima|niigata|tokyo|nakayama|chukyo|kyoto|hanshin|kokura)\d+\.pdf',q.path):
   self.urls.add(urllib.parse.urlunsplit((q.scheme,q.netloc,q.path,'','')))
def fetch(u,cap):
 req=urllib.request.Request(u,headers={'User-Agent':'SCOUTER personal research batch trial/0.7'})
 with urllib.request.urlopen(req,timeout=30) as r:
  if urllib.parse.urlsplit(r.geturl()).netloc!='www.jra.go.jp': raise ValueError('unexpected redirect')
  b=r.read(cap+1)
 if len(b)>cap: raise ValueError('file too large')
 return b
def discover(data):
 parser=Links(); parser.feed(data.decode('utf-8',errors='replace')); return sorted(parser.urls)
def batch(args):
 out=Path(args.out); out.mkdir(parents=True,exist_ok=True); report=[]; rows=[]; keys=set()
 if args.#!/usr/bin/env python3
"""Experimental converter for JRA two-column results PDFs. Reject unrecognized layouts. Requires PyMuPDF."""
import argparse,csv,collections,datetime,re,unicodedata
from pathlib import Path
import fitz
FIELDS='date venue race_number race_class course_type distance turn weather track_condition rank frame number horse_name sex_age weight jockey_name time horse_weight horse_weight_change odds popularity field_size'.split()
VENUES='札幌 函館 福島 新潟 東京 中山 中京 京都 阪神 小倉'.split()
def clean(t): return unicodedata.normalize('NFKC',t).replace('−','-').replace('－','-')
def compact(t): return re.sub(r'\s+','',clean(t))
def parse(path):
 out=[]
 with fitz.open(path) as doc:
  for p in doc:
   spans=[]
   for b in p.get_text('rawdict')['blocks']:
    for l in b.get('lines',[]):
     for s in l['spans']:
      cs=s['chars'];x,y=cs[0]['origin'];spans.append((x,y,''.join(c['c'] for c in cs)))
   for off in [0,411.03]:
    anchors=[(y,t) for x,y,t in spans if abs(x-off-21)<1.5 and re.fullmatch('[1-8]',t) and y>70]
    if not anchors:continue
    anchors.sort()
    # JRA PDF text can insert a space between the race ID and date.
    header=compact(p.get_text('text',clip=fitz.Rect(off,0,off+410,anchors[0][0]-7)))
    m=re.search(r'\d{5}(\d{1,2})月\s*(\d{1,2})日\s*(小雨|小雪|晴|曇|雨|雪)(.*?)\((\d{4})年\s*\d+('+ '|'.join(VENUES)+r')\)\s*第\d+日\s*第(\d+)競走',header,re.S)
    if not m:raise ValueError(f'header: {header[:200]!r}')
    mo,day,weather,going,year,venue,rno=m.groups(); date=datetime.date(int(year),int(mo),int(day)).isoformat()
    cond=re.findall('稍重|不良|重|良',going); going='・'.join(cond)
    tail=header[m.end():];dist=re.search(r'(?<!\d)(\d{1,2},\d{3}|\d{3,4})(?!\d)',tail.split('発走',1)[0]);course=re.search(r'\((ダート|芝)([^)]*)\)',tail)
    if not dist or not course or not going:raise ValueError('course or going')
    surface=course[1];turn=course[2].strip('・');surface,turn=('障害','') if 'ダート' in turn or '障害' in tail.split('発走')[0] else (surface,turn)
    race_class=re.search(r'(?:障害)?[234]歳(?:以上)?(?:未勝利|新馬|[123]勝クラス)|[123]勝クラス',compact(tail))
    if race_class:rc=race_class[0]
    elif '(L)' in tail:rc='リステッド'
    elif re.search(r'G[ⅠⅡⅢI]+',tail):rc=re.search(r'G[ⅠⅡⅢI]+',tail)[0]
    else:rc='オープン' if 'オープン' in tail else ''
    if not rc:raise ValueError('race class')
    rows=[];prev=''
    for i,(y,fr) in enumerate(anchors,1):
     a=sorted([(x-off,yy,t) for x,yy,t in spans if abs(yy-y)<3.9 and off+20<=x<off+410])
     def get(lo,hi): return ''.join(t for x,yy,t in a if lo<=x<hi)
     name=compact(get(44,110));sa=get(110,122);sa=sa.strip(' ')
     if re.fullmatch(r'[\x00-\x1f]\d+',sa):sa='セ'+sa[1:]
     num=compact(get(26,35.8));weight=compact(get(132,138.5));jockey=compact(get(155,190.7));bw=compact(get(306,321.7));ch=compact(get(320,334));clock=compact(get(333,354.5));odds=compact(get(380,401.7))
     # The PDF sometimes substitutes a control glyph or omits 鮫.
     if re.fullmatch(r'[\x00-\x1f]?島克駿',jockey): jockey='鮫島克駿'
     if re.search(r'[\x00-\x1f\ufffd]',name+jockey):
      raise ValueError(f'{rno} {i}: unrecognized name glyph')
     # body-weight and change may be emitted in one span
     bc=compact(get(306,333));bm=re.fullmatch(r'(\d{3})([+\-]\d+|±0|―|—|-)?',bc)
     if not bm:raise ValueError(f'{rno} {name}: body {bc!r}')
     bw,chg=bm.groups();chg={'±0':'0','―':'','—':'','-':''}.get(chg,chg or '').lstrip('+')
     if clock=='〃':clock=prev
     if '中止' in clock:rank='中止';clock=''
     elif '取消' in clock:rank='取消';clock=''
     elif '除外' in clock:rank='除外';clock=''
     elif '失格' in clock:rank='失格';clock=''
     else:rank=str(i);prev=clock
     if not re.fullmatch(r'[1-8]',fr) or not re.fullmatch(r'\d{1,2}',num) or not name or not re.fullmatch(r'[牡牝セ]\d+',sa) or not re.fullmatch(r'\d{2}(?:\.\d)?',weight) or not jockey or not re.fullmatch(r'\d+(?:\.\d+)',odds) or (rank.isdigit() and not re.fullmatch(r'\d+:\d{2}\.\d',clock)):raise ValueError(f'{rno} {i} {name!r} {sa!r} {num!r} {weight!r} {jockey!r} {clock!r} {odds!r}')
     rows.append(dict(zip(FIELDS,[date,venue,rno,rc,surface,dist[0].replace(',',''),turn,weather,going,rank,fr,num,name,sa,weight,jockey,clock,bw,chg,odds,'',str(len(anchors))])))
    # Official popularity is a special PDF glyph. Infer only where odds order is unambiguous.
    odds_counts=collections.Counter(float(r['odds']) for r in rows)
    for r in rows:
     o=float(r['odds']);r['popularity']=str(1+sum(v for k,v in odds_counts.items() if k<o)) if odds_counts[o]==1 else ''
    if len({r['number'] for r in rows})!=len(rows):raise ValueError('duplicate horse number')
    # Check the printed field size against the number of rows.
    footer=clean(p.get_text('text',clip=fitz.Rect(off,anchors[-1][0]+2,off+410,min(p.rect.height,anchors[-1][0]+60))))
    sizes=re.findall(r'\((\d+)頭\)',footer)
    if not sizes or int(sizes[0])!=len(rows):raise ValueError(f'{rno} field size {sizes} != {len(rows)}')
    out+=rows
 if sorted(set(int(r['race_number']) for r in out))!=list(range(1,13)):raise ValueError('not 12 complete races')
 return out

# Download only links published in the official annual index. Serial, small trial by default.
import json, time, urllib.request, urllib.parse, html.parser, hashlib
BASE='https://www.jra.go.jp/datafile/seiseki/report/2026.html'
class Links(html.parser.HTMLParser):
 def __init__(self): super().__init__(); self.urls=set()
 def handle_starttag(self,tag,attrs):
  if tag!='a': return
  u=urllib.parse.urljoin(BASE,dict(attrs).get('href','')); q=urllib.parse.urlsplit(u)
  if q.scheme=='https' and q.netloc=='www.jra.go.jp' and re.fullmatch(r'/datafile/seiseki/report/2026/2026-\d+(?:sapporo|hakodate|fukushima|niigata|tokyo|nakayama|chukyo|kyoto|hanshin|kokura)\d+\.pdf',q.path):
   self.urls.add(urllib.parse.urlunsplit((q.scheme,q.netloc,q.path,'','')))
def fetch(u,cap):
 req=urllib.request.Request(u,headers={'User-Agent':'SCOUTER personal research batch trial/0.7'})
 with urllib.request.urlopen(req,timeout=30) as r:
  if urllib.parse.urlsplit(r.geturl()).netloc!='www.jra.go.jp': raise ValueError('unexpected redirect')
  b=r.read(cap+1)
 if len(b)>cap: raise ValueError('file too large')
 return b
def discover(data):
 parser=Links(); parser.feed(data.decode('utf-8',errors='replace')); return sorted(parser.urls)
def batch(args):
 out=Path(args.out); out.mkdir(parents=True,exist_ok=True); report=[]; rows=[]; keys=set()
 if args.local:
  sources=[(None,Path(f)) for f in args.local]
 else:
  index=fetch(BASE,8*1024*1024); urls=discover(index)
  if not urls: raise ValueError('No official result PDF links found')
  (out/'official_links.txt').write_text('\n'.join(urls)+'\n')
  print('Discovered',len(urls),'official URLs')
  sources=[(u,out/Path(urllib.parse.urlsplit(u).path).name) for u in urls[args.offset:args.offset+args.limit]]
 for url,path in sources:
  entry={'source':url or str(path),'file':path.name}
  try:
   if url:
    time.sleep(2); data=fetch(url,12*1024*1024)
    if not data.startswith(b'%PDF-'): raise ValueError('not PDF')
    path.write_bytes(data)
   entry['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
   rr=parse(path)
   dates={(r['date'],r['venue']) for r in rr}; kk={(r['date'],r['venue'],r['race_number'],r['number']) for r in rr}
   if len(dates)!=1 or len(kk)!=len(rr) or kk&keys: raise ValueError('duplicate or inconsistent source')
   keys.update(kk); rows.extend(rr); entry.update(status='candidate_review_required',rows=len(rr),races=len({r['race_number'] for r in rr}),date=rr[0]['date'],venue=rr[0]['venue'])
  except Exception as e: entry.update(status='failed',reason=str(e))
  report.append(entry); print(entry)
 with (out/'candidate_REVIEW_REQUIRED.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
 (out/'report.json').write_text(json.dumps({'review_required':True,'notes':'Layout checks only. Official popularity, dead heats, scratched runners and other special cases require manual verification before import. Not a complete annual dataset.','files':report},ensure_ascii=False,indent=2),encoding='utf-8')
 print('Candidate rows',len(rows),'failed files',sum(x['status']=='failed' for x in report))
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--limit',type=int,default=3);ap.add_argument('--offset',type=int,default=0);ap.add_argument('--out',default='batch_output');ap.add_argument('--local',nargs='*');args=ap.parse_args()
 if not 1<=args.limit<=20 or args.offset<0:ap.error('limit 1–20, nonnegative offset')
 batch(args)
  sources=[(None,Path(f)) for f in args.local]
 else:
  index=fetch(BASE,8*1024*1024); urls=discover(index)
  if not urls: raise ValueError('No official result PDF links found')
  (out/'official_links.txt').write_text('\n'.join(urls)+'\n')
  print('Discovered',len(urls),'official URLs')
  sources=[(u,out/Path(urllib.parse.urlsplit(u).path).name) for u in urls[args.offset:args.offset+args.limit]]
 for url,path in sources:
  entry={'source':url or str(path),'file':path.name}
  try:
   if url:
    time.sleep(2); data=fetch(url,12*1024*1024)
    if not data.startswith(b'%PDF-'): raise ValueError('not PDF')
    path.write_bytes(data)
   entry['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
   rr=parse(path)
   dates={(r['date'],r['venue']) for r in rr}; kk={(r['date'],r['venue'],r['race_number'],r['number']) for r in rr}
   if len(dates)!=1 or len(kk)!=len(rr) or kk&keys: raise ValueError('duplicate or inconsistent source')
   keys.update(kk); rows.extend(rr); entry.update(status='candidate_review_required',rows=len(rr),races=len({r['race_number'] for r in rr}),date=rr[0]['date'],venue=rr[0]['venue'])
  except Exception as e: entry.update(status='failed',reason=str(e))
  report.append(entry); print(entry)
 with (out/'candidate_REVIEW_REQUIRED.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
 (out/'report.json').write_text(json.dumps({'review_required':True,'notes':'Layout checks only. Official popularity, dead heats, scratched runners and other special cases require manual verification before import. Not a complete annual dataset.','files':report},ensure_ascii=False,indent=2),encoding='utf-8')
 print('Candidate rows',len(rows),'failed files',sum(x['status']=='failed' for x in report))
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--limit',type=int,default=3);ap.add_argument('--offset',type=int,default=0);ap.add_argument('--out',default='batch_output');ap.add_argument('--local',nargs='*');args=ap.parse_args()
 if not 1<=args.limit<=20 or args.offset<0:ap.error('limit 1–20, nonnegative offset')
 batch(args)
