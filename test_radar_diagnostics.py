import io,logging,socket,time,unittest
from unittest.mock import Mock,patch
from urllib.error import HTTPError,URLError
import observations as obs
import radar

class Diagnostics(unittest.TestCase):
    def setUp(self):
        p=patch.object(socket.socket,'connect',side_effect=AssertionError('network forbidden'))
        p.start();self.addCleanup(p.stop)
    def test_codes_and_single_attempt(self):
        for code in (400,403,429,503):
            for module,label in ((radar,'forecast_unavailable'),(obs,'fetch_failed')):
                with self.subTest(code=code,module=module.__name__):
                    opener=Mock()
                    opener.open.side_effect=HTTPError('https://example.invalid/?secret=redact',code,'hidden',{},io.BytesIO(b'private body'))
                    with patch.object(module,'build_opener',return_value=opener), self.assertLogs(module.__name__,level='WARNING') as records:
                        with self.assertRaisesRegex(radar.DataError,'^'+label+':HTTP_'+str(code)+'$'):
                            if module is radar: radar.fetch([(34.71,135.49)])
                            else: obs.retrieve(obs.FORECAST)
                    self.assertEqual(opener.open.call_count,1)
                    self.assertNotIn('redact',str(records.output))
                    self.assertNotIn('private body',str(records.output))
    def test_network_error_remains_distinct(self):
        opener=Mock()
        opener.open.side_effect=URLError('hidden')
        with patch.object(obs,'build_opener',return_value=opener):
            with self.assertRaisesRegex(radar.DataError,'^fetch_failed:URLError$'):
                obs.retrieve(obs.FORECAST)
        self.assertEqual(opener.open.call_count,1)
    def test_redirect_rejection_retained(self):
        with self.assertRaisesRegex(radar.DataError,'^unexpected_redirect$'):
            radar.NoRedirect().redirect_request(None,None,302,None,{},'https://example.invalid')
if __name__=='__main__': unittest.main(verbosity=2)
