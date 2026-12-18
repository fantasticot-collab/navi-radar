from contextlib import redirect_stdout
from io import StringIO, BytesIO
from unittest.mock import patch
import json
from pathlib import Path
import unittest
from test_jma_forecast import NOW, fixture
from test_four_point_demo import Mobile as _Base
LINE = _Base.line
del _Base
T = int(NOW.timestamp()//3600)*3600
KEY = 'fake-DEMO-only'
CODE = ''.join(json.loads(Path(__file__).with_name('FourPointV2.ipynb').read_text())['cells'][1]['source'])


class Repeat(unittest.TestCase):
    def open(self, req, timeout):
        url=req.full_url
        self.assertNotIn(KEY,url)
        if url.startswith('https://weather.googleapis.com/'):
            self.assertEqual(req.get_header('X-goog-api-key'),KEY)
            data=dict(forecastHours=[dict(interval=dict(startTime=self.ns['jst'](T+i*3600),
                endTime=self.ns['jst'](T+(i+1)*3600)),precipitation=dict(probability=dict(percent=30),
                qpf=dict(quantity=0,unit='MILLIMETERS'))) for i in range(6)])
        else:
            self.assertIsNone(req.get_header('X-goog-api-key'))
            if url.startswith('https://api.open-meteo.com/'):
                data=dict(utc_offset_seconds=0,hourly_units=dict(precipitation_probability='%',precipitation='mm'),
                    hourly=dict(time=[T+i*3600 for i in range(7)],precipitation_probability=[10]*7,precipitation=[0]*7))
            else:
                self.assertTrue(url.startswith('https://www.jma.go.jp/'))
                data=fixture(code='270000' if '270000' in url else '280010')
        return BytesIO(json.dumps(data).encode())

    def test_repeat_in_same_namespace(self):
        self.ns={}
        out=StringIO()
        with patch('time.time',return_value=NOW.timestamp()),patch('urllib.request.build_opener') as op, patch(
                'getpass.getpass',side_effect=[LINE,KEY,'bad',LINE.replace(',','，'),KEY]),redirect_stdout(out):
            op.return_value.open.side_effect=self.open
            for _ in range(2):
                exec(CODE,self.ns)
            self.assertEqual(op.return_value.open.call_count,20,out.getvalue())
        self.assertEqual(out.getvalue().count('24/24'),4,out.getvalue())
        self.assertEqual(out.getvalue().count('2/2区域'),2)
        self.assertNotIn(KEY,out.getvalue())
        self.assertNotIn('key', self.ns)

    def test_input_stop(self):
        with patch('urllib.request.build_opener') as op, patch('getpass.getpass',return_value=''),redirect_stdout(StringIO()):
            exec(CODE,{})
            op.assert_not_called()
