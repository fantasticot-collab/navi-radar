from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import google_weather_trial as demo
from test_google_weather_trial import sample, T


class Mobile(unittest.TestCase):
    line = 'A,34.6,135.5,O B,34.7,135.5,O C,34.8,135.1,S D,34.9,135.1,S'

    def setUp(self):
        book = json.loads(Path(__file__).with_name('FourPointDemo.ipynb').read_text())
        self.assertEqual(book['cells'][1]['outputs'], [])
        self.ns = {}
        exec(''.join(book['cells'][1]['source']).rsplit('check()', 1)[0], self.ns)
        self.labels, points = self.ns['locations'](self.line)
        def fake(req, size):
            return json.dumps({'forecastHours':sample()})
        self.rows = demo.trial(points, 'fake', read=fake, clock=lambda:T)[1]

    def test_mobile(self):
        other = dict(status='OK', units={'precipitation_probability':'%', 'precipitation':'mm'},
                     hours=[dict(time_jst=demo.radar.jst(T+3600*i), precipitation_probability=3,
                                 precipitation=1) for i in range(1,7)])
        out = StringIO()
        region = dict(current_period_covered=True,precipitation_probability=[
            dict(start_jst=demo.radar.jst(T), end_jst=demo.radar.jst(T+21600), probability_percent=5)])
        with patch.object(demo.obs,'hourly',return_value=other) as meteo, patch.object(
                demo.jma_forecast,'forecast',return_value=region) as jma, redirect_stdout(out):
            self.ns['mobile'](demo,self.labels,self.rows)
        self.assertEqual((meteo.call_count,jma.call_count),(4,2))
        self.assertEqual(out.getvalue().count('24/24'),2)
        self.assertIn('2/2区域',out.getvalue())

    def test_missing(self):
        out = StringIO()
        with patch.object(demo.obs,'hourly',return_value={}), patch.object(
                demo.jma_forecast,'forecast',return_value={}), redirect_stdout(out):
            self.ns['mobile'](demo,self.labels,self.rows)
        self.assertIn('0/24',out.getvalue())
        self.assertIn('0/2区域',out.getvalue())

    def test_input(self):
        for bad in ('',self.line.replace('34.7','34.6'),self.line.replace('34.6','nan'),
                    self.line.replace('A','B')):
            with self.assertRaises(ValueError):
                self.ns['locations'](bad)

    def test_time_change(self):
        self.rows[-1][3][0] = ('other', 10, 0)
        with patch.object(demo.obs,'hourly') as loader, redirect_stdout(StringIO()):
            self.ns['mobile'](demo,self.labels,self.rows)
            loader.assert_not_called()
