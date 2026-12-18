import json
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO, BytesIO
from unittest.mock import patch
from test_four_v2 import LINE, KEY, T
from urllib.error import HTTPError

CODE = ''.join(json.loads(Path(__file__).with_name('GoogleOnly.ipynb').read_text())['cells'][1]['source'])


class GoogleOnly(unittest.TestCase):
    def setUp(self):
        self.ns = {}
        exec(CODE.rsplit('check()',1)[0], self.ns)

    def test_thresholds(self):
        for p, q, cond, thunder, expected in [
                (0,0,'CLEAR',0,'NO_RAIN_SIGNAL'), (1,0,'CLEAR',0,'HOLD'),
                (40,0,'CLOUDY',0,'HOLD'), (41,0,'CLOUDY',0,'AVOID'),
                (0,0.1,'CLEAR',0,'AVOID'), (0,0,'LIGHT_RAIN',0,'AVOID'),
                (0,0,None,0,'HOLD'), (0,0,'FOG',0,'HOLD'),
                (0,0,'CLEAR',None,'HOLD'), (0,0,'CLEAR',10,'HOLD')]:
            self.assertEqual(self.ns['classify']((T,p,q,cond,thunder))[0],expected)

    def test_four_calls_only(self):
        urls = []
        def reply(req, timeout):
            urls.append(req.full_url)
            self.assertTrue(req.full_url.startswith('https://weather.googleapis.com/v1/forecast/hours:lookup?'))
            self.assertNotIn(KEY,req.full_url)
            self.assertEqual(req.get_header('X-goog-api-key'),KEY)
            data = []
            for i in range(6):
                pct = 50 if len(urls)==4 and i==5 else [10,10,40,40,40,40][i]
                data.append(dict(interval=dict(startTime=self.ns['jst'](T+i*3600),
                    endTime=self.ns['jst'](T+(i+1)*3600)),precipitation=dict(probability=dict(percent=pct),
                    qpf=dict(quantity=0,unit='MILLIMETERS')),weatherCondition=dict(type='CLEAR'),
                    ))
            return BytesIO(json.dumps(dict(forecastHours=data)).encode())
        out=StringIO()
        with patch('time.time',return_value=T),patch('urllib.request.build_opener') as op,patch(
                'getpass.getpass',side_effect=[LINE,KEY]),redirect_stdout(out):
            op.return_value.open.side_effect=reply
            exec(CODE,self.ns)
        self.assertEqual(len(urls),4)
        self.assertEqual(len(set(urls)),4)
        self.assertIn('24/24',out.getvalue())
        self.assertEqual(out.getvalue().count('日本では雷雨確率は提供されていません'),1)
        self.assertNotIn('雷欠測',out.getvalue())
        self.assertIn('D 50% 0mm 回避',out.getvalue())
        self.assertIn('A 40% 0mm 保留',out.getvalue())
        self.assertNotIn(KEY,out.getvalue())

    def test_stop(self):
        for failure in (HTTPError('url',429,KEY,{},None), TimeoutError()):
            out=StringIO()
            with patch('urllib.request.build_opener') as op,patch('getpass.getpass', side_effect=[LINE,KEY]),redirect_stdout(out):
                op.return_value.open.side_effect=failure
                exec(CODE,self.ns)
                self.assertEqual(op.return_value.open.call_count,1)
            self.assertNotIn(KEY,out.getvalue())
            self.assertIn('保留',out.getvalue())
            self.assertNotIn('24/24',out.getvalue())

    def test_japan_omitted_thunder(self):
        omitted = self.ns['JP_NOT_PROVIDED']
        for p,mm,c,expected in [(0,0,'CLEAR','NO_RAIN_SIGNAL'),(10,0,'CLEAR','HOLD'),
                                (40,0,'CLEAR','HOLD'), (41,0,'CLEAR','AVOID'),
                                (0,0,'HEAVY_THUNDERSTORM','AVOID'),(0,0,'FOG','HOLD'),
                                (0,1,'CLOUDY','AVOID'),(0,0,None,'HOLD')]:
            self.assertEqual(self.ns['classify']((T,p,mm,c,omitted))[0], expected)
