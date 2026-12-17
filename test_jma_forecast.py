import json
import unittest
from datetime import datetime, timedelta
from jma_forecast import forecast, parse_short_term, latest_expected, JST, URLS

NOW=datetime(2026,12,17,18,45,tzinfo=JST)
def fixture(report='2026-12-17T17:00:00+09:00',code='270000'):
    return [{'publishingOffice':'Test','reportDatetime':report,'timeSeries':[
        {'timeDefines':['2026-12-17T17:00:00+09:00','2026-12-18T00:00:00+09:00'],'areas':[{'area':{'code':code},'weathers':['晴れ','くもり']}]},
        {'timeDefines':['2026-12-17T18:00:00+09:00','2026-12-18T00:00:00+09:00'],'areas':[{'area':{'code':code},'pops':['0','10']}]}
    ]},{'reportDatetime':report,'timeSeries':[]}]

def run(data, area='osaka', now=NOW, fetched=None):
    def fetch(url,params,ttl):
        assert url in URLS and params is None and ttl==60
        return json.dumps(data).encode(),now.timestamp() if fetched is None else fetched,False
    return forecast(area,fetch,clock=now.timestamp)

class JMATests(unittest.TestCase):
    def test_valid(self):
        r=run(fixture())
        self.assertEqual(r['status'],'OK')
        self.assertEqual(r['precipitation_probability'][1]['probability_percent'],10)
        self.assertEqual(r['probability_interval_hours'],6)
        self.assertFalse(r['hourly_forecast'])
        self.assertFalse(r['travel_safety_assessed'])
    def test_stale_report(self):
        self.assertEqual(run(fixture('2026-12-17T11:00:00+09:00'))['error'],'stale_or_future_report')
    def test_future(self):
        self.assertEqual(run(fixture('2026-12-17T19:00:00+09:00'))['status'],'UNAVAILABLE')
    def test_grace(self):
        now=NOW.replace(hour=17,minute=15)
        self.assertEqual(latest_expected(now).hour,11)
        self.assertEqual(run(fixture('2026-12-17T11:00:00+09:00'),now=now)['status'],'OK')
    def test_overnight(self):
        now=NOW.replace(hour=4,minute=59)+timedelta(days=1)
        self.assertEqual(latest_expected(now),NOW.replace(hour=17,minute=0))
        self.assertEqual(run(fixture(),now=now)['status'],'OK')
    def test_stale_retrieval(self):
        self.assertEqual(run(fixture(),fetched=NOW.timestamp()-121)['error'],'stale_or_invalid_retrieval_time')
    def test_hyogo(self):
        self.assertEqual(run(fixture(code='280010'),'hyogo_south')['area_code'],'280010')
        self.assertEqual(run(fixture(code='280020'),'hyogo_north')['area_code'],'280020')
    def test_wrong_area(self):
        self.assertEqual(run(fixture(code='280020'),'hyogo_south')['status'],'UNAVAILABLE')
    def test_invalid_area_never_fetches(self):
        self.assertEqual(forecast('https://example.org',lambda *a:self.fail('fetch'))['status'],'INVALID_INPUT')
    def test_blank_probability(self):
        d=fixture(); d[0]['timeSeries'][1]['areas'][0]['pops'][0]=''
        self.assertEqual(run(d)['status'],'UNAVAILABLE')
    def test_daily_not_hourly(self):
        d=fixture(); d[0]['timeSeries'][1]['timeDefines'][1]='2026-12-19T00:00:00+09:00'
        self.assertEqual(run(d)['error'],'invalid_six_hour_timeline')
    def test_no_current_period(self):
        r=run(fixture(),now=NOW.replace(hour=17,minute=15))
        self.assertFalse(r['current_period_covered'])
    def test_bad_json(self):
        r=forecast('osaka',lambda *a:(b'html',NOW.timestamp(),False),clock=NOW.timestamp)
        self.assertEqual(r['status'],'UNAVAILABLE')
