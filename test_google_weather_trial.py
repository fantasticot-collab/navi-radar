import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import google_weather_trial as g
import radar

P = (34.69, 135.50, 'osaka')
T = 1800000000
K = 'TEST-ONLY_fake'


def sample():
    return [{'interval': {'startTime': radar.jst(T+i*3600), 'endTime': radar.jst(T+(i+1)*3600)},
             'precipitation': {'probability': {'percent': 15}, 'qpf': {'quantity': 0.2, 'unit': 'MILLIMETERS'}}}
            for i in range(6)]


def invoke(points, reader, key=K):
    return g.trial(points, key, read=reader, clock=lambda: T+10)


class Demo(unittest.TestCase):
    def test_four(self):
        reader = Mock(return_value=json.dumps({'forecastHours': sample()}))
        status, results = invoke([(34.6+i/100, 135.5, 'osaka') for i in range(4)], reader)
        self.assertEqual((status, len(results), reader.call_count), ('OK', 4, 4))
        self.assertEqual(results[0][-1][0], (radar.jst(T), 15, 0.2))
        for call in reader.call_args_list:
            req = call.args[0]
            self.assertEqual(req.full_url.split('?')[0], g.ENDPOINT)
            self.assertNotIn(K, req.full_url)
            self.assertEqual(req.get_header('X-goog-api-key'), K)
        self.assertNotIn(K, repr(results))

    def test_dedup(self):
        read = Mock(return_value=json.dumps({'forecastHours': sample()}))
        self.assertEqual(invoke([P, P], read)[0], 'OK')
        self.assertEqual(read.call_count, 1)

    def test_reject_before_network(self):
        read = Mock()
        for points in ([], [P]*5, [P, (99, 135, 'osaka')], [(34, 135, 'unknown')]):
            self.assertEqual(invoke(points, read)[0], 'INVALID_INPUT')
        for key in ('', 'bad\nkey'):
            self.assertEqual(invoke([P], read, key)[0], 'INVALID_KEY')
        read.assert_not_called()

    def test_error_no_retry_or_leak(self):
        for error in ('http_error:403', 'http_error:429', 'unexpected_redirect', 'upstream_timeout', K):
            read = Mock(side_effect=radar.DataError(error))
            self.assertEqual(invoke([P, (34.7, 135.5, 'osaka')], read),
                             (error if error != K else 'NETWORK_ERROR', []))
            self.assertEqual(read.call_count, 1)

    def test_bad_rain(self):
        for field, name, value in [('qpf','unit','INCHES'), ('qpf','quantity',-1),
                                   ('probability','percent',None), ('probability','percent',101),
                                   ('probability','percent',False)]:
            rows = sample()
            rows[2]['precipitation'][field][name] = value
            self.assertEqual(invoke([P], Mock(return_value=json.dumps({'forecastHours':rows})))[1], [])

    def test_bad_time(self):
        for rows in [sample()[:-1], sample()[::-1], sample()[:1]*6]:
            with self.assertRaises(ValueError):
                g.parse(json.dumps({'forecastHours':rows}), T)
        with self.assertRaises(ValueError):
            g.parse(json.dumps({'forecastHours':sample()}), T+3600)

    def test_interval_and_missing(self):
        data = {'units': {'precipitation_probability':'%', 'precipitation':'mm'},
                'hours':[{'time_jst':radar.jst(T+3600), 'precipitation_probability':90, 'precipitation':1}]}
        out = io.StringIO()
        with patch.object(g.obs,'hourly',return_value=data), patch.object(g.jma_forecast,'forecast',return_value={}), redirect_stdout(out):
            g.show([(*P, g.parse(json.dumps({'forecastHours':sample()}), T))])
        self.assertIn(radar.jst(T)+' | 15% / 0.2mm | 90% / 1mm', out.getvalue())
        self.assertIn('未確認', out.getvalue())
        self.assertIn(g.CREDIT, out.getvalue())


class KeySource(unittest.TestCase):
    @patch.dict(g.os.environ, {'GOOGLE_WEATHER_API_KEY': 'production-placeholder'}, clear=True)
    def test_no_production_fallback(self):
        with patch.object(g, 'trial') as trial, patch.object(g.getpass, 'getpass') as ask:
            self.assertEqual(g.run_once([P], use_env=True), ('MISSING_DEMO_KEY', []))
            trial.assert_not_called()
            ask.assert_not_called()

    @patch.dict(g.os.environ, {g.DEMO_ENV: K}, clear=True)
    def test_env_only_once(self):
        out = io.StringIO()
        with patch.object(g, 'trial', return_value=('OK', [])) as trial, redirect_stdout(out):
            self.assertEqual(g.run_once([P], use_env=True), ('OK', []))
            self.assertEqual(g.run_once([P], use_env=True)[0], 'MISSING_DEMO_KEY')
            trial.assert_called_once_with([P], K)
        self.assertNotIn(K, out.getvalue())

    @patch.dict(g.os.environ, {g.DEMO_ENV: 'ignored'}, clear=True)
    def test_default_asks(self):
        with patch.object(g.getpass, 'getpass', return_value=K), patch.object(g, 'trial') as trial:
            g.run_once([P])
            trial.assert_called_once_with([P], K)

    def test_unsafe_prompt_stops(self):
        def unsafe(*args):
            g.warnings.warn('echo', g.getpass.GetPassWarning)
        with patch.object(g.getpass, 'getpass', unsafe), patch.object(g, 'trial') as trial:
            with self.assertRaises(g.getpass.GetPassWarning):
                g.run_once([P])
            trial.assert_not_called()
