import unittest
from datetime import datetime, timezone
from radar import assess_route, DataError
NOW=datetime(2026,12,10,0,0,tzinfo=timezone.utc).timestamp()
P={'latitude':35.,'longitude':139.,'start':'2026-12-10T09:15:00+09:00','end':'2026-12-10T09:45:00+09:00'}
def fixture(prob=0,mm=0,code=0):
    return {'latitude':35.,'longitude':139.,'utc_offset_seconds':0,'hourly_units':{'precipitation_probability':'%','precipitation':'mm','weather_code':'wmo code'},'hourly':{'time':[int(NOW),int(NOW+3600)],'precipitation_probability':[prob,prob],'precipitation':[mm,mm],'weather_code':[code,code]}}
def run(d,p=None): return assess_route(p or [P],now=NOW,fetcher=lambda coords:([d for _ in coords],NOW,False))
class Radar(unittest.TestCase):
    def test_zero(self):
        r=run(fixture()); self.assertEqual(r['status'],'NO_RAIN_SIGNAL');self.assertEqual(r['recommendation'],'TRAIN_OR_VERIFY');self.assertFalse(r['radar_checked'])
    def test_40(self): self.assertEqual(run(fixture(40))['status'],'HOLD')
    def test_41(self): self.assertEqual(run(fixture(41))['status'],'AVOID')
    def test_1(self): self.assertEqual(run(fixture(1))['status'],'HOLD')
    def test_rain(self): self.assertEqual(run(fixture(mm=.01))['status'],'AVOID')
    def test_freezing_rain(self): self.assertEqual(run(fixture(code=66))['status'],'AVOID')
    def test_thunder(self): self.assertEqual(run(fixture(code=95))['status'],'AVOID')
    def test_fog(self): self.assertEqual(run(fixture(code=45))['status'],'HOLD')
    def test_missing(self): self.assertEqual(run(fixture(prob=None))['status'],'HOLD')
    def test_invalid(self): self.assertEqual(run(fixture(prob=101))['status'],'HOLD')
    def test_unknown_code(self): self.assertEqual(run(fixture(code=4))['status'],'HOLD')
    def test_missing_with_danger(self): self.assertEqual(run(fixture(prob=None,mm=.3))['status'],'AVOID')
    def test_missing_hour(self):
        d=fixture();d['hourly']={k:v[:1] for k,v in d['hourly'].items()};self.assertEqual(run(d)['status'],'HOLD')
    def test_wrong_units(self):
        d=fixture();d['hourly_units']['precipitation']='inch';self.assertEqual(run(d)['status'],'HOLD')
    def test_bad_timezone(self):
        d=fixture();d['utc_offset_seconds']=32400;self.assertEqual(run(d)['status'],'HOLD')
    def test_utc_no_offset(self): self.assertEqual(run(fixture(),[dict(P,start='2026-12-10T09:15:00')])['status'],'HOLD')
    def test_bad_coords(self): self.assertEqual(run(fixture(),[dict(P,latitude=999)])['status'],'HOLD')
    def test_api_error(self):
        def fail(c): raise DataError('timeout')
        self.assertEqual(assess_route([P],now=NOW,fetcher=fail)['status'],'HOLD')
    def test_stale(self): self.assertEqual(assess_route([P],now=NOW,fetcher=lambda c:([fixture()],NOW-601,True))['status'],'HOLD')
    def test_route_one_wet(self):
        p2=dict(P,latitude=35.1); d2=fixture(41);d2['latitude']=35.1
        r=assess_route([P,p2],now=NOW,fetcher=lambda c:([fixture(),d2],NOW,False));self.assertEqual(r['status'],'AVOID')
    def test_route_dedup(self):
        def f(c): self.assertEqual(len(c),1);return [fixture()],NOW,False
        self.assertEqual(len(assess_route([P,P],now=NOW,fetcher=f)['points']),2)
    def test_floor_boundary(self):
        d=fixture();d['hourly']['precipitation']=[.2,0];self.assertEqual(run(d)['status'],'AVOID')
    def test_grid_mismatch(self):
        d=fixture();d['latitude']=50;self.assertEqual(run(d)['status'],'HOLD')
if __name__=='__main__': unittest.main()
