import json
import unittest
from radar import grid_distance_km, assess_route
import observations as o
from test_radar import NOW, P, fixture, run

class Quality031(unittest.TestCase):
    def frames(self, age=600, cache_age=0, future=False):
        epoch=int(NOW-age)
        payload={'host':'https://tilecache.rainviewer.com','radar':{'past':[{'time':epoch,'path':f'/v2/radar/{epoch}'}]}}
        return o.radar_frames(35,139,fetcher=lambda *a:(json.dumps(payload).encode(),NOW-cache_age,bool(cache_age)),clock=lambda:NOW)
    def test_frame_boundary(self):
        self.assertEqual(self.frames(1200)['status'],'OK')
        self.assertEqual(self.frames(1201)['status'],'UNAVAILABLE')
    def test_hex_frame_id(self):
        payload={'host':'https://tilecache.rainviewer.com','radar':{'past':[{'time':int(NOW-600),'path':'/v2/radar/97e5830ee3f5'}]}}
        r=o.radar_frames(35,139,fetcher=lambda *a:(json.dumps(payload).encode(),NOW,False),clock=lambda:NOW)
        self.assertEqual(r['status'],'OK')
        self.assertIn('/v2/radar/97e5830ee3f5/',r['frames'][-1]['image_url'])
    def test_malicious_frame_ids_rejected(self):
        for path in ['/v2/radar/../../','/v2/radar/12345678?x=1','/v2/radar/12345678%2f','/v2/radar/12345678/abc','/v2/radar/abcdabcd#x']:
            with self.subTest(path=path):
                payload={'host':'https://tilecache.rainviewer.com','radar':{'past':[{'time':int(NOW-600),'path':path}]}}
                r=o.radar_frames(35,139,fetcher=lambda *a:(json.dumps(payload).encode(),NOW,False),clock=lambda:NOW)
                self.assertEqual(r['status'],'UNAVAILABLE')
    def test_old_frame_not_latest(self):
        self.assertEqual(self.frames(3600)['status'],'UNAVAILABLE')
    def test_cache_age(self):
        self.assertEqual(self.frames(1250,200)['status'],'UNAVAILABLE')
        self.assertEqual(self.frames(100,301)['status'],'UNAVAILABLE')
    def test_future_frame(self):
        self.assertEqual(self.frames(-121)['status'],'UNAVAILABLE')
        self.assertEqual(self.frames(-120)['latest_frame_age_seconds'],0)
    def test_reported_age_and_not_observed(self):
        r=self.frames(1000,100)
        self.assertEqual(r['latest_frame_age_seconds'],1000)
        self.assertEqual(r['metadata_age_seconds'],100)
        self.assertFalse(r['radar_interpreted'])
        self.assertFalse(r['image_bytes_fetched'])
    def test_route_grid_rejection(self):
        d=fixture(); d['latitude']=35.2
        r=run(d); self.assertEqual(r['status'],'HOLD')
        self.assertGreater(r['points'][0]['model_grid_distance_km'],15)
    def test_route_near_grid(self):
        d=fixture(); d['latitude']=35.1
        self.assertEqual(run(d)['status'],'NO_RAIN_SIGNAL')
    def test_dateline(self):
        self.assertLess(grid_distance_km(0,179.99,0,-179.99),3)
    def test_unaligned_hours(self):
        d=fixture(); d['hourly']['time']=[int(NOW)+60,int(NOW)+3660]
        r=run(d); self.assertEqual(r['status'],'HOLD')
        self.assertIn('invalid_hourly_timeline',r['points'][0]['reasons'])
    def test_model_time_unverified(self):
        r=run(fixture()); self.assertFalse(r['model_run_time_verified']); self.assertIsNone(r['model_run_time'])
    def test_old_safety_threshold(self):
        for prob,expected in [(0,'NO_RAIN_SIGNAL'),(1,'HOLD'),(40,'HOLD'),(41,'AVOID')]:
            with self.subTest(prob=prob): self.assertEqual(run(fixture(prob))['status'],expected)
if __name__=='__main__': unittest.main()
