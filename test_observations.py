import json, unittest
from datetime import datetime, timezone
import observations as o
from radar import DataError
NOW=datetime(2026,12,10,0,0,tzinfo=timezone.utc).timestamp()
def fake(d):
    return lambda url,params,ttl:(d if isinstance(d,bytes) else json.dumps(d).encode(),NOW,False)
def fail(*args): raise DataError('timeout')
class Observations(unittest.TestCase):
    def test_rss(self):
        r=o.feed('mof',fetcher=fake(b'<rss><channel><item><title>News</title><link>https://example.org/n</link><pubDate>date</pubDate></item></channel></rss>'));self.assertEqual(r['entries'][0]['title'],'News'); self.assertEqual(r['status'],'OK')
    def test_atom(self):
        r=o.feed('jma_weather',fetcher=fake(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Alert</title><updated>2026-12-10T00:00:00Z</updated><link href="https://example.org/a"/></entry></feed>'));self.assertEqual(r['entries'][0]['url'],'https://example.org/a')
    def test_rdf(self):
        r=o.feed('mlit',fetcher=fake(b'<rdf:RDF xmlns:rdf="urn:rdf" xmlns="urn:rss"><item><title>News</title><link>https://example.org/n</link></item></rdf:RDF>'));self.assertEqual(len(r['entries']),1)
    def test_feed_empty(self): self.assertEqual(o.feed('mof',fetcher=fake(b'<rss><channel/></rss>'))['entries'],[])
    def test_xml_entity_rejected(self): self.assertEqual(o.feed('mof',fetcher=fake(b'<!DOCTYPE rss [<!ENTITY x "test">]><rss/>'))['status'],'UNAVAILABLE')
    def test_utf16_rejected(self): self.assertEqual(o.feed('mof',fetcher=fake('<rss/>'.encode('utf-16')))['status'],'UNAVAILABLE')
    def test_invalid_html(self): self.assertEqual(o.feed('mof',fetcher=fake(b'<html/>'))['status'],'UNAVAILABLE')
    def test_untrusted_link(self): self.assertIsNone(o.safe_link('javascript:alert(1)'))
    def test_ssrf_input(self): self.assertEqual(o.feed('http://localhost')['status'],'INVALID_INPUT'); self.assertRaises(DataError,o.retrieve,'http://localhost')
    def test_feed_limit(self): self.assertEqual(o.feed('mof',31)['status'],'INVALID_INPUT')
    def test_feed_failure(self): self.assertEqual(o.feed('mof',fetcher=fail)['status'],'UNAVAILABLE')
    def maps(self): return {'host':'https://tilecache.rainviewer.com','radar':{'past':[{'time':int(NOW-600),'path':f'/v2/radar/{int(NOW-600)}'}]}}
    def test_radar(self):
        r=o.radar_frames(35,139,fetcher=fake(self.maps()),clock=lambda:NOW); self.assertEqual(r['status'],'OK');self.assertFalse(r['radar_interpreted']);self.assertIn('/35.00/139.00/',r['frames'][0]['image_url'])
    def test_radar_bad_host(self):
        d=self.maps();d['host']='https://example.org';self.assertEqual(o.radar_frames(35,139,fetcher=fake(d),clock=lambda:NOW)['status'],'UNAVAILABLE')
    def test_radar_stale(self):
        d=self.maps();d['radar']['past'][0]['time']=int(NOW-20000);self.assertEqual(o.radar_frames(35,139,fetcher=fake(d),clock=lambda:NOW)['status'],'UNAVAILABLE')
    def test_radar_bad_path(self):
        d=self.maps();d['radar']['past'][0]['path']='/v2/radar/../../';self.assertEqual(o.radar_frames(35,139,fetcher=fake(d),clock=lambda:NOW)['status'],'UNAVAILABLE')
    def test_radar_invalid(self): self.assertEqual(o.radar_frames(100,139)['status'],'INVALID_INPUT')
    def test_quake(self):
        d={'type':'FeatureCollection','features':[{'properties':{'mag':4.5,'time':NOW*1000,'place':'A'},'geometry':{'coordinates':[139,35,12]}}]};r=o.earthquake(fetcher=fake(d));self.assertEqual(r['events'][0]['depth_km'],12)
    def test_quake_invalid(self): self.assertEqual(o.earthquake(fetcher=fake({}))['status'],'UNAVAILABLE')
    def test_fx(self):
        r=o.fx(fetcher=fake([{'base':'USD','quote':'JPY','rate':150,'date':'2026-12-09'}]));self.assertEqual(r['rate'],150)
    def test_fx_invalid(self): self.assertEqual(o.fx('USD','x')['status'],'INVALID_INPUT')
    def test_fx_mismatch(self): self.assertEqual(o.fx(fetcher=fake([{'base':'EUR','quote':'JPY','rate':150,'date':'2026-12-09'}]))['status'],'UNAVAILABLE')
    def test_fx_bad_date(self): self.assertEqual(o.fx(fetcher=fake([{'base':'USD','quote':'JPY','rate':150,'date':'none'}]))['status'],'UNAVAILABLE')
    def test_geocode(self):
        r=o.geocode('Tokyo',fetcher=fake({'results':[{'name':'Tokyo','latitude':35,'longitude':139}]}));self.assertEqual(r['candidates'][0]['name'],'Tokyo')
    def test_geocode_private_number(self): self.assertEqual(o.geocode('Tokyo 123')['status'],'INVALID_INPUT')
    def test_weather(self):
        fields=('temperature_2m','relative_humidity_2m','precipitation_probability','precipitation','weather_code','wind_speed_10m','wind_gusts_10m');d={'utc_offset_seconds':0,'hourly':{'time':[int(NOW)],**{k:[0] for k in fields}},'hourly_units':{k:'unit' for k in fields}};r=o.hourly('weather',35,139,1,fetcher=fake(d));self.assertEqual(r['status'],'OK')
    def test_air(self):
        fields=('pm2_5','pm10','nitrogen_dioxide','ozone');d={'utc_offset_seconds':0,'hourly':{'time':[int(NOW)],**{k:[None] for k in fields}},'hourly_units':{k:'unit' for k in fields}};r=o.hourly('air',35,139,1,fetcher=fake(d));self.assertIsNone(r['hours'][0]['pm2_5'])
    def test_hourly_bad_schema(self): self.assertEqual(o.hourly('weather',35,139,fetcher=fake({}))['status'],'UNAVAILABLE')
    def test_hourly_invalid_window(self): self.assertEqual(o.hourly('weather',35,139,49)['status'],'INVALID_INPUT')
    def test_links(self):
        for topic in ('road','rail','stock'): self.assertEqual(o.official_links(topic)['status'],'LINK_ONLY');self.assertFalse(o.official_links(topic)['live_data_retrieved'])
    def test_status_no_fetch(self): self.assertEqual(o.status()['mode'],'read_only'); self.assertTrue(o.status()['no_paid_fallback'])
if __name__=='__main__': unittest.main()
