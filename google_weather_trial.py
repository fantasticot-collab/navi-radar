"""Manual, private Japan-only Weather API demo. Never imported by the MCP server."""
import getpass
import os
import json
import sys
import time
import warnings
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request

import jma_forecast
import observations as obs
import radar

ENDPOINT = 'https://weather.googleapis.com/v1/forecast/hours:lookup'
HOURS = 6
CREDIT = 'Google Maps | 気象データ提供：株式会社ウェザーニューズ https://jp.weathernews.com/'


def parse(raw, now):
    data = json.loads(raw)
    rows = data['forecastHours']
    if not isinstance(rows, list) or len(rows) != HOURS or data.get('nextPageToken'):
        raise ValueError('incomplete')
    start = int(now // 3600) * 3600
    output = []
    for i, item in enumerate(rows):
        expected = start + i * 3600
        for field, ts in [('startTime', expected), ('endTime', expected + 3600)]:
            dt = datetime.fromisoformat(item['interval'][field].replace('Z', '+00:00'))
            if dt.tzinfo is None or dt.timestamp() != ts:
                raise ValueError('timeline')
        rain = item['precipitation']
        pct = rain['probability']['percent']
        mm = rain['qpf']['quantity']
        if (not radar.number(pct, 0, 100) or not radar.number(mm, 0, 10000)
                or rain['qpf']['unit'] != 'MILLIMETERS'):
            raise ValueError('precipitation')
        output.append((radar.jst(expected), pct, mm))
    return output


def trial(points, key, *, read=radar.read_public, clock=time.time):
    """Validate entire batch first. Stop on first failure, never retry or echo errors."""
    if not key or not key.isascii() or not key.replace('-', '').replace('_', '').isalnum():
        return 'INVALID_KEY', []
    if not 1 <= len(points) <= 4:
        return 'INVALID_INPUT', []
    checked = []
    for lat, lon, area in points:
        if not (radar.number(lat, 34, 36) and radar.number(lon, 134, 136)
                and area in jma_forecast.AREAS):
            return 'INVALID_INPUT', []
        checked.append((round(lat, 2), round(lon, 2), area))
    results = []
    seen = {}
    for lat, lon, area in checked:
        if (lat, lon) not in seen:
            query = urlencode({'location.latitude': lat, 'location.longitude': lon,
                               'hours': HOURS, 'pageSize': HOURS, 'unitsSystem': 'METRIC'})
            req = Request(ENDPOINT + '?' + query, headers={'X-Goog-Api-Key': key})
            try:
                raw = read(req, radar.MAX_BODY)
                seen[lat, lon] = parse(raw, clock())
            except radar.DataError as exc:
                code = str(exc)
                safe = {'http_error:400', 'http_error:401', 'http_error:403',
                        'http_error:429', 'upstream_timeout', 'unexpected_redirect'}
                return (code if code in safe else 'NETWORK_ERROR'), []
            except Exception:
                return 'INVALID_OR_INCOMPLETE_RESPONSE', []
        results.append((lat, lon, area, seen[lat, lon]))
    return 'OK', results


def show(results):
    regions = {}
    for i, (lat, lon, area, hours) in enumerate(results, 1):
        other = obs.hourly('weather', lat, lon, HOURS + 1)
        by_end = {r['time_jst']: r for r in other.get('hours', [])}
        print(f'地点 {i} | {CREDIT}')
        print('開始 JST | Google Maps 降水確率 / 量 | Open-Meteo 同一区間の確率 / 量')
        for start, prob, mm in hours:
            # Open-Meteo precipitation fields refer to the preceding hour.
            end = radar.jst(datetime.fromisoformat(start).timestamp() + 3600)
            row = by_end.get(end, {})
            p, q = row.get('precipitation_probability'), row.get('precipitation')
            units = other.get('units', {})
            valid = (units.get('precipitation_probability') == '%' and units.get('precipitation') == 'mm'
                     and radar.number(p, 0, 100) and radar.number(q, 0, 10000))
            comparison = f'{p}% / {q}mm' if valid else '未確認'
            print(f'{start} | {prob}% / {mm}mm | {comparison}')
        if area not in regions:
            regions[area] = jma_forecast.forecast(area, obs.retrieve)
        print('気象庁', area, '広域6時間降水確率（地点別・毎時ではありません）')
        periods = regions[area].get('precipitation_probability', [])
        if not periods:
            print('未確認')
        for row in periods[:2]:
            print(row['start_jst'], row['end_jst'], row['probability_percent'], '%')
    print('確率の定義は提供元で異なります。試験用。雨雲・路面・警報は未確認。')


DEMO_ENV = 'GOOGLE_WEATHER_DEMO_KEY'


def run_once(points, *, use_env=False):
    """Never accept a key on the command line or fall back to a production key."""
    if use_env:
        key = os.environ.pop(DEMO_ENV, '').strip()
        if not key:
            return 'MISSING_DEMO_KEY', []
    else:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            key = getpass.getpass('Google Maps デモキー（非表示）: ').strip()
    try:
        return trial(points, key)
    finally:
        del key


def main():
    if sys.argv[1:] not in ([], ['--demo-env']):
        sys.exit('オプションは --demo-env のみ。キーを引数に指定しないでください。')
    use_env = bool(sys.argv[1:])
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit('対話端末でのみ実行可能')
    print('試験専用。大阪・兵庫の公開地点のみ。GoogleとOpen-Meteoに概略座標、気象庁に府県コードを送信。')
    print('緯度 経度 区域(osaka/hyogo_south/hyogo_north)を1行ずつ入力。最大4地点、空行で終了。')
    points = []
    try:
        for _ in range(4):
            line = input('地点: ').strip()
            if not line:
                break
            lat, lon, area = line.split()
            points.append((float(lat), float(lon), area))
        if not points:
            return
        status, results = run_once(points, use_env=use_env)
    except (ValueError, EOFError, getpass.GetPassWarning, KeyboardInterrupt):
        sys.exit('入力中止')
    if status != 'OK':
        sys.exit('試験停止: ' + status)
    show(results)


if __name__ == '__main__':
    main()
