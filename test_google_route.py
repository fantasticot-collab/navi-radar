import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import google_route as g
import radar

T = 1800000000
KEY = 'fake-key-for-test'


def point(i=0, a=900, b=3600):
    return dict(latitude=34.68+i/100, longitude=135.5, start=radar.jst(T+a),
                end=radar.jst(T+b), label='private')


def hour(i=0, p=0, mm=0, code='CLEAR'):
    return dict(interval=dict(startTime=radar.jst(T+i*3600),endTime=radar.jst(T+(i+1)*3600)),
                precipitation=dict(probability=dict(percent=p),qpf=dict(quantity=mm,unit='MILLIMETERS')),
                weatherCondition=dict(type=code))


class GoogleRoute(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for ctx in (patch.dict(os.environ,dict(RADAR_ROUTE_PROVIDER='google',
                    RADAR_GOOGLE_BUDGET_DB=self.tmp.name+'/budget', GOOGLE_WEATHER_API_KEY=KEY,
                    RADAR_BASE_URL='https://app.example', OAUTH_ISSUER='https://auth.example',
                    OAUTH_AUDIENCE='https://app.example/mcp', ALLOWED_USER_ID='test'),clear=True),
                    patch.object(radar,'REQUESTS',[]), patch('time.time',return_value=T+60)):
            ctx.start()
            self.addCleanup(ctx.stop)
        import server
        self.server=server
        ctx=patch.object(radar,'read_public',side_effect=self.reply)
        self.read=ctx.start()
        self.addCleanup(ctx.stop)

    def reply(self,req,size):
        url=urlsplit(req.full_url)
        self.assertEqual(url.scheme+'://'+url.netloc+url.path,g.URL)
        self.assertNotIn(KEY,req.full_url)
        self.assertNotIn('private',req.full_url)
        self.assertEqual(req.get_header('X-goog-api-key'),KEY)
        query=parse_qs(url.query)
        n=int(query['hours'][0])
        i=int(query.get('pageToken',['0'])[0])
        page={'forecastHours':[hour(t) for t in range(i,min(i+24,n))]}
        if i+24<n:
            page['nextPageToken']=str(i+24)
        return json.dumps(page).encode()

    def test_mcp(self):
        async def call():
            return await self.server.mcp.call_tool('radar_assess_route',{'points':[point(i) for i in range(4)]})
        output=asyncio.run(call())
        self.assertIn('NO_RAIN_SIGNAL',str(output))
        self.assertIn('ウェザーニューズ',str(output))
        self.assertNotIn(KEY,str(output))
        self.assertEqual(self.read.call_count,4)
        self.assertEqual(self.server.radar_status()['route_config']['provider'],'google')
        self.assertEqual(self.read.call_count,4)

    def test_default(self):
        del os.environ['RADAR_ROUTE_PROVIDER']
        with patch.object(self.server,'assess_route',return_value={'old':True}):
            self.assertEqual(self.server.radar_assess_route([]),{'old':True})
        self.read.assert_not_called()

    def test_config(self):
        os.environ['GOOGLE_WEATHER_DEMO_KEY']=KEY
        self.assertEqual(g.assess([point()])['status'],'HOLD')
        del os.environ['GOOGLE_WEATHER_API_KEY']
        self.assertEqual(g.assess([point()])['status'],'HOLD')
        self.read.assert_not_called()

    def test_invalid(self):
        for p in ([],[point()]*9,[dict(point(),latitude=90)], [point(a=100,b=30000)]):
            self.assertEqual(g.assess(p)['status'],'HOLD')
        self.read.assert_not_called()

    def test_dedup_and_boundary(self):
        out=g.assess([point(),point(a=3600,b=3600)])
        self.assertEqual(self.read.call_count,1)
        self.assertEqual([p['hours'][0]['start_jst'] for p in out['points']],[radar.jst(T),radar.jst(T+3600)])

    def test_pages(self):
        r=g.assess([point(a=48*3600,b=48*3600+60)])
        self.assertEqual(r['status'],'NO_RAIN_SIGNAL')
        self.assertEqual(self.read.call_count,3)

    def test_threshold(self):
        for p,mm,code,expected in [(0,0,'CLEAR','NO_RAIN_SIGNAL'),(10,0,'CLEAR','HOLD'),
                (40,0,'CLOUDY','HOLD'),(41,0,'CLEAR','AVOID'),(0,0,'HEAVY_THUNDERSTORM','AVOID'),
                (None,0.1,'CLEAR','AVOID'),(0,0,'FOG','HOLD'),(0,0,None,'HOLD'),(False,0,'CLEAR','HOLD')]:
            self.assertEqual(g.assess_hour(hour(0,p,mm,code),T)['status'],expected)
        self.assertEqual(g.assess_hour(dict(hour(),thunderstormProbability=None),T)['status'],'HOLD')

    def test_fail_closed(self):
        self.read.side_effect=radar.DataError('http_error:429')
        with patch.object(self.server,'assess_route') as old:
            r=self.server.radar_assess_route([point(),point(1)])
            self.assertEqual((r['status'],r['error'],self.read.call_count),('HOLD','http_error:429',1))
            old.assert_not_called()

    def test_partial(self):
        self.read.side_effect=[json.dumps({'forecastHours':[hour(p=90)]}),ValueError(KEY)]
        r=g.assess([point(),point(1)])
        self.assertNotIn(KEY,str(r))
        self.assertEqual(r['status'],'AVOID')
        self.assertEqual(r['points'][1]['status'],'HOLD')

    def test_timeline(self):
        self.read.side_effect=None
        for rows in ([],[hour(1)], [hour(0),hour(1)]):
            self.read.return_value=json.dumps(dict(forecastHours=rows))
            self.assertEqual(g.assess([point()])['status'],'HOLD')

    def test_budget(self):
        g.reserve(29,T)
        self.assertEqual(g.assess([point(),point(1)])['error'],'google_budget_exceeded')
        self.read.assert_not_called()
        g.reserve(30,T+86400)

    def test_bad_db(self):
        os.environ['RADAR_GOOGLE_BUDGET_DB']=self.tmp.name
        self.assertEqual(g.assess([point()])['error'],'budget_unavailable')
        self.read.assert_not_called()
