"""Navi Radar: forecast-only, conservative route assessment."""
from __future__ import annotations
import json, math, threading, time, logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

VERSION = '0.3.4-rc1'
SOURCE = 'https://api.open-meteo.com/v1/forecast'
JST = timezone(timedelta(hours=9))
FIELDS = ('precipitation_probability', 'precipitation', 'weather_code')
WET = {51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}
DRY = {0,1,2,3}
FOG = {45,48}
LOCK = threading.Lock()
REQUESTS = []
CACHE = {}
MAX_POINTS=8
MAX_BODY=512_000
CACHE_TTL=180
MAX_GRID_DISTANCE_KM=15.0  # provisional route quality gate, not model accuracy

class DataError(Exception): pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise DataError('unexpected_redirect')

# Transport timeout is a socket-operation timeout, not a wall-clock deadline.
UPSTREAM_TIMEOUT_SECONDS = 25
TRANSPORT_LOG = logging.getLogger('uvicorn.error')

def read_public(req, max_body, *, opener=None):
    """Read a bounded public response; never log query strings or response bodies."""
    start = time.monotonic()
    host = urlsplit(req.full_url).hostname
    status = None
    outcome = 'internal_error'
    try:
        with (opener if opener is not None else build_opener(NoRedirect())).open(
                req, timeout=UPSTREAM_TIMEOUT_SECONDS) as res:
            status = res.getcode()
            raw = res.read(max_body + 1)
        if len(raw) > max_body:
            raise DataError('response_too_large')
        outcome = 'http_ok_not_schema_verified'
        return raw
    except HTTPError as e:
        status = e.code
        outcome = 'http_error:' + str(e.code)
        e.close()
        raise DataError(outcome) from None
    except URLError as e:
        outcome = 'upstream_timeout' if isinstance(e.reason, TimeoutError) else 'network_error:' + type(e.reason).__name__
        raise DataError(outcome) from None
    except TimeoutError:
        outcome = 'upstream_timeout'
        raise DataError(outcome) from None
    except DataError as e:
        outcome = str(e)
        raise
    except OSError as e:
        outcome = 'network_error:' + type(e).__name__
        raise DataError(outcome) from None
    finally:
        TRANSPORT_LOG.info('radar_upstream host=%s status=%s outcome=%s elapsed_ms=%d',
                           host, status, outcome, round((time.monotonic()-start)*1000))

def number(x, lo, hi):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and lo <= x <= hi

def grid_distance_km(lat, lon, grid_lat, grid_lon):
    """Great-circle distance, including across the international date line."""
    a, b = math.radians(lat), math.radians(grid_lat)
    dlat = b - a
    dlon = math.radians((grid_lon-lon+180)%360-180)
    h = math.sin(dlat/2)**2 + math.cos(a)*math.cos(b)*math.sin(dlon/2)**2
    return 6371.0088 * 2 * math.asin(math.sqrt(max(0.0, min(1.0, h))))

def stamp(s):
    if not isinstance(s,str) or len(s)>40: raise ValueError('時刻はISO 8601形式で指定してください')
    dt=datetime.fromisoformat(s.replace('Z','+00:00'))
    if dt.tzinfo is None: raise ValueError('時差 +09:00 などが必要です')
    return dt.timestamp()

def jst(t): return datetime.fromtimestamp(t,JST).isoformat()

YAHOO_RADAR = 'https://weather.yahoo.co.jp/weather/zoomradar/'


def yahoo_radar_link(lat, lon):
    """Build a human-only link locally. Never fetch or parse Yahoo content."""
    query = urlencode({'lat': f'{lat:.2f}', 'lon': f'{lon:.2f}', 'z': 11})
    return {'status': 'LINK_ONLY', 'name': 'Yahoo!天気・災害 雨雲レーダー',
            'url': YAHOO_RADAR + '?' + query, 'live_data_retrieved': False}


def validate_points(points, now):
    if not isinstance(points,list) or not 1<=len(points)<=MAX_POINTS: raise ValueError('地点数は1〜8')
    out=[]
    for p in points:
        if not isinstance(p,dict): raise ValueError('地点形式が不正')
        lat,lon=p.get('latitude'),p.get('longitude')
        if not number(lat,-90,90) or not number(lon,-180,180): raise ValueError('座標が不正')
        a,b=stamp(p.get('start')),stamp(p.get('end'))
        if not now-300<=a<=b<=now+48*3600 or b-a>6*3600: raise ValueError('開始は現在以降、終了は48時間以内、時間窓は6時間以内')
        label=p.get('label','地点'+str(len(out)+1))
        if not isinstance(label,str) or len(label)>60: raise ValueError('地点名が不正')
        # approximate locations only, not exact street addresses
        out.append((label,round(lat,2),round(lon,2),a,b))
    return out

def reserve(n, now):
    # conservative process-local budget, counts requested locations (not provider billing units)
    REQUESTS[:]=[(t,c) for t,c in REQUESTS if now-t<86400]
    if sum(c for t,c in REQUESTS if now-t<60)+n>32 or sum(c for t,c in REQUESTS)+n>300:
        raise DataError('local_rate_limit')
    REQUESTS.append((now,n))

def fetch(coords):
    key=tuple(coords); now=time.time()
    with LOCK:
        for k in list(CACHE):
            if now-CACHE[k][0]>CACHE_TTL: del CACHE[k]
        cached=CACHE.get(key)
        if cached: return cached[1],cached[0],True
        reserve(len(coords),now)
    qs=urlencode({'latitude':','.join(str(x[0]) for x in coords),'longitude':','.join(str(x[1]) for x in coords),'hourly':','.join(FIELDS),'timezone':'GMT','timeformat':'unixtime','forecast_days':4})
    req=Request(SOURCE+'?'+qs,headers={'User-Agent':'NaviRadar/0.2 (personal non-commercial)','Accept':'application/json'})
    try:
        raw=read_public(req, MAX_BODY)
        payload=json.loads(raw)
    except DataError: raise
    except Exception as e: raise DataError('forecast_unavailable:'+type(e).__name__) from None
    data=payload if isinstance(payload,list) else [payload]
    if len(data)!=len(coords) or any(not isinstance(d,dict) or d.get('error') for d in data): raise DataError('unexpected_response')
    retrieved=time.time()
    with LOCK:
        if len(CACHE)>=64: CACHE.pop(next(iter(CACHE)))
        CACHE[key]=(retrieved,data)
    return data,retrieved,False

def assess_one(data, point):
    label,lat,lon,a,b=point
    result={'label':label,'requested_grid':[lat,lon],'start_jst':jst(a),'end_jst':jst(b),'status':'HOLD','reasons':[],'hours':[]}
    reasons=result['reasons']
    try:
        # Open-Meteo returns model grid coordinates, not necessarily exact requested coords.
        if not number(data.get('latitude'),-90,90) or not number(data.get('longitude'),-180,180): raise DataError('missing_grid_coordinates')
        result['model_grid']=[data['latitude'],data['longitude']]
        distance=grid_distance_km(lat,lon,*result['model_grid'])
        result['model_grid_distance_km']=round(distance,3)
        if distance>MAX_GRID_DISTANCE_KM: raise DataError('grid_mismatch')
        if data.get('utc_offset_seconds')!=0: raise DataError('unexpected_timezone')
        h=data['hourly']; units=data['hourly_units']; ts=h['time']
        if units.get('precipitation_probability')!='%' or units.get('precipitation')!='mm' or units.get('weather_code')!='wmo code': raise DataError('unexpected_units')
        if not isinstance(ts,list) or len(ts)>200 or any(type(t) is not int or t%3600!=0 for t in ts) or any(y-x!=3600 for x,y in zip(ts,ts[1:])): raise DataError('invalid_hourly_timeline')
        if any(not isinstance(h.get(f),list) or len(h[f])!=len(ts) for f in FIELDS): raise DataError('invalid_field_lengths')
        # Precipitation values refer to the preceding hour. Include the floor boundary
        # conservatively for instantaneous WMO code and recent road-wetting potential.
        start=int(math.floor(a/3600)*3600); end=int(math.ceil(b/3600)*3600)
        required=list(range(start,end+1,3600)); index={t:i for i,t in enumerate(ts)}
        wet=False; hold=False
        for t in required:
            if t not in index:
                hold=True; reasons.append('missing_hour:'+jst(t)); continue
            i=index[t]; prob,mm,code=(h[f][i] for f in FIELDS)
            result['hours'].append({'time_jst':jst(t),'probability_percent':prob if number(prob,0,100) else None,'precipitation_mm_previous_hour':mm if number(mm,0,1000) else None,'weather_code':code if type(code) is int and code in WET|DRY|FOG else None})
            # A known danger overrides missing values in the same or another hour.
            if number(prob,0,100) and prob>40: wet=True; reasons.append('probability_over_40:'+jst(t))
            elif number(prob,0,100) and prob>0: hold=True; reasons.append('nonzero_probability:'+jst(t))
            if number(mm,0,1000) and mm>0: wet=True; reasons.append('precipitation_positive:'+jst(t))
            if type(code) is int and code in WET: wet=True; reasons.append('rain_snow_thunder_code:'+jst(t))
            if not number(prob,0,100) or not number(mm,0,1000) or type(code) is not int or code not in WET|DRY|FOG: hold=True; reasons.append('invalid_or_missing_value:'+jst(t))
            elif code in FOG: hold=True; reasons.append('fog:'+jst(t))
        result['status']='AVOID' if wet else 'HOLD' if hold else 'NO_RAIN_SIGNAL'
    except (KeyError,TypeError,AttributeError,DataError) as e:
        reasons.append(str(e) if isinstance(e,DataError) else 'invalid_forecast_schema')
    return result

def assess_route(points, *, now=None, fetcher=fetch):
    now=time.time() if now is None else now
    base={'version':VERSION,'source':'Open-Meteo Forecast API (CC BY 4.0; non-commercial free tier)','source_url':SOURCE,'radar_checked':False,'road_surface_checked':False,'model_run_time':None,'model_run_time_verified':False,'forecast_quality':'model_only','max_grid_distance_km':MAX_GRID_DISTANCE_KM,'recommendation':'TRAIN_OR_VERIFY','disclaimer':'予報モデルのみ。レーダー・路面・気象警報を別途確認。NO_RAIN_SIGNALは走行許可ではない。'}
    try: validated=validate_points(points,now)
    except (ValueError,TypeError,OverflowError) as e: return dict(base,status='HOLD',error=str(e),points=[])
    coords=list(dict.fromkeys((p[1],p[2]) for p in validated))
    base['yahoo_radar_links'] = [yahoo_radar_link(lat, lon) for lat, lon in coords]
    try:
        data,retrieved,cached=fetcher(coords)
        if len(data)!=len(coords): raise DataError('unexpected_response_count')
        if not number(retrieved,now-600,now+60): raise DataError('stale_or_invalid_retrieval_time')
        lookup=dict(zip(coords,data))
        rows=[assess_one(lookup[(p[1],p[2])],p) for p in validated]
    except (DataError,TypeError,ValueError,KeyError) as e: return dict(base,status='HOLD',error=str(e),points=[])
    overall='AVOID' if any(p['status']=='AVOID' for p in rows) else 'HOLD' if any(p['status']=='HOLD' for p in rows) else 'NO_RAIN_SIGNAL'
    return dict(base,status=overall,retrieved_at_jst=jst(retrieved),cache_used=cached,points=rows,recommendation='TRAIN' if overall=='AVOID' else 'TRAIN_OR_VERIFY')
