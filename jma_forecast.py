"""Regional JMA short-term forecasts. No hourly interpolation or ride clearance."""
import json
import time
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
AREAS = {
    'osaka': ('270000', '270000', '大阪府'),
    'hyogo_south': ('280000', '280010', '兵庫県南部'),
    'hyogo_north': ('280000', '280020', '兵庫県北部'),
}
PREFIX = 'https://www.jma.go.jp/bosai/forecast/data/forecast/'
URLS = frozenset(PREFIX + office + '.json' for office, _, _ in AREAS.values())

class ForecastError(ValueError):
    pass

def parse_time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ForecastError('invalid_timestamp')
    try:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() != timedelta(hours=9):
            raise ForecastError('invalid_timezone')
        return dt
    except (ValueError, TypeError):
        raise ForecastError('invalid_timestamp') from None

def latest_expected(now):
    # Allow 30 minutes for routine publication, not an official SLA.
    threshold = now - timedelta(minutes=30)
    day = threshold.replace(hour=0, minute=0, second=0, microsecond=0)
    slots = [day - timedelta(hours=7)] + [day + timedelta(hours=h) for h in (5, 11, 17)]
    return max(t for t in slots if t <= threshold)

def parse_short_term(payload, area, now):
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        raise ForecastError('invalid_forecast_schema')
    report = payload[0]
    issued = parse_time(report.get('reportDatetime'))
    if issued < latest_expected(now) or issued > now + timedelta(minutes=2):
        raise ForecastError('stale_or_future_report')
    if not isinstance(report.get('publishingOffice'), str) or not report['publishingOffice']:
        raise ForecastError('invalid_office')
    _, code, label = AREAS[area]
    series = report.get('timeSeries')
    if not isinstance(series, list) or not 1 <= len(series) <= 10:
        raise ForecastError('invalid_forecast_schema')
    def select(field):
        matches = []
        for s in series:
            for row in s.get('areas', []):
                if row.get('area', {}).get('code') == code and field in row:
                    matches.append((s.get('timeDefines'), row[field]))
        if len(matches) != 1:
            raise ForecastError('missing_or_duplicate_' + field)
        stamps, vals = matches[0]
        if not isinstance(stamps, list) or not isinstance(vals, list) or not 1 <= len(stamps) == len(vals) <= 12:
            raise ForecastError('invalid_' + field + '_length')
        return [parse_time(t) for t in stamps], vals
    ts, vals = select('pops')
    if any(t.hour % 6 or t.minute or t.second or t.microsecond for t in ts) or any(b-a != timedelta(hours=6) for a,b in zip(ts,ts[1:])):
        raise ForecastError('invalid_six_hour_timeline')
    periods = []
    for t, v in zip(ts, vals):
        if t + timedelta(hours=6) <= now:
            continue
        if not isinstance(v, str) or v not in {str(n) for n in range(0,101,10)}:
            raise ForecastError('missing_or_invalid_probability')
        periods.append({'start_jst':t.isoformat(), 'end_jst':(t+timedelta(hours=6)).isoformat(), 'probability_percent':int(v)})
    if not periods:
        raise ForecastError('no_current_or_future_periods')
    wt, wv = select('weathers')
    if any(b<=a for a,b in zip(wt,wt[1:])) or any(not isinstance(v,str) or not v.strip() or len(v)>500 for v in wv):
        raise ForecastError('invalid_weather_text')
    return {'area':label,'area_code':code,'publishing_office':report['publishingOffice'],
            'issued_at_jst':issued.isoformat(),'probability_interval_hours':6,
            'precipitation_probability':periods,
            'current_period_covered':parse_time(periods[0]['start_jst'])<=now,
            'weather_text':[{'start_jst':t.isoformat(),'text':v} for t,v in zip(wt,wv)],
            'hourly_forecast':False,'radar_checked':False,'warnings_checked':False,
            'travel_safety_assessed':False}

def forecast(area, fetcher, *, clock=time.time):
    if not isinstance(area,str) or area not in AREAS:
        return {'status':'INVALID_INPUT','available_areas':list(AREAS)}
    url=PREFIX+AREAS[area][0]+'.json'
    try:
        raw, fetched, cached=fetcher(url,None,60)
        now=clock()
        if not isinstance(fetched,(int,float)) or isinstance(fetched,bool) or not now-120<=fetched<=now+60:
            raise ForecastError('stale_or_invalid_retrieval_time')
        data=parse_short_term(json.loads(raw),area,datetime.fromtimestamp(now,JST))
        return {'status':'OK','source':'気象庁','source_url':url,'retrieved_at_jst':datetime.fromtimestamp(fetched,JST).isoformat(),'cache_used':cached,**data,
                'notice':'府県予報区の6時間降水確率。1mm以上の降水に関する確率であり、0%も降雨なしを保証しない。地点別・毎時予報や雨雲・警報の確認ではない。'}
    except ForecastError as e:
        reason=str(e)
    except Exception as e:
        # Transport errors are sanitized by the shared fetcher. Do not echo arbitrary text.
        candidate=str(e)
        reason=candidate if type(e).__name__=='DataError' and (candidate in ('upstream_timeout','local_rate_limit','unexpected_redirect','response_too_large','unapproved_endpoint') or candidate.startswith('http_error:') and candidate[11:].isdigit()) else type(e).__name__
    return {'status':'UNAVAILABLE','source_url':url,'error':reason,'travel_safety_assessed':False,'notice':'取得・鮮度・形式の確認不能。雨なしとは判定しない。'}
