"""駅の記事の情報欄（cache/japan_railways/jawiki_infobox.json）から、駅名標に要るもの
（読み・ローマ字・駅番号・前後の駅）を路線ごとに抜き出す → cache/japan_railways/signs.json。"""
import json,re,csv,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent.parent
db=json.load(open(ROOT/'cache/japan_railways/jawiki_infobox.json'))
# 駅名の異体字（国土数値情報と記事名で書き方が違う: 飛騨と飛驒、遥堪と遙堪、鴬の森と鶯の森など）。くらべるときにそろえる
VARIANT=str.maketrans({'驒':'騨','遙':'遥','鶯':'鴬','萊':'莱','曽':'曾','祇':'祗','ヶ':'ケ','ヵ':'カ','𠮷':'吉','髙':'高','﨑':'崎','檜':'桧'})
def rd(p): return list(csv.DictReader([l for l in open(p,encoding='utf-8') if not l.startswith('#')],delimiter='\t'))
lines=rd(ROOT/'decks/japan_railways/lines.tsv'); stations=rd(ROOT/'decks/japan_railways/stations.tsv')
wiki2line={}
for r in lines:
    wiki2line.setdefault(r['wiki'],[]).append(r['id'])
# 情報欄の路線（運転系統の記事）→ デッキの路線（正式な線名）。記事に正式な線名が出てこないもの
ALIAS={'東海道線 (JR東日本)':['東日本旅客鉄道/東海道線'],'京浜東北線':['東日本旅客鉄道/東北線','東日本旅客鉄道/東海道線'],
 '京浜東北・根岸線':['東日本旅客鉄道/東北線','東日本旅客鉄道/東海道線','東日本旅客鉄道/根岸線'],
 '宇都宮線':['東日本旅客鉄道/東北線'],'上野東京ライン':['東日本旅客鉄道/東北線','東日本旅客鉄道/東海道線'],
 '中央線快速':['東日本旅客鉄道/中央線'],'中央・総武緩行線':['東日本旅客鉄道/中央線','東日本旅客鉄道/総武線'],
 '横須賀・総武快速線':['東日本旅客鉄道/総武線','東日本旅客鉄道/横須賀線'],'常磐快速線':['東日本旅客鉄道/常磐線'],
 '常磐線各駅停車':['東日本旅客鉄道/常磐線'],'埼京線':['東日本旅客鉄道/赤羽線'],
 '東海道線 (名古屋地区)':['東海旅客鉄道/東海道線'],'東海道線 (静岡地区)':['東海旅客鉄道/東海道線'],
 '神戸市営地下鉄山手線':['神戸市/西神・山手線'],'神戸市営地下鉄西神線':['神戸市/西神・山手線'],'のと鉄道七尾線':['のと鉄道/七尾線']}
KEYS=r'(?:所属路線|駅番号|前の駅|次の駅|駅間キロ|キロ程)\d*'
def fields(b):
    f={};cur=None
    # 1行に「|駅番号1=…|駅番号2=…」と続けて書いたもの（吉塚駅など）を行に分ける
    b=re.sub(r'(?<=\}\})\s*\|(?=\s*'+KEYS+r'\s*=)','\n|',b)
    for l in b.split('\n'):
        m=re.match(r'\|+\s*([^=|]+?)\s*=(.*)',l)   # 「||駅番号 =」と縦線を重ねたもの（西唐津駅）も
        if m: cur=m.group(1).strip(); f[cur]=m.group(2).strip()
        elif cur: f[cur]+='\n'+l
    return fix_index(f)
def fix_index(f):
    # 駅番号を「電報略号」の欄に書いたもの（中京競馬場前駅の NH24）。電報略号はふつうカタカナなので、番号のテンプレートなら駅番号とみなす
    if not any(re.match(r'駅番号\d*$',k) for k in f) and re.search(NUMT,f.get('電報略号','')): f['駅番号']=f.pop('電報略号')
    idx=sorted({re.sub(r'\D','',k) for k in f if re.match(r'(所属路線|前の駅|次の駅|駅番号)\d*$',k)})
    # 番号の欄の添え字が路線の欄とずれているもの（新長田駅の「所属路線1」と「駅番号2」など）: 路線の無い番号の欄が1つ、番号の無い路線の欄が1つなら結ぶ
    nol=[i for i in idx if clean(f.get('駅番号'+i,'')).strip() and '所属路線'+i not in f]
    non=[i for i in idx if '所属路線'+i in f and not clean(f.get('駅番号'+i,'')).strip()]
    if len(nol)==1 and len(non)==1 and nol[0]!='': f['駅番号'+non[0]]=f['駅番号'+nol[0]]
    # 路線の欄に路線記号だけが書いてあり、同じ記号の番号がほかの欄にあるもの（鳥羽駅の近鉄志摩線 M78 は鳥羽線の欄）
    for i in idx:
        if '所属路線'+i in f and not clean(f.get('駅番号'+i,'')).strip():
            sym=re.findall(r'\{\{\s*[^{}|]*駅番号[^{}|]*\|\s*([A-Z]{1,3})\s*\}\}',f['所属路線'+i])
            if sym:
                for j in idx:
                    if j!=i and any(n['code']==sym[0] for n in nums(clean(f.get('駅番号'+j,'')))): f['駅番号'+i]=f['駅番号'+j]; break
    return f
NOTE_T=('Efn3','Efn2','efn2','efn','Efn','Refnest','refnest','R','sfn','Sfn')
def strip_notes(s):
    """注釈のテンプレート（入れ子のものも）を取り除く。"""
    out=[];i=0
    while i<len(s):
        m=re.match(r'\{\{\s*([^|{}]+?)\s*[|}]',s[i:])
        if m and m.group(1) in NOTE_T:
            d=0;j=i
            while j<len(s):
                if s.startswith('{{',j): d+=1;j+=2
                elif s.startswith('}}',j):
                    d-=1;j+=2
                    if d==0: break
                else: j+=1
            i=j;continue
        out.append(s[i]);i+=1
    return ''.join(out)
def clean(s):
    s=re.sub(r'<ref[^>]*/>|<ref.*?</ref>','',s,flags=re.S); s=re.sub(r'<!--.*?-->','',s,flags=re.S)
    return strip_notes(s)
NUMT=r'\{\{(駅番号r|駅番号c|駅番号C|駅番号s|駅番号b|駅番号|名鉄駅番号|近鉄駅番号|JR九駅番号|JR海駅番号|京阪電気鉄道駅番号|南海泉北駅番号|西鉄駅番号|三岐駅番号|駅番号sq)\|([^{}]*)\}\}'
# 番号を数字だけで振る会社・路線（ゆいレールの「19」など）。ほかの路線では数字だけのもの（距離などのこともある）は番号としない
DIGIT_OK={'沖縄都市モノレール','北九州高速鉄道','一畑電車','長良川鉄道','明知鉄道','伊勢鉄道','横浜シーサイドライン','くま川鉄道','WILLER\u3000TRAINS','東日本旅客鉄道/大糸線'}
def digit_ok(lids): return any(l in DIGIT_OK or l.split('/')[0] in DIGIT_OK for l in lids)
NUMLIKE=r'(?:JR-)?[A-Za-z]{0,3}\s*-?\s*\d{1,3}'
def unwrap(s):
    """番号を囲む飾りのテンプレート（Color box・Unbulleted list・Plainlist）をほどく。"""
    def cb(m):
        a=[x.strip() for x in m.group(1).split('|') if '=' not in x]
        v=[x for x in a if re.fullmatch(NUMLIKE,x)]
        return f" '''{v[0]}''' " if v else ' '
    s=re.sub(r'\{\{\s*Color box2?\s*\|([^{}]*)\}\}',cb,s,flags=re.I)
    for _ in range(2):
        s=re.sub(r'\{\{\s*(?:Unbulleted list|ubl|Plainlist|plainlist|Plain list)\s*\|?((?:[^{}]|\{\{[^{}]*\}\})*)\}\}',lambda m:' '+m.group(1).replace('|','\n')+' ',s,flags=re.I)
    return s
def nums(s,digits=False):
    out=[]
    s=unwrap(s)
    for t,a in re.findall(NUMT,s):
        a=[x.strip().strip("'").replace('&nbsp;','') for x in a.split('|')]
        if t=='駅番号r': out.append({'code':a[0],'num':a[1],'color':a[2] if len(a)>2 else '','style':a[3] if len(a)>3 else '','t':t})
        elif t in('駅番号c','駅番号C','駅番号sq'): out.append({'code':re.sub(r'\d+$','',a[1]),'num':re.sub(r'^\D+','',a[1]),'color':a[0],'t':t})
        elif t=='駅番号s' or t=='駅番号': 
            v=a[-1]; out.append({'code':re.sub(r'[\d\s]+$','',v),'num':re.sub(r'^\D+','',v),'color':a[0],'t':t})
        elif t=='駅番号b': out.append({'code':a[2],'num':a[3] if len(a)>3 else '','color':a[0],'t':t})
        else: out.append({'code':a[0],'num':a[1] if len(a)>1 else '','color':'','t':t})
    if not out:   # テンプレートを使わず字で書いた番号（JR西日本の「'''JR-E02'''」など）
        t=re.sub(r'\{\{[^{}]*\}\}|<[^>]*>',' ',s).replace("'",'')
        for c,n in re.findall(r'(?:JR-)?\b([A-Z]{1,3})\s*-?\s*(\d{1,3})\b',t):
            out.append({'code':c,'num':n,'color':'','t':'text'})
    if not out and digits:   # 数字だけの番号（「'''19'''」「14」など）
        t=re.sub(r'\{\{[^{}]*\}\}|<[^>]*>|（[^）]*）|\([^)]*\)',' ',s).replace("'",'')
        out=[{'code':'','num':n,'color':'','t':'digits'} for n in re.findall(r'(?<![\d.])(\d{1,3})(?![\d.])',t)][:1]
    return out
def nb(s):
    s=clean(s or '')
    m=re.search(r'\[\[([^\]|]+)(?:\|([^\]]+))?\]\]',s)
    rest=re.sub(r'\[\[[^\]]*\]\]','',s); rest=re.sub(r'\{\{[^{}]*\}\}','',rest)
    c=re.search(r'([A-Z]{1,3})\s*-?\s*(\d{1,3})',rest)
    code,num=(c.group(1),c.group(2)) if c else ('','')
    if m: return {'article':m.group(1),'name':m.group(2) or re.sub(r'駅.*','',m.group(1)),'code':code,'num':num}
    # リンクの無い駅名（「神田 JC 02」「JO 18 新橋」など）
    t=re.sub(r'\([^)]*\)|（[^）]*）|<[^>]*>|&nbsp;',' ',rest)
    t=re.sub(r'[A-Z]{1,3}\s*-?\s*\d{1,3}','',t)
    w=[x for x in re.split(r'[\s・]+',t) if re.search(r'[\u3040-\u30ff\u4e00-\u9fff]',x)]
    if not w: return None
    name=re.sub(r'駅$','',w[0])
    return {'article':name+'駅','name':name,'code':code,'num':num}
def article_nums(article,lines):
    """駅の記事の情報欄にある、その路線の駅番号（隣の駅の欄に番号が書いてないとき、隣の駅の記事から取る）。"""
    e=db.get(article) or {}
    out=[]
    for b in e.get('boxes') or ([e['box']] if e.get('box') else []):
        f=fields(b)
        for k,v in f.items():
            if not re.match(r'所属路線\d*$',k): continue
            links=[x.split('|')[0] for x in re.findall(r'\[\[([^\]]+)\]\]',clean(v))]
            if set(lines)&{l for x in links for l in wiki2line.get(x,[])+ALIAS.get(x,[])}:
                out+=nums(clean(f.get('駅番号'+k[4:],'')),digit_ok(lines))
    return out
def fill_nb(x,lines,me):
    """隣の駅 x の番号が空なら、隣の駅の記事から（自駅と同じ記号のものを先に）。"""
    if not x or x['num'] or not lines: return x
    ns=article_nums(x['article'],lines)
    if me: ns=[n for n in ns if n['code']==me[0]['code']] or ([] if me[0]['code'] else ns)
    if ns: x=dict(x,code=ns[0]['code'],num=ns[0]['num'],from_article=True)
    return x
def roma1(s):
    s=clean(s); s=re.sub(r'\{\{[^{}]*\}\}','',s); return [x.strip() for x in re.split(r'<br\s*/?>',s) if x.strip()]
def main():
    out={}
    for st in stations:
        e=db.get(st['wiki']) or {}
        bs=e.get('boxes') or ([e['box']] if e.get('box') else [])
        want=set(st['lines'].split('|'))
        res=[]
        for b in bs:
            f=fields(b); kana=clean(f.get('よみがな','')); ro=roma1(f.get('ローマ字',''))
            tlc=re.findall(r'駅番号s\|black\|#ffffff\|([A-Z]{3})',f.get('ローマ字',''))
            idx=sorted({re.sub(r'\D','',k) for k in f if re.match(r'(所属路線|前の駅|次の駅|駅番号)\d*$',k)})
            for i in idx:
                ln=f.get('所属路線'+i,'')
                links=[x.split('|')[0] for x in re.findall(r'\[\[([^\]]+)\]\]',clean(ln))]
                lid=[l for x in links for l in wiki2line.get(x,[])+ALIAS.get(x,[]) if l in want]
                res.append({'lines':sorted(set(lid)),'link':links[:1],'kana':kana,'roma':ro,'tlc':tlc[:1],'num':nums(clean(f.get('駅番号'+i,'')),digit_ok(lid)) or nums(clean(f.get('駅番号','')),digit_ok(lid)),  # 欄が空なら情報欄に1つだけの番号（京急蒲田駅など）
                            
                            'prev':nb(f.get('前の駅'+i)),'next':nb(f.get('次の駅'+i)),'company':clean(f.get('所属事業者',''))[:80],'through':'直通' in ln,'efn':re.findall(r'name="?([^"|}]+)',ln),'note':ln[:800]})
        for x in res:   # 隣の駅の欄に番号が無いもの（数字だけの番号など）は、隣の駅の記事から
            if x['lines'] and not any('新幹線' in l for l in x['lines']):
                x['prev']=fill_nb(x['prev'],x['lines'],x['num']); x['next']=fill_nb(x['next'],x['lines'],x['num'])
        th={n for x in res if x['through'] for n in x['efn']}
        for x in res:
            if set(x['efn'])&th: x['through']=True
        out[st['id']]={'name':st['name'],'wiki':st['wiki'],'want':sorted(want),'signs':res}
    json.dump(out,open(ROOT/'cache/japan_railways/signs.json','w'),ensure_ascii=False,indent=0)
    tot=sum(len(v['want']) for v in out.values()); hit=sum(len({l for s in v['signs'] for l in s['lines']}) for v in out.values())
    print('station-lines',tot,'matched',hit)


if __name__ == '__main__':
    main()
