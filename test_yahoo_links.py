import unittest
from unittest.mock import patch

import observations as obs
from radar import DataError, YAHOO_RADAR
from test_radar import P, fixture, run


class YahooLinks(unittest.TestCase):
    def test_route_preserves_assessment(self):
        for prob, status in [(0, 'NO_RAIN_SIGNAL'), (20, 'HOLD'), (90, 'AVOID')]:
            result = run(fixture(prob), [dict(P, label='private'), P])
            self.assertEqual(result['status'], status)
            self.assertFalse(result['radar_checked'])
            link, = result['yahoo_radar_links']
            self.assertEqual(link['url'], YAHOO_RADAR + '?lat=35.00&lon=139.00&z=11')
            self.assertFalse(link['live_data_retrieved'])

    def test_no_fetch_or_unvalidated_link(self):
        with patch('observations.read_public') as read:
            self.assertIn(YAHOO_RADAR, [x['url'] for x in obs.official_links('radar')['links']])
            self.assertNotIn(YAHOO_RADAR, obs.ALLOWED)
            self.assertNotIn('yahoo_radar_links', run(fixture(), [dict(P, latitude=91)]))
            read.assert_not_called()

    def test_weather(self):
        def fail(url, params, ttl):
            raise DataError('timeout')
        with patch('observations.get_json', side_effect=DataError('timeout')) as fetch:
            result = obs.hourly('weather', 35.1234, 139.8765)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.args[0], obs.FORECAST)
            self.assertEqual(result['status'], 'UNAVAILABLE')
            self.assertEqual(result['yahoo_radar_link']['url'], YAHOO_RADAR + '?lat=35.12&lon=139.88&z=11')
        self.assertNotIn('yahoo_radar_link', obs.hourly('air', 35, 139, fetcher=fail))
