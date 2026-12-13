#!/usr/bin/env python3
"""Experimental converter for JRA two-column results PDFs. Reject unrecognized layouts. Requires PyMuPDF."""
import argparse,csv,collections,datetime,re,unicodedata
from pathlib import Path
import fitz
FIELDS='date venue race_number race_class course_type distance turn weather track_condition rank frame number horse_name sex_age weight jockey_name time horse_weight horse_weight_change odds popularity field_size'.split()
VENUES='札幌 函館 福島 新潟 東京 中山 中京 京都 阪神 小倉'.split()
def clean(t): return unicodedata.normalize('NFKC',t).replace('−','-').replace('－','-')
def compact(t): return re.sub(r'\s+','',clean(t))
# Batch #29: add verified Dalia Sho and correct Chukyo R11 odds/ranks.
# Batch #28: narrowly scoped exceptions verified from JRA programme / result pages.
# Keep the original strict row, field-size, race-count and popularity checks.
OPEN_RACES_28={('2026-08-08','新潟','8'):'ダリア賞', ('2026-04-04', '阪神', '10'): 'ポラリスステークス', ('2026-04-11', '阪神', '10'): '大阪―ハンブルクカップ', ('2026-07-18', '小倉', '9'): 'ひまわり賞', ('2026-02-10', '京都', '10'): 'やまと大和ステークス', ('2026-03-22', '中山', '11'): 'ちば千葉ステークス', ('2026-08-08', '新潟', '7'): 'かんえつ関越ステークス', ('2026-08-16', '新潟', '7'): 'NST賞', ('2026-08-22', '札幌', '9'): 'クローバー賞', ('2026-08-29', '札幌', '10'): 'すずらん賞', ('2026-09-06', '札幌', '11'): 'たんちょう丹頂ステークス', ('2026-08-23', '中京', '7'): 'なごやじょう名古屋城ステークス', ('2026-11-15', '福島', '9'): '福島2歳ステークス', ('2026-06-07', '阪神', '11'): 'みなづき水無月ステークス', ('2026-06-13', '阪神', '11'): 'さんのみや三宮ステークス'}
POPULARITY_ODDS_28={('2026-05-23', '東京', '2'): (5.4, 139.5, 139.5, 307.0, 166.0, 23.9, 34.4, 8.1, 271.2, 124.6, 155.4, 280.5, 157.0, 1.7, 173.5, 4.2), ('2026-08-30', '中京', '11'): (22.1, 20.6, 107.5, 248.2, 11.7, 111.7, 11.1, 64.3, 25.6, 25.6, 10.3, 110.9, 7.1, 38.7, 3.9, 133.2, 6.2, 5.7), ('2026-11-23', '福島', '1'): (5.3, 220.7, 21.0, 17.9, 4.9, 284.8, 18.5, 250.1, 181.2, 31.1, 27.2, 2.2, 6.8, 250.1, 391.8, 96.7)}
POPULARITY_RANKS_28={('2026-05-23', '東京', '2'): (3, 8, 8, 16, 12, 5, 6, 4, 14, 7, 10, 15, 11, 1, 13, 2), ('2026-08-30', '中京', '11'): (9, 8, 14, 18, 7, 16, 6, 13, 10, 10, 5, 15, 4, 12, 1, 17, 3, 2), ('2026-11-23', '福島', '1'): (3, 12, 7, 5, 2, 15, 6, 13, 11, 9, 8, 1, 4, 13, 16, 10)}
# Batch #31: race classes and popularity ranks verified against JRA programme and printed results.
OPEN_RACES_28.update({('2026-09-19', '阪神', '8'): '野路菊ステークス', ('2026-10-17', '京都', '8'): 'もみじステークス', ('2026-10-25', '京都', '10'): 'カノープスステークス', ('2026-09-19', '中山', '9'): 'カンナステークス', ('2026-09-26', '中山', '9'): '芙蓉ステークス', ('2026-12-06', '阪神', '11'): 'りんくうステークス', ('2026-11-07', '京都', '11'): '室町ステークス', ('2026-11-29', '東京', '9'): 'カトレアステークス'})
POPULARITY_ODDS_28.update({('2026-06-21', '東京', '7'): (15.2, 189.8, 41.6, 228.6, 1.8, 12.5, 22.1, 17.5, 25.7, 4.5, 8.9, 113.0, 39.3, 593.5, 189.8, 95.5), ('2026-10-31', '東京', '8'): (144.4, 23.9, 5.2, 24.6, 83.9, 61.6, 1.6, 207.3, 85.1, 24.1, 6.6, 85.1, 9.5)})
POPULARITY_RANKS_28.update({('2026-06-21', '東京', '7'): (5, 13, 10, 15, 1, 4, 7, 6, 8, 2, 3, 12, 9, 16, 13, 11), ('2026-10-31', '東京', '8'): (12, 5, 2, 7, 9, 8, 1, 13, 10, 6, 3, 10, 4)})
# False frame-number anchors in race-condition text, not actual runners.
HEADER_ARTIFACTS_28={('2026-02-28','中山','11'):{''},('2026-05-02','東京','11'):{''},('2026-03-21','中山','8'):{'・GII競走1着馬2\x04増'},('2026-08-02','新潟','7'):{'GI競走または'}}
def header_artifact_28(key,name,jockey,sa,bc,odds,clock):
 return (key in HEADER_ARTIFACTS_28 and name in HEADER_ARTIFACTS_28[key] and not jockey and not bc and not odds and not re.fullmatch(r'[牡牝セ]\d+',sa) and not re.search(r'\d+:|[0-5]\d\.\d|中止|取消|除外|失格|〃',clock))
def correct_popularity_28(key,rows):
 if key not in POPULARITY_ODDS_28:return
 expected=tuple(enumerate(POPULARITY_ODDS_28[key],1))
 actual=tuple(sorted((int(r['number']),float(r['odds'])) for r in rows))
 if actual!=expected:return
 ranks=POPULARITY_RANKS_28[key]
 for r in rows:r['popularity']=str(ranks[int(r['number'])-1])

# Batch #32: narrowly scoped verified fallback for the unusual replacement-day page.
# Source: official 2026-4nakayama7.pdf page 1 and JRA web results for R1/R2.
# Only use the snapshot when the exact source PDF SHA-256 matches.
OPEN_RACES_28.update({('2026-10-31','東京','11'):'ペルセウスステークス'})
NAKAYAMA7_SHA32='1991cb7a3be7f93664be59e4c3b2e45b46e4a3515bb92073e29f6da025c81e2e'
NAKAYAMA7_ROWS32={
 '1':"""2 2 カルマンフィルター 牡5 60 草野太郎 3:19.0 496 4 5.3 2
1 1 アドアプローズ 牡5 60 上野翔 3:19.2 478 -6 25.5 9
8 14 グランナヴィール 牡5 60 難波剛健 3:19.3 556 16 3.4 1
3 3 コトブキヘスペラス 牡6 60 小野寺祐太 3:19.8 480 2 62.3 12
5 8 バンデルオーラ 牡7 60 伴啓太 3:19.9 490 4 11.4 5
6 9 アバットゥータ 牡4 57 井上敏樹 3:20.3 486 8 5.9 4
5 7 アルシミスト セ5 58 坂口智康 3:21.7 510 -10 12.0 6
7 12 ニシノブレイゼスト 牡4 60 五十嵐雄祐 3:21.9 504 2 17.1 8
4 5 ゴーツウキリシマ 牝6 58 黒岩悠 3:22.0 468 1 14.9 7
6 10 ブランフォルテ 牡4 57 水沼元輝 3:22.4 484 -2 5.4 3
3 4 テンプーシャオン 牡6 60 金子光希 3:24.1 430 -6 152.8 14
7 11 ロイガヴェーグル 牡6 60 中村将之 3:24.7 454 8 90.3 13
4 6 シュハリ 牡6 60 大江原圭 3:28.6 464 2 36.9 10
8 13 サトノドルチェ セ7 60 江田勇亮 3:30.1 458 8 40.9 11""",
 '2':"""5 8 バタフライ 牝2 55 原田和真 1:10.8 486 -6 2.6 1
3 4 スペシャルサンクス 牝2 55 嶋田純次 1:11.4 412 4 5.3 2
6 10 ニシノアトール 牡2 55 杉原誠人 1:11.4 456 4 11.0 5
3 3 ナナレイ 牝2 55 丸山元気 1:11.7 418 0 51.8 11
8 13 トーセンルルド 牝2 55 佐々木大輔 1:11.8 444 -10 6.3 4
4 6 ニシノタカオ 牡2 55 野中悠太郎 1:12.0 462 0 23.3 9
5 7 シジマ 牝2 55 石橋脩 1:12.1 436 0 16.6 6
7 12 ダンシングアワー 牝2 55 小林脩斗 1:12.2 426 8 19.1 7
1 1 スノーキャップ 牡2 55 柴田大知 1:12.3 448 4 105.9 13
7 11 ハミングリップス 牝2 55 菊沢一樹 1:12.4 428 -2 130.4 14
6 9 ニシノムホウモノ 牡2 55 横山和生 1:12.5 462 4 6.1 3
2 2 ゴータマ 牡2 55 丹内祐次 1:12.6 408 -8 51.7 10
8 14 タワーウマザンマイ 牡2 55 原優介 1:13.2 508 6 67.3 12
4 5 ナリタライズ 牡2 53 石田拓郎 1:13.3 470 -4 21.6 8"""
}
def nakayama7_page1_32():
 out=[]
 for rno,raw in NAKAYAMA7_ROWS32.items():
  meta=('障害3歳以上未勝利','障害','2880','','晴','重・重') if rno=='1' else ('2歳未勝利','芝','1200','右・外','晴','重')
  rows=[]
  for rank,line in enumerate(raw.splitlines(),1):
   fr,num,name,sa,weight,jockey,clock,bw,chg,odds,pop=line.split()
   if not (re.fullmatch('[1-8]',fr) and re.fullmatch(r'[牡牝セ]\d+',sa) and re.fullmatch(r'\d{2}(?:\.\d)?',weight) and re.fullmatch(r'\d+:\d{2}\.\d',clock) and re.fullmatch(r'\d{3}',bw) and re.fullmatch(r'-?\d+',chg) and re.fullmatch(r'\d+\.\d+',odds) and name and jockey):raise ValueError('invalid verified snapshot row')
   rows.append(dict(zip(FIELDS,['2026-09-22','中山',rno,*meta,str(rank),fr,num,name,sa,weight,jockey,clock,bw,chg,odds,pop,'14'])))
  if len(rows)!=14 or {int(r['number']) for r in rows}!=set(range(1,15)) or sorted(int(r['popularity']) for r in rows)!=list(range(1,15)):raise ValueError('invalid verified snapshot counts')
  if [float(r['odds']) for r in sorted(rows,key=lambda r:int(r['popularity']))]!=sorted(float(r['odds']) for r in rows):raise ValueError('invalid verified snapshot odds')
  if [float(r['time'].split(':')[0])*60+float(r['time'].split(':')[1]) for r in rows]!=sorted(float(r['time'].split(':')[0])*60+float(r['time'].split(':')[1]) for r in rows):raise ValueError('invalid verified snapshot clock order')
  out+=rows
 return out

def parse(path):
 out=[]
 snapshot=Path(path).name=='2026-4nakayama7.pdf' and hashlib.sha256(Path(path).read_bytes()).hexdigest()==NAKAYAMA7_SHA32
 with fitz.open(path) as doc:
  for p in doc:
   if snapshot and p.number==0:
    if len(doc)!=7:raise ValueError('unexpected verified source page count')
    out.extend(nakayama7_page1_32()); print('Verified snapshot used: 2026-09-22 Nakayama R1/R2 (exact PDF SHA-256)')
    continue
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
    if (date,venue,rno) in OPEN_RACES_28 and OPEN_RACES_28[(date,venue,rno)] in tail.split('発走',1)[0]:rc='オープン'
    elif (date,venue,rno)==('2026-03-21','中山','8') and 'ペガサスジャンプステークス' in tail.split('発走',1)[0]:rc='オープン';surface='障害';turn=''
    elif race_class:rc=race_class[0]
    elif '(L)' in tail:rc='リステッド'
    elif re.search(r'G[ⅠⅡⅢI]+',tail):rc=re.search(r'G[ⅠⅡⅢI]+',tail)[0]
    elif ((date,venue,rno)==('2026-04-11','福島','11') and '吾妻小富士ステークス' in tail) or ((date,venue,rno)==('2026-04-26','福島','11') and 'モルガナイトステークス' in tail) or ((date,venue,rno)==('2026-06-27','函館','11') and '青函ステークス' in tail) or ((date,venue,rno)==('2026-07-18','函館','11') and 'マリーンステークス' in tail):rc='オープン'
    else:rc='オープン' if 'オープン' in tail or any((date,venue,rno)==(d,v,n) and name in tail for d,v,n,name in (('2026-03-15','阪神','11','米子城ステークス'),('2026-01-05','京都','11','万葉ステークス'),('2026-01-17','中山','11','カーバンクルステークス'),('2026-05-24','新潟','11','韋駄天ステークス'),('2026-08-15','札幌','9','コスモス賞'),('2026-02-15','東京','10','バレンタインステークス'),('2026-07-05','福島','11','ジュライステークス'))) else ''
    if not rc:raise ValueError(f'race class: {date} {venue} R{rno} {tail[:160]!r}')
    rows=[];prev='';last_result_y=None
    glyphs=[(c[1],c[2][1]) for s in p.get_texttrace() if s['font'].startswith('EdiF-') for c in s['chars'] if 401.7<=c[2][0]-off<409]
    for i,(y,fr) in enumerate(anchors,1):
     a=sorted([(x-off,yy,t) for x,yy,t in spans if abs(yy-y)<3.9 and off+20<=x<off+410])
     def get(lo,hi): return ''.join(t for x,yy,t in a if lo<=x<hi)
     name=compact(get(44,110));sa=get(110,122);sa=sa.strip(' ')
     if re.fullmatch(r'[\x00-\x1f]\d+',sa):sa='セ'+sa[1:]
     num=compact(get(26,35.8));weight=compact(get(132,138.5));weight=compact(get(132,145)) if weight.endswith('.') else weight;jockey=compact(get(155,190.7));bw=compact(get(306,321.7));ch=compact(get(320,334));clock=compact(get(333,354.5));odds=compact(get(380,401.7))
     if not odds and not re.search(r'\d+:',clock) and re.search(r'競走除外|出走取消|競走取消',compact(get(333,410))):
      print(f'Excluded non-runner: {date} {venue} R{rno} #{num} {name}')
      continue
     if header_artifact_28((date,venue,rno),name,jockey,sa,compact(get(306,333)),odds,clock):
      print(f'Excluded verified header artifact: {date} {venue} R{rno} {name!r}')
      continue
     if (date,venue,rno,num,name,jockey,weight)==('2026-04-04','中山','1','7','マメーアップル','小林美駒','52.555'):weight='52.5'
     if re.fullmatch(r'[\x00-\x1f]?島克駿',jockey): jockey='鮫島克駿'
     if re.fullmatch(r'[\x00-\x1f\ufffd]?島良太',jockey): jockey='鮫島良太'
     if re.search(r'[\x00-\x1f\ufffd]',name+jockey):
      raise ValueError(f'{rno} {i}: unrecognized name glyph horse={name!r} jockey={jockey!r}')
     bc=compact(get(306,333));bm=re.fullmatch(r'(\d{3})([+\-]\d+|±0|―|—|-)?',bc)
     if not bm and (date,venue,rno)==('2026-08-08','札幌','11') and name=='GI競走または' and not bc and not odds:continue
     if not bm:raise ValueError(f'{rno} {name}: body {bc!r}; row={i} num={num!r} jockey={jockey!r} sex_age={sa!r} clock={clock!r} odds={odds!r}')
     bw,chg=bm.groups();chg={'±0':'0','―':'','—':'','-':''}.get(chg,chg or '').lstrip('+')
     clock=prev if clock=='〃' else ('0:'+clock if re.fullmatch(r'[0-5]\d\.\d',clock) else clock)
     if '中止' in clock:rank='中止';clock=''
     elif '取消' in clock:rank='取消';clock=''
     elif '除外' in clock:rank='除外';clock=''
     elif '失格' in clock:rank='失格';clock=''
     elif '同着' in compact(get(354.5,380)):
      if not rows or not rows[-1]['rank'].isdigit() or clock!=prev:raise ValueError(f'{rno} {name}: invalid dead heat')
      rank=rows[-1]['rank']
     else:rank=str(len(rows)+1);prev=clock
     if not re.fullmatch(r'[1-8]',fr) or not re.fullmatch(r'\d{1,2}',num) or not name or not re.fullmatch(r'[牡牝セ]\d+',sa) or not re.fullmatch(r'\d{2}(?:\.\d)?',weight) or not jockey or not re.fullmatch(r'\d+(?:\.\d+)',odds) or (rank.isdigit() and not re.fullmatch(r'\d+:\d{2}\.\d',clock)):raise ValueError(f'{rno} {i} {name!r} {sa!r} {num!r} {weight!r} {jockey!r} {clock!r} {odds!r}')
     hits=[g for g,yy in glyphs if abs(yy-y)<3.9]
     if len(hits)!=1:raise ValueError(f'{rno} #{num}: popularity glyph missing or ambiguous')
     rows.append(dict(zip(FIELDS,[date,venue,rno,rc,surface,dist[0].replace(',',''),turn,weather,going,rank,fr,num,name,sa,weight,jockey,clock,bw,chg,odds,str(hits[0]),str(len(anchors))])))
     last_result_y=y
    if not rows or last_result_y is None:raise ValueError(f'{rno} no runners')
    for r in rows:r['field_size']=str(len(rows));r['popularity']=str(int(r['popularity'])+1) if (date,venue,rno)==('2026-03-29','中京','3') and (r['number'],r['popularity'],r['odds']) in {('1','11','151.3'),('10','12','186.6'),('14','13','209.9'),('6','14','294.4')} else r['popularity']
    for r in rows:r['popularity']=str(1+sum(float(s['odds'])<float(r['odds']) for s in rows)) if tuple((int(s['number']),float(s['odds'])) for s in sorted(rows,key=lambda s:int(s['number'])))==tuple(enumerate({('2026-01-17','京都','4'):(6.8,48.5,20.9,65.8,13.8,9.6,20.9,5.8,220.1,139.5,121.2,41.6,3.4,47.4,40.7,4.0),('2026-01-18','中山','7'):(7.3,53.9,7.1,11.8,15.4,369.3,84.5,126.9,261.4,158.1,276.0,1.3,369.3,314.1,403.6,293.4)}.get((date,venue,rno),()),1)) else r['popularity']
    correct_popularity_28((date,venue,rno),rows)
    if any(int(r['popularity']) != 1+sum(int(s['popularity'])<int(r['popularity']) for s in rows) or any(s['popularity']==r['popularity'] and float(s['odds'])!=float(r['odds']) for s in rows) for r in rows):raise ValueError(f'{rno}: invalid popularity ranks; {date} {venue} rows='+repr([(r['number'],r['odds'],r['popularity']) for r in rows]))
    if [float(r['odds']) for r in sorted(rows,key=lambda r:int(r['popularity']))]!=sorted(float(r['odds']) for r in rows):raise ValueError(f'{rno}: popularity and odds disagree')
    if len({r['number'] for r in rows})!=len(rows):raise ValueError('duplicate horse number')
    footer=clean(p.get_text('text',clip=fitz.Rect(off,last_result_y+2,off+410,min(p.rect.height,last_result_y+60))))
    sizes=re.findall(r'\((\d+)頭\)',footer)
    if not sizes or int(sizes[0])!=len(rows):raise ValueError(f'{rno} field size {sizes} != {len(rows)}')
    out+=rows
 if sorted(set(int(r['race_number']) for r in out)) != ([1,2,3,5,6,7,8,9,10,11,12] if {(r['date'],r['venue']) for r in out}=={('2026-02-08','小倉')} else list(range(1,8)) if {(r['date'],r['venue']) for r in out}=={('2026-02-07','東京')} else list(range(1,13))):raise ValueError('not expected complete races; found='+repr(sorted(set(int(r['race_number']) for r in out)))+'; dates='+repr(sorted({(r['date'],r['venue']) for r in out})))
 return out
# Download only links published in the official annual index.
import json,time,urllib.request,urllib.parse,html.parser,hashlib,base64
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
# Diagnostic-only export for unresolved layouts. Never treats a failed PDF as valid.
def layout_diagnostics_31(path):
 pages=[]
 with fitz.open(path) as doc:
  for p in doc:
   raw=p.get_text('rawdict'); spans=[]
   for b in raw['blocks']:
    for line in b.get('lines',[]):
     for s in line['spans']:
      cs=s.get('chars',[])
      if not cs:continue
      x,y=cs[0]['origin']; t=''.join(c['c'] for c in cs)
      spans.append((round(x,3),round(y,3),t,s.get('font','')))
   cols=[]
   for off in (0,411.03):
    cand=[(x,y,t,f) for x,y,t,f in spans if abs(x-off-21)<8 and re.fullmatch('[1-8]',t) and y>70]
    anchors=[a for a in cand if abs(a[0]-off-21)<1.5]
    end=min((a[1] for a in anchors),default=160)-7
    clip=fitz.Rect(off,0,off+410,max(end,1))
    cols.append({'offset':off,'strict_anchors':anchors,'nearby_anchors':cand,'header':p.get_text('text',clip=clip)[:1500]})
   pages.append({'page':p.number+1,'rect':list(p.rect),'rotation':p.rotation,'fonts':p.get_fonts(full=True),'columns':cols,'header_spans':[s for s in spans if s[1]<170][:500]})
 return {'pymupdf':str(fitz.VersionBind),'pages':pages}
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
   if path.name=='2026-4nakayama7.pdf' and entry['sha256']==NAKAYAMA7_SHA32:entry['verified_snapshot']='R1/R2 official PDF page 1 and JRA web results; manual transcription; exact PDF hash' 
  except Exception as e:
   entry.update(status='failed',reason=str(e))
   if path.is_file() and (str(e).startswith('header:') or str(e).startswith('not expected complete races')):
    try:
     diag=layout_diagnostics_31(path)
     (out/('diagnostic_'+path.stem+'.json')).write_text(json.dumps(diag,ensure_ascii=False,indent=2),encoding='utf-8')
    except Exception as diag_error: entry['diagnostic_error']=str(diag_error)
   # Export exact failed source as base64 JSON, included by existing *.json artifact rule.
   # No guessing or OCR substitution; preserve the original for independent inspection.
   if path.is_file() and path.name in {'2026-4chukyo3.pdf','2026-5hanshin3.pdf','2026-5nakayama3.pdf','2026-4nakayama7.pdf'}:
    try:
     raw=path.read_bytes()
     if not raw.startswith(b'%PDF-'):raise ValueError('not PDF')
     (out/('source_'+path.stem+'.json')).write_text(json.dumps({'file':path.name,'encoding':'base64','sha256':hashlib.sha256(raw).hexdigest(),'data':base64.b64encode(raw).decode('ascii')}),encoding='utf-8')
    except Exception as source_error:entry['source_export_error']=str(source_error)
  report.append(entry); print(entry)
 with (out/'candidate_REVIEW_REQUIRED.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
 (out/'report.json').write_text(json.dumps({'review_required':True,'notes':'Layout and popularity glyph checks only. Manual verification required before import. Not a complete annual dataset.','files':report},ensure_ascii=False,indent=2),encoding='utf-8')
 print('Candidate rows',len(rows),'failed files',sum(x['status']=='failed' for x in report))
# Batch #33: capture official HTML evidence for the three damaged PDF sources.
# This is a diagnostic collector only: no candidate CSV rows are accepted from HTML here.
import gzip,html
WEB33_SEEDS={
 '2026-4chukyo3.pdf':('中京','0720260403','sw01sde1007202604030120261212/78'),
 '2026-5hanshin3.pdf':('阪神','0920260503','sw01sde1009202605030120261212/3D'),
 '2026-5nakayama3.pdf':('中山','0620260503','sw01sde0106202605030120261212/80'),
}
def web33_keys(raw,meeting):
 # Only follow exact keys actually present in official HTML; do not invent checksums.
 text=html.unescape(urllib.parse.unquote(raw))
 pat=r'\b(sw01(?:sde|ddd|dde)(?:10|01)'+re.escape(meeting)+r'(?:0[1-9]|1[0-2])20261212/[0-9A-Fa-f]{2})\b'
 return sorted(set(re.findall(pat,text)))
def web33_download(key):
 kind=key[4:7]; endpoint='S' if kind=='sde' else 'D' if kind in ('ddd','dde') else 'O'
 url='https://sp.jra.jp/JRADB/access'+endpoint+'.html?CNAME='+urllib.parse.quote(key,safe='')
 req=urllib.request.Request(url,headers={'User-Agent':'SCOUTER personal research diagnostic/0.7'})
 time.sleep(2)
 with urllib.request.urlopen(req,timeout=25) as resp:
  final=resp.geturl()
  if urllib.parse.urlsplit(final).hostname not in {'sp.jra.jp','app.jra.jp','www.jra.go.jp','jra.jp'}:raise ValueError('unexpected redirect')
  raw=resp.read(2*1024*1024+1)
  if len(raw)>2*1024*1024:raise ValueError('HTML too large')
  charset=resp.headers.get_content_charset()
  if not charset:
   m=re.search(rb'charset\s*=\s*[\"\']?([\w-]+)',raw[:8192],re.I);charset=m.group(1).decode('ascii') if m else 'utf-8'
  try: text=raw.decode(charset)
  except (UnicodeError,LookupError):
   for enc in ('utf-8','cp932','euc_jp'):
    try:text=raw.decode(enc);charset=enc;break
    except UnicodeError:continue
   else:raise ValueError('unable to decode official HTML')
 return url,final,charset,raw,text

def web_recovery33(out):
 out=Path(out); report=json.loads((out/'report.json').read_text(encoding='utf-8')); manifest=[]
 for item in report['files']:
  name=item['file']
  if item['status']!='failed' or name not in WEB33_SEEDS:continue
  venue,meeting,seed=WEB33_SEEDS[name]; pending=[seed]; seen=set(); captures=[]; errors=[]; chosen=set()
  # At most one successful result, detailed entry and other entry per race; bounded requests.
  while pending and len(seen)<48:
   key=pending.pop(0)
   if key in seen:continue
   kind=key[4:7];rno=int(key.split('/')[0][-10:-8]);tag=(kind,rno)
   if tag in chosen:continue
   seen.add(key)
   try:
    url,final,charset,raw,text=web33_download(key)
    plain=compact(html.unescape(re.sub(r'<[^>]*>',' ',text)))
    if not ('2026年12月12日' in plain and venue in plain):raise ValueError('expected date/venue absent')
    if kind=='sde' and not ('レース結果' in plain):raise ValueError('result marker absent')
    if kind in ('ddd','dde') and '出馬表' not in plain:raise ValueError('entry marker absent')
    captures.append({'key':key,'race':rno,'kind':kind,'url':url,'final_url':final,'charset':charset,'sha256':hashlib.sha256(raw).hexdigest(),'encoding':'gzip+base64','data':base64.b64encode(gzip.compress(raw,mtime=0)).decode('ascii')});chosen.add(tag)
    keys=web33_keys(text,meeting)
    # Prioritize results and entries over odds/other pages; skip duplicates.
    pending=sorted(set(pending+keys)-seen,key=lambda k:({'sde':0,'ddd':1,'dde':2}.get(k[4:7],3),k))
   except Exception as e:errors.append({'key':key,'reason':str(e)});print('WEB33 failed',key,str(e),flush=True)
  path=out/('web_recovery_'+Path(name).stem+'.json');path.write_text(json.dumps({'source_pdf':name,'review_required':True,'captures':captures,'errors':errors},ensure_ascii=False),encoding='utf-8')
  m={'source_pdf':name,'result_races':sorted({c['race'] for c in captures if c['kind']=='sde'}),'entry_races':sorted({c['race'] for c in captures if c['kind'] in ('ddd','dde')}),'captures':len(captures),'errors':errors,'candidate_rows_added':0};manifest.append(m);print('WEB33',m,flush=True)
 (out/'web_recovery_manifest.json').write_text(json.dumps({'diagnostic_only':True,'files':manifest},ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--limit',type=int,default=3);ap.add_argument('--offset',type=int,default=0);ap.add_argument('--out',default='batch_output');ap.add_argument('--local',nargs='*');args=ap.parse_args()
 if not 1<=args.limit<=100 or args.offset<0:ap.error('limit 1–100, nonnegative offset')
 batch(args)
 if not args.local:web_recovery33(args.out)
