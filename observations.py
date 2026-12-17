"""Bounded, read-only public data adapters. No arbitrary URL inputs."""
from __future__ import annotations
import json, math, re, threading, time
from datetime import datetime, timezone, date
from urllib.request import Request
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET
from radar import YAHOO_RADAR, yahoo_radar_link, DataError, number, jst, VERSION, read_public, UPSTREAM_TIMEOUT_SECONDS

FEEDS = {
 'jma_weather': ('https://www.data.jma.go.jp/developer/xml/feed/extra_l.xml', '気象庁 随時情報（長期）'),
 'jma_earthquake': ('https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml', '気象庁 地震火山情報（長期）'),
 'boj': ('https://www.boj.or.jp/rss/whatsnew.xml', '日本銀行'),
 'boj_statistics': ('https://www.boj.or.jp/rss/statistics.xml', '日本銀行 統計'),
 'mof': ('https://www.mof.go.jp/news.rss', '財務省'),
 'mlit': ('https://www.mlit.go.jp/pressrelease.rdf', '国土交通省 報道発表'),
 'mlit_disaster': ('https://www.mlit.go.jp/saigai.rdf', '国土交通省 災害情報'),
}
MAPS = 'https://api.rainviewer.com/public/weather-maps.json'
FX = 'https://api.frankfurter.dev/v2/rates'
USGS = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson'
FORECAST = 'https://api.open-meteo.com/v1/forecast'
AIR = 'https://air-quality-api.open-meteo.com/v1/air-quality'
GEO = 'https://geocoding-api.open-meteo.com/v1/search'
LINKS = {
 'road': [('JARTIC 道路交通情報','https://www.jartic.or.jp/'),('JARTIC オープンデータ（規約同意が必要なAPIあり）','https://www.jartic.or.jp/service/opendata/')],
 'rail': [('JR西日本 列車運行情報入口','https://www.jr-odekake.net/'),('ODPT 登録制開発者サイト','https://developer.odpt.org/')],
 'stock': [('バンダイ ガシャポンどこ？','https://www.gashapon.jp/shop/gplus.php')],
 'radar': [('気象庁 雨雲の動き','https://www.jma.go.jp/bosai/rain/'),('RainViewer','https://www.rainviewer.com/'),('Yahoo!天気・災害 雨雲レーダー',YAHOO_RADAR)],
 'disaster': [('気象庁 防災気象情報','https://www.jma.go.jp/jma/bosaiinfo/rain_portal.html'),('気象庁 XML配信仕様','https://xml.kishou.go.jp/xmlpull.html')],
 'economy': [('日銀 時系列統計','https://www.stat-search.boj.or.jp/'),('財務省','https://www.mof.go.jp/')],
 'news': [('財務省','https://www.mof.go.jp/'),('国土交通省','https://www.mlit.go.jp/'),('日本銀行','https://www.boj.or.jp/')],
}
from news_digest import NEWS_FEEDS, digest as select_news
from jma_forecast import URLS as JMA_FORECAST_URLS, AREAS as JMA_AREAS
FEEDS.update({k:(v[0],v[1]) for k,v in NEWS_FEEDS.items()})
ALLOWED={u for u,_ in FEEDS.values()}|{MAPS,FX,USGS,FORECAST,AIR,GEO}|JMA_FORECAST_URLS
_LOCK=threading.Lock(); _CACHE={}; _CALLS=[]; _HEALTH={}
_MAX=2_000_000
RADAR_MAX_FRAME_AGE=1200  # provisional: 20 minutes
RADAR_MAX_FUTURE_SKEW=120
RADAR_METADATA_TTL=300

def retrieve(url, params=None, ttl=300):
    if url not in ALLOWED: raise DataError('unapproved_endpoint')
    key=url+('?' + urlencode(params) if params else '')
    with _LOCK:
        now=time.time(); old=_CACHE.get(key)
        if old and now-old[0]<ttl: return old[1],old[0],True
        _CALLS[:]=[t for t in _CALLS if now-t<86400]
        if len(_CALLS)>=240 or sum(t>now-60 for t in _CALLS)>=12: raise DataError('local_rate_limit')
        _CALLS.append(now)
    try:
        req=Request(key,headers={'User-Agent':'NaviRadar/0.2 (personal non-commercial)','Accept':'application/json, application/atom+xml, application/rss+xml, application/xml, text/xml, */*'})
        raw=read_public(req, _MAX)
    except Exception as e:
        detail=str(e) if isinstance(e, DataError) else 'fetch_failed:'+type(e).__name__
        with _LOCK: _HEALTH[url]={'status':'fetch_failed','error':detail,'checked_at_jst':jst(time.time())}
        raise DataError(detail) from None
    t=time.time()
    with _LOCK:
        if len(_CACHE)>=64: _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key]=(t,raw); _HEALTH[url]={'status':'http_ok_not_schema_verified','checked_at_jst':jst(t)}
    return raw,t,False

def error(source, e):
    return {'status':'UNAVAILABLE','source_url':source,'error':str(e)[:100] if isinstance(e,DataError) else type(e).__name__,'notice':'取得不能・形式不一致。異常なしとは判断しない。'}

def envelope(source_url, fetched, cached, **data):
    return {'status':'OK','source_url':source_url,'retrieved_at_jst':jst(fetched),'cache_used':cached,**data}

def get_json(url, params=None, ttl=300, fetcher=retrieve):
    raw,t,c=fetcher(url,params,ttl); return json.loads(raw),t,c

def safe_link(value):
    if not isinstance(value,str) or len(value)>2000: return None
    try:
        p=urlsplit(value); return value if p.scheme in ('https','http') and p.hostname and not p.username and not p.password else None
    except ValueError: return None

def tag(element): return element.tag.rsplit('}',1)[-1]
def child_text(el,*names):
    for name in names:
        for ch in el:
            if tag(ch)==name and ch.text: return ch.text.strip()[:350]
    return None

def parse_feed(raw, limit):
    if b'\x00' in raw or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper(): raise DataError('xml_dtd_forbidden')
    root=ET.fromstring(raw)
    if tag(root) not in ('feed','rss','RDF'): raise DataError('invalid_feed_root')
    entries=[]
    for node in root.iter():
        if tag(node) not in ('entry','item'): continue
        title=child_text(node,'title')
        if not title: continue
        link=None
        for ch in node:
            if tag(ch)=='link' and ch.get('rel','alternate')=='alternate':
                link=safe_link(ch.get('href') or ch.text); break
        entries.append({'title':title,'published_or_updated':child_text(node,'updated','pubDate','published','date'),'url':link,'summary':child_text(node,'summary')})
        if len(entries)>=limit: break
    return entries

def feed(name, limit=12, fetcher=retrieve):
    if name not in FEEDS or type(limit) is not int or not 1<=limit<=30: return {'status':'INVALID_INPUT','available_feeds':list(FEEDS)}
    url,label=FEEDS[name]
    try:
        raw,t,c=fetcher(url,None,300); rows=parse_feed(raw,limit)
        if name in NEWS_FEEDS:
            for row in rows: row.pop('summary',None)
            return envelope(url,t,c,source=label,entries=rows,notice='個人用RSS購読の見出し・リンク。発表時刻と事実は別途確認。再配信しない。')
        return envelope(url,t,c,source=label,entries=rows,notice='公開フィードの見出し・発表時刻。順序は配信元のまま。空でも警報解除・災害なしを意味しない。JMA長期フィードは毎時更新。現在の警報状態や本文の地域適用は未解析。')
    except Exception as e: return error(url,e)

def radar_frames(latitude,longitude,fetcher=retrieve, *, clock=time.time):
    if not number(latitude,-85,85) or not number(longitude,-180,180): return {'status':'INVALID_INPUT'}
    lat,lon=round(latitude,2),round(longitude,2)
    try:
        data,t,c=get_json(MAPS,ttl=RADAR_METADATA_TTL,fetcher=fetcher)
        now=clock()
        if not number(t,now-RADAR_METADATA_TTL,now+RADAR_MAX_FUTURE_SKEW): raise DataError('stale_or_invalid_radar_metadata')
        if data.get('host')!='https://tilecache.rainviewer.com': raise DataError('unexpected_tile_host')
        frames=[]
        for f in data['radar']['past']:
            ts,path=f.get('time'),f.get('path')
            if type(ts) is not int or not now-4*3600<=ts<=now+RADAR_MAX_FUTURE_SKEW or not isinstance(path,str) or not re.fullmatch(r'/v2/radar/[0-9a-fA-F]{8,64}',path): continue
            frames.append({'frame_generated_at_jst':jst(ts),'frame_unix':ts,'image_url':f"https://tilecache.rainviewer.com{path}/256/7/{lat:.2f}/{lon:.2f}/2/0_0.png"})
        if not frames: raise DataError('no_recent_frames')
        frames.sort(key=lambda f:f['frame_unix'])
        latest_age=max(0,now-frames[-1]['frame_unix'])
        if latest_age>RADAR_MAX_FRAME_AGE: raise DataError('stale_radar_frame')
        return envelope(MAPS,t,c,source='Weather data by RainViewer',attribution_url='https://www.rainviewer.com/',frames=frames[-3:],latest_frame_age_seconds=round(latest_age),age_evaluated_at_jst=jst(now),metadata_age_seconds=round(max(0,now-t)),frame_age_limit_seconds=RADAR_MAX_FRAME_AGE,coverage_url=f'https://tilecache.rainviewer.com/v2/coverage/0/256/7/{lat:.2f}/{lon:.2f}/0/0_0.png',image_bytes_fetched=False,radar_interpreted=False,notice='観測合成画像のリンクのみ。画像未取得・未解析。フレーム生成時刻は個々の観測時刻ではない。カバレッジ・降雨・将来予報を断定しない。')
    except Exception as e: return error(MAPS,e)

def earthquake(limit=10,fetcher=retrieve):
    if type(limit) is not int or not 1<=limit<=30: return {'status':'INVALID_INPUT'}
    try:
        d,t,c=get_json(USGS,ttl=300,fetcher=fetcher)
        if d.get('type')!='FeatureCollection' or not isinstance(d.get('features'),list): raise DataError('invalid_usgs_schema')
        rows=[]
        for f in d['features']:
            p=f.get('properties',{}); g=f.get('geometry') or {}; xyz=g.get('coordinates',[]); ts=p.get('time'); mag=p.get('mag')
            if not number(ts,0,4e12) or not number(mag,-5,12) or len(xyz)<3 or not number(xyz[0],-180,180) or not number(xyz[1],-90,90) or not number(xyz[2],-100,1000): continue
            rows.append({'event_time_jst':jst(ts/1000),'epoch_ms':ts,'magnitude':mag,'place':str(p.get('place',''))[:200],'longitude':xyz[0],'latitude':xyz[1],'depth_km':xyz[2],'url':safe_link(p.get('url'))})
        rows.sort(key=lambda r:r['epoch_ms'],reverse=True)
        return envelope(USGS,t,c,source='USGS',events=rows[:limit],notice='世界・過去24時間・M2.5以上のフィード。速報値は改訂あり。日本の震度や津波警報の代替ではない。')
    except Exception as e: return error(USGS,e)

def fx(base='USD',quote='JPY',fetcher=retrieve):
    if not all(isinstance(x,str) and re.fullmatch('[A-Z]{3}',x) for x in (base,quote)) or base==quote: return {'status':'INVALID_INPUT'}
    try:
        d,t,c=get_json(FX,{'base':base,'quotes':quote},900,fetcher)
        if not isinstance(d,list): raise DataError('invalid_fx_schema')
        valid=[]
        for row in d:
            if row.get('base')!=base or row.get('quote')!=quote or not number(row.get('rate'),1e-12,1e12): continue
            day=date.fromisoformat(row['date']); valid.append((day,row['rate']))
        if not valid: raise DataError('no_matching_rate')
        day,rate=max(valid)
        return envelope(FX,t,c,source='Frankfurter (daily reference rate, multiple sources)',base=base,quote=quote,date=day.isoformat(),rate=rate,notice='日次参考値。リアルタイムの売買価格ではない。休日時点の更新遅延あり。')
    except Exception as e: return error(FX,e)

def hourly(kind,latitude,longitude,hours=24,fetcher=retrieve):
    if kind not in ('weather','air') or not number(latitude,-90,90) or not number(longitude,-180,180) or type(hours) is not int or not 1<=hours<=48: return {'status':'INVALID_INPUT'}
    url=FORECAST if kind=='weather' else AIR
    manual = {'yahoo_radar_link': yahoo_radar_link(latitude, longitude)} if kind == 'weather' else {}
    fields=('temperature_2m','relative_humidity_2m','precipitation_probability','precipitation','weather_code','wind_speed_10m','wind_gusts_10m') if kind=='weather' else ('pm2_5','pm10','nitrogen_dioxide','ozone')
    try:
        d,t,c=get_json(url,{'latitude':round(latitude,2),'longitude':round(longitude,2),'hourly':','.join(fields),'timezone':'GMT','timeformat':'unixtime','forecast_hours':hours},300,fetcher)
        h=d['hourly']; units=d['hourly_units']; times=h['time']
        if d.get('utc_offset_seconds')!=0 or not isinstance(times,list) or not 1<=len(times)<=hours or any(type(x) is not int for x in times) or any(b-a!=3600 for a,b in zip(times,times[1:])): raise DataError('invalid_timeline')
        if any(not isinstance(h.get(k),list) or len(h[k])!=len(times) or not isinstance(units.get(k),str) for k in fields): raise DataError('invalid_hourly_fields')
        rows=[{'time_jst':jst(ts),**{k:h[k][i] if number(h[k][i],-1e6,1e6) else None for k in fields}} for i,ts in enumerate(times)]
        return envelope(url,t,c,**manual,source='Open-Meteo'+(' / CAMS' if kind=='air' else ''),units={k:units[k] for k in fields},grid=[d.get('latitude'),d.get('longitude')],hours=rows,notice='モデル予報であり実測ではない。欠測はnull。')
    except Exception as e: return {**error(url,e), **manual}

def geocode(city,fetcher=retrieve):
    if not isinstance(city,str) or not 2<=len(city)<=60 or any(c.isdigit() for c in city): return {'status':'INVALID_INPUT','notice':'公開の市区町村名のみ。住所や個人情報は入力しない。'}
    try:
        d,t,c=get_json(GEO,{'name':city,'count':5,'language':'ja','format':'json'},300,fetcher)
        rows=[{k:r.get(k) for k in ('name','latitude','longitude','country','admin1','timezone')} for r in d.get('results',[]) if number(r.get('latitude'),-90,90) and number(r.get('longitude'),-180,180)]
        return envelope(GEO,t,c,source='Open-Meteo / GeoNames',candidates=rows,notice='同名地点に注意。自動選択しない。')
    except Exception as e: return error(GEO,e)

def official_links(topic):
    if topic not in LINKS: return {'status':'INVALID_INPUT','topics':list(LINKS)}
    return {'status':'LINK_ONLY','topic':topic,'links':[{'name':n,'url':u} for n,u in LINKS[topic]],'live_data_retrieved':False,'notice':'公式確認先のみ。運行正常・在庫あり・通行可能等は未確認。'}

def status():
    with _LOCK: health=dict(_HEALTH); calls=sum(t>time.time()-86400 for t in _CALLS)
    return {'version':VERSION,'status':'OK','mode':'read_only','feeds':list(FEEDS),'jma_forecast_areas':list(JMA_AREAS),'news_feeds':list(NEWS_FEEDS),'link_only_topics':list(LINKS),'provider_http_checks':health,'public_data_request_budget_24h':240,'requests_used_process_local':calls,'route_forecast_separate_budget':300,'budget_persistent':False,'no_paid_fallback':True,'upstream_socket_timeout_seconds':UPSTREAM_TIMEOUT_SECONDS,'automatic_upstream_retries':0,'bundle_execution':'sequential; prefer single calls when caller deadline is unknown','monitoring':'on demand only; no autonomous polling','notice':'HTTP成功は内容や鮮度の確認と異なる。再起動でキャッシュと予算カウンタはリセット。'}


def _bundle_result(results):
    statuses = [r.get('status') for r in results.values()]
    state = 'OK' if all(s == 'OK' for s in statuses) else 'PARTIAL' if 'OK' in statuses else 'UNAVAILABLE'
    return {'status': state, 'results': results,
            'notice': '各情報源の取得時刻・欠測・制約を個別に確認。取得不能を異常なしと解釈しない。'}


def feed_bundle(feeds, limit_per_feed=5, *, loader=feed):
    if (not isinstance(feeds, list) or not 1 <= len(feeds) <= 3
            or any(not isinstance(f, str) or f not in FEEDS for f in feeds)
            or len(set(feeds)) != len(feeds) or type(limit_per_feed) is not int
            or not 1 <= limit_per_feed <= 10):
        return {'status': 'INVALID_INPUT', 'available_feeds': list(FEEDS)}
    results = {}
    # Use existing capped/cache-aware adapters; one failure never aborts the others.
    for f in feeds:
        try:
            results[f] = loader(f, limit_per_feed)
        except Exception as e:
            results[f] = error(FEEDS[f][0], e)
    return _bundle_result(results)


def local_overview(latitude, longitude, hours=6, *, hourly_loader=hourly, radar_loader=radar_frames):
    if (not number(latitude, -85, 85) or not number(longitude, -180, 180)
            or type(hours) is not int or not 1 <= hours <= 12):
        return {'status': 'INVALID_INPUT'}
    lat, lon = round(latitude, 2), round(longitude, 2)
    jobs = [('weather', FORECAST, lambda: hourly_loader('weather', lat, lon, hours)),
            ('air_quality', AIR, lambda: hourly_loader('air', lat, lon, hours)),
            ('rain_images', MAPS, lambda: radar_loader(lat, lon))]
    results = {}
    for name, url, action in jobs:
        try:
            results[name] = action()
        except Exception as e:
            results[name] = error(url, e)
    return {**_bundle_result(results), 'requested_area': [lat, lon],
            'radar_interpreted': False, 'travel_safety_assessed': False}
