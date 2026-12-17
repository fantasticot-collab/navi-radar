import ast
from pathlib import Path
import unittest
from unittest.mock import Mock
import observations as o

class BundleTests(unittest.TestCase):
    def test_feed_bundle_ok(self):
        f = Mock(return_value={'status':'OK','entries':[]})
        r = o.feed_bundle(['boj','mof'], loader=f)
        self.assertEqual(r['status'], 'OK'); self.assertEqual(f.call_count, 2)
    def test_feed_bundle_partial(self):
        f = Mock(side_effect=[{'status':'OK'}, RuntimeError('private internal message')])
        r = o.feed_bundle(['boj','mof'], loader=f)
        self.assertEqual(r['status'], 'PARTIAL'); self.assertEqual(r['results']['mof']['status'], 'UNAVAILABLE')
        self.assertNotIn('private internal message', str(r))
    def test_feed_bundle_failure(self):
        self.assertEqual(o.feed_bundle(['boj'], loader=Mock(return_value={'status':'UNAVAILABLE'}))['status'],'UNAVAILABLE')
    def test_feed_bundle_invalid(self):
        f = Mock()
        for names, limit in [([],5),(['boj','boj'],5),(['https://example.org'],5),(['boj'],11),(['boj'],True),(['boj','mof','mlit','jma_weather'],5),([{}],5)]:
            self.assertEqual(o.feed_bundle(names,limit,loader=f)['status'],'INVALID_INPUT')
        f.assert_not_called()
    def test_overview_ok(self):
        h=Mock(return_value={'status':'OK'}); r=Mock(return_value={'status':'OK'})
        result=o.local_overview(35.1234,139.5678,3,hourly_loader=h,radar_loader=r)
        self.assertEqual(result['status'],'OK'); self.assertEqual(h.call_count,2)
        r.assert_called_once_with(35.12,139.57); self.assertFalse(result['travel_safety_assessed'])
    def test_overview_partial(self):
        h=Mock(side_effect=[RuntimeError(),{'status':'OK'}]); r=Mock(return_value={'status':'UNAVAILABLE'})
        result=o.local_overview(35,139,hourly_loader=h,radar_loader=r)
        self.assertEqual(result['status'],'PARTIAL'); self.assertEqual(h.call_count,2); r.assert_called_once()
    def test_overview_invalid(self):
        h=Mock(); r=Mock()
        for lat,lon,hr in [(90,139,6),(35,181,6),(35,139,13),(35,139,True),(float('nan'),139,3)]:
            self.assertEqual(o.local_overview(lat,lon,hr,hourly_loader=h,radar_loader=r)['status'],'INVALID_INPUT')
        h.assert_not_called(); r.assert_not_called()
    def test_server_structure(self):
        # Static verification only; actual SDK/MCP initialization is tested on Render.
        src=Path(__file__).with_name('server.py').read_text()
        tree=ast.parse(src)
        names={n.name for n in tree.body if isinstance(n,ast.FunctionDef) and any(isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and d.func.attr=='tool' for d in n.decorator_list)}
        self.assertEqual(names,{'radar_status','radar_assess_route','radar_weather','radar_jma_forecast','radar_air_quality','radar_geocode','radar_rain_images','radar_official_feed','radar_news_digest','radar_earthquakes','radar_exchange_rate','radar_official_links','radar_feed_bundle','radar_local_overview'})
        self.assertIn('app = RadarAuth.from_env(mcp.streamable_http_app())',src)
        self.assertNotIn('RADAR_ALLOW_PUBLIC',src)
