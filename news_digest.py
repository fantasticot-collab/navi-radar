"""Private headline reader; diversity is a selection heuristic, not editorial truth."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
import time
import unicodedata
from collections import Counter
from urllib.parse import urlsplit

# Official publisher RSS directories. No article crawling or redistribution.
NEWS_FEEDS = {
    'news_nippon': ('https://www.nippon.com/ja/rss-others/news.xml', 'nippon.com News', 'general'),
    'news_itmedia': ('https://rss.itmedia.co.jp/rss/2.0/news_domestic.xml', 'ITmedia NEWS 国内', 'technology'),
    'news_science': ('https://rss.itmedia.co.jp/rss/2.0/news_technology.xml', 'ITmedia NEWS 科学技術', 'technology'),
    'news_life': ('https://news.mynavi.jp/rss/kurashi/life', 'マイナビニュース ワーク＆ライフ', 'life'),
    'news_sports': ('https://news.mynavi.jp/rss/entertainment/entertainment/sports', 'マイナビニュース スポーツ', 'culture_sports'),
}
DEFAULT = ('news_nippon','news_itmedia','news_life')
CATEGORIES = ('politics','society','economy','international','technology','life','culture_sports','disaster')
RULES = (
 ('disaster', r'地震|津波|台風|大雨|洪水|噴火|災害|避難'),
 ('society', r'逮捕|事件|事故|裁判|判決|警察|捜査|不正|死亡|火災'),
 ('international', r'外交|首脳会談|国際|外相|国連|海外|米国|中国|韓国|台湾|ロシア|ウクライナ'),
 ('politics', r'首相|国会|衆院|参院|選挙|内閣|政党|与党|野党|閣議|政府|法案'),
 ('technology', r'AI|人工知能|半導体|宇宙|研究|科学|技術|サイバー'),
 ('life', r'医療|介護|教育|学校|子育て|年金|労働|賃金|暮らし|健康|物価'),
 ('economy', r'経済|株価|国債|日銀|金融|為替|企業|決算|景気|貿易|投資'),
 ('culture_sports', r'スポーツ|野球|サッカー|五輪|文化|映画|芸能|音楽|優勝'),
)
def category(title, hint):
    if hint != 'general':
        return hint
    for cat, pattern in RULES:
        if re.search(pattern,title,re.IGNORECASE):
            return cat
    return 'unclassified'

def stamp(value):
    if not isinstance(value,str) or len(value)>100:
        return None
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        try: dt=parsedate_to_datetime(value)
        except (ValueError,TypeError,OverflowError): return None
    if dt.tzinfo is None: return None
    try: return dt.timestamp()
    except (ValueError,OverflowError,OSError): return None

def normalized(title):
    return ''.join(c for c in unicodedata.normalize('NFKC',title).casefold() if c.isalnum())

def publisher(feed):
    if feed.startswith('news_itmedia') or feed=='news_science': return 'itmedia'
    if feed in ('news_life','news_sports'): return 'mynavi'
    return 'nippon'

def select(results, now, limit):
    candidates=[]
    excluded=Counter()
    for key,result in results.items():
        if result.get('status')!='OK': continue
        for row in result.get('entries',[]):
            title=row.get('title'); link=row.get('url')
            if not isinstance(title,str) or not normalized(title) or not isinstance(link,str):
                excluded['invalid_entry']+=1; continue
            try:
                p=urlsplit(link)
                if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:
                    raise ValueError()
            except ValueError:
                excluded['invalid_entry']+=1; continue
            t=stamp(row.get('published_or_updated'))
            if t is None or not now-48*3600<=t<=now+120:
                excluded['stale_or_unknown_date']+=1; continue
            candidates.append({'title':title,'url':link,'published_or_updated':row['published_or_updated'],
                'source':NEWS_FEEDS[key][1],'feed':key,'category':category(title,NEWS_FEEDS[key][2]),'_t':t})
    candidates.sort(key=lambda r:r['_t'],reverse=True)
    chosen=[]; titles=set(); links=set(); cats=Counter(); publishers=Counter()
    def take(row):
        key=normalized(row['title']); link=row['url'].split('#',1)[0]
        cat=row['category']; pub=publisher(row['feed'])
        if key in titles or link in links: return False
        if cats[cat]>= (2 if cat=='unclassified' else 3) or publishers[pub]>= (6 if pub=='nippon' else 3): return False
        titles.add(key); links.add(link); cats[cat]+=1; publishers[pub]+=1
        chosen.append({k:v for k,v in row.items() if k!='_t'})
        return True
    # First pass seeks one current headline per available field.
    for row in candidates:
        if len(chosen)>=limit: break
        if cats[row['category']]==0: take(row)
    # Then fill available slots under the same category/publisher limits.
    for row in candidates:
        if len(chosen)>=limit: break
        take(row)
    return chosen,dict(cats),dict(excluded)

def digest(feeds=None,limit=10,*,loader,clock=time.time):
    feeds=list(DEFAULT) if feeds is None else feeds
    if not isinstance(feeds,list) or not 1<=len(feeds)<=3 or any(not isinstance(f,str) or f not in NEWS_FEEDS for f in feeds) or len(set(feeds))!=len(feeds) or type(limit) is not int or not 1<=limit<=10:
        return {'status':'INVALID_INPUT','available_feeds':list(NEWS_FEEDS),'max_feeds_per_call':3}
    results={}
    for key in feeds:
        try: results[key]=loader(key,20)
        except Exception: results[key]={'status':'UNAVAILABLE','error':'loader_failed'}
    chosen,cats,excluded=select(results,clock(),limit)
    missing=[c for c in CATEGORIES if not cats.get(c)]
    coverage={k:{'status':v.get('status','UNAVAILABLE'),'error':v.get('error'),'retrieved_at_jst':v.get('retrieved_at_jst')} for k,v in results.items()}
    return {'status':'OK' if len(chosen)==limit and not missing and all(v['status']=='OK' for v in coverage.values()) else 'PARTIAL' if chosen else 'UNAVAILABLE',
            'headlines':chosen,'category_counts':cats,'missing_categories':missing,'source_status':coverage,
            'excluded':excluded,'requested_count':limit,'returned_count':len(chosen),'candidate_selection':'freshness_and_diversity_not_editorial_rank',
            'notice':'個人のRSS購読用。見出し・リンクのみ。分類は暫定キーワード推定、完全な重複判定ではない。国内関連性・重要度・事実は別途確認。欠けた分野を官公庁発表で穴埋めしない。'}
