"""Google Maps hourly precipitation for Japan commute assessment only."""
import json
import math
import os
import sqlite3
import time
from contextlib import closing
from urllib.parse import urlencode
from urllib.request import Request

import radar

URL = 'https://weather.googleapis.com/v1/forecast/hours:lookup'
CREDIT = 'Google Maps | 気象データ提供：株式会社ウェザーニューズ https://jp.weathernews.com/'
DAILY = 30
DRY = {'CLEAR', 'MOSTLY_CLEAR', 'PARTLY_CLOUDY', 'MOSTLY_CLOUDY', 'CLOUDY'}
WET = {'RAIN', 'DRIZZLE', 'SHOWERS', 'SNOW', 'SNOWSTORM', 'SLEET',
       'THUNDERSTORM', 'THUNDERSTORMS', 'THUNDER', 'HAIL', 'FLURRIES'}


def mode():
    return os.getenv('RADAR_ROUTE_PROVIDER', 'open-meteo').strip().lower()


def config():
    provider = mode()
    ready = bool(os.getenv('GOOGLE_WEATHER_API_KEY', '').strip())
    return {'provider': provider if provider in ('google', 'open-meteo') else 'invalid',
            'google_key_present': ready, 'google_calls_per_24h': DAILY,
            'budget_scope': 'local SQLite; lost on ephemeral disk replacement',
            'automatic_fallback': False, 'standard_key_required': True}


def reserve(n, now):
    # Only timestamps and call counts. Count failed and unused reservations too.
    path = os.environ.get('RADAR_GOOGLE_BUDGET_DB', 'radar-google-budget.sqlite3')
    if not path or path == ':memory:':
        raise radar.DataError('budget_unavailable')
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS calls (ts REAL, n INTEGER)')
        db.execute('DELETE FROM calls WHERE ts <= ?', (now-86400,))
        used = db.execute('SELECT COALESCE(SUM(n), 0) FROM calls').fetchone()[0]
        if used + n > DAILY:
            raise radar.DataError('google_budget_exceeded')
        with radar.LOCK:
            radar.reserve(n, now)
        db.execute('INSERT INTO calls VALUES (?,?)', (now, n))


def fetch(coord, hours, start, key):
    params = {'location.latitude': coord[0], 'location.longitude': coord[1],
              'hours': hours, 'pageSize': min(hours, 24), 'unitsSystem': 'METRIC'}
    output = {}
    for offset in range(0, hours, 24):
        req = Request(URL+'?'+urlencode(params), headers={'X-Goog-Api-Key': key})
        payload = json.loads(radar.read_public(req, radar.MAX_BODY))
        rows = payload['forecastHours']
        if not isinstance(rows, list) or len(rows) != min(hours-offset, 24):
            raise radar.DataError('incomplete_page')
        for i, row in enumerate(rows):
            t = start + (offset+i)*3600
            span = row['interval']
            if radar.stamp(span['startTime']) != t or radar.stamp(span['endTime']) != t+3600:
                raise radar.DataError('invalid_timeline')
            output[t] = row
        token = payload.get('nextPageToken')
        if offset+24 < hours:
            if not isinstance(token, str) or not 1 <= len(token) <= 4096 or token == params.get('pageToken'):
                raise radar.DataError('invalid_pagination')
            params['pageToken'] = token
        elif token:
            raise radar.DataError('unexpected_page')
    return output


def obj(x):
    return x if isinstance(x, dict) else {}


def assess_hour(row, t):
    rain = obj(row.get('precipitation'))
    p = obj(rain.get('probability')).get('percent')
    q = obj(rain.get('qpf'))
    mm = q.get('quantity') if q.get('unit') == 'MILLIMETERS' else None
    cond = obj(row.get('weatherCondition')).get('type')
    reasons = []
    if not radar.number(p, 0, 100):
        p = None
        reasons.append('invalid_probability')
    elif p > 0:
        reasons.append('probability_over_40' if p > 40 else 'nonzero_probability')
    if not radar.number(mm, 0, 10000):
        mm = None
        reasons.append('invalid_amount')
    elif mm > 0:
        reasons.append('precipitation_positive')
    if isinstance(cond, str) and WET.intersection(cond.split('_')):
        reasons.append('rain_snow_thunder_code')
    elif not isinstance(cond, str) or cond not in DRY:
        reasons.append('check_weather_condition')
    # Omitted in Japan. Absence does not mean 0%.
    if 'thunderstormProbability' in row:
        chance = row['thunderstormProbability']
        if not radar.number(chance, 0, 100) or chance > 0:
            reasons.append('check_thunder')
    avoid = {'probability_over_40', 'precipitation_positive', 'rain_snow_thunder_code'}
    status = 'AVOID' if avoid.intersection(reasons) else 'HOLD' if reasons else 'NO_RAIN_SIGNAL'
    return {'start_jst': radar.jst(t), 'end_jst': radar.jst(t+3600),
            'probability_percent': p, 'precipitation_mm': mm, 'status': status, 'reasons': reasons}


def worst(rows):
    states = {r['status'] for r in rows}
    return 'AVOID' if 'AVOID' in states else 'HOLD' if 'HOLD' in states or not states else 'NO_RAIN_SIGNAL'


def assess(points):
    now = time.time()
    start = int(now//3600)*3600
    result = dict(version=radar.VERSION, source=CREDIT, source_url=URL, status='HOLD',
                  recommendation='TRAIN_OR_VERIFY', points=[], radar_checked=False,
                  road_surface_checked=False, warnings_checked=False, forecast_quality='model_only',
                  cache_used=False, disclaimer='日本では雷雨確率は提供されていません。雨雲・路面・警報は未確認。走行許可ではありません。')
    key = os.getenv('GOOGLE_WEATHER_API_KEY', '').strip()
    if mode() != 'google' or not key or key == os.getenv('GOOGLE_WEATHER_DEMO_KEY','').strip():
        return dict(result, error='google_not_configured')
    try:
        valid = radar.validate_points(points, now)
        windows = []
        needed = {}
        for label, lat, lon, a, b in valid:
            if not (34 <= lat <= 36 and 134 <= lon <= 136) or a < start:
                return dict(result, error='outside_trial_area_or_time')
            first = int(a//3600)*3600
            end = max(first+3600, math.ceil(b/3600)*3600)
            windows.append((label, (lat,lon), a, b, range(first,end,3600)))
            needed[lat,lon] = max(needed.get((lat,lon),0), (end-start)//3600)
    except (ValueError, TypeError, OverflowError, OSError):
        return dict(result,error='invalid_points')
    try:
        reserve(sum(math.ceil(n/24) for n in needed.values()), now)
    except radar.DataError as e:
        return dict(result,error=str(e))
    except Exception:
        return dict(result,error='budget_unavailable')
    data = {}
    failure = None
    for coord, hours in needed.items():
        try:
            data[coord] = fetch(coord, hours, start, key)
        except Exception as e:
            safe = {'http_error:400','http_error:401','http_error:403','http_error:429',
                    'upstream_timeout','unexpected_redirect','invalid_timeline','incomplete_page',
                    'invalid_pagination','unexpected_page'}
            failure = str(e) if isinstance(e, radar.DataError) and str(e) in safe else 'google_unavailable'
            result['error'] = failure
            break
    for label, coord, a, b, stamps in windows:
        hours = [assess_hour(data[coord][t], t) for t in stamps] if coord in data else []
        reasons = [r+':'+h['start_jst'] for h in hours for r in h['reasons']]
        result['points'].append(dict(label=label, requested_grid=list(coord), start_jst=radar.jst(a),
                                     end_jst=radar.jst(b), hours=hours, status=worst(hours),
                                     reasons=reasons if hours else ['not_verified']))
    result['status'] = worst(result['points'])
    if data:
        result['retrieved_at_jst'] = radar.jst(time.time())
    if result['status'] == 'AVOID':
        result['recommendation'] = 'TRAIN'
    return result
