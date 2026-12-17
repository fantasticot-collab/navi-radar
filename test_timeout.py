import io
import unittest
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError
from urllib.request import Request
from radar import DataError, read_public, UPSTREAM_TIMEOUT_SECONDS
import observations as obs

class TimeoutTests(unittest.TestCase):
    def setUp(self):
        self.req = Request('https://api.open-meteo.com/v1/forecast?private_test_marker=1')
        self.opener = MagicMock()

    def test_timeout_is_25_and_success(self):
        response = self.opener.open.return_value.__enter__.return_value
        response.getcode.return_value = 200
        response.read.return_value = b'{}'
        self.assertEqual(read_public(self.req, 10, opener=self.opener), b'{}')
        self.opener.open.assert_called_once_with(self.req, timeout=25)
        response.read.assert_called_once_with(11)

    def test_http_status_preserved_without_retry(self):
        for code in (400, 401, 403, 404, 429, 503):
            with self.subTest(code=code):
                self.opener.reset_mock()
                self.opener.open.side_effect = HTTPError(self.req.full_url, code, 'private detail', {}, io.BytesIO())
                with self.assertRaisesRegex(DataError, 'http_error:'+str(code)):
                    read_public(self.req, 10, opener=self.opener)
                self.opener.open.assert_called_once()

    def test_timeout_direct_and_wrapped(self):
        for err in (TimeoutError('private detail'), URLError(TimeoutError('private detail'))):
            self.opener.open.side_effect = err
            with self.assertRaisesRegex(DataError, '^upstream_timeout$'):
                read_public(self.req, 10, opener=self.opener)

    def test_redirect_preserved(self):
        self.opener.open.side_effect = DataError('unexpected_redirect')
        with self.assertRaisesRegex(DataError, '^unexpected_redirect$'):
            read_public(self.req, 10, opener=self.opener)

    def test_network_error(self):
        self.opener.open.side_effect = URLError(OSError('private detail'))
        with self.assertRaisesRegex(DataError, '^network_error:OSError$'):
            read_public(self.req, 10, opener=self.opener)

    def test_body_limit(self):
        response = self.opener.open.return_value.__enter__.return_value
        response.getcode.return_value = 200
        response.read.return_value = b'12345678901'
        with self.assertRaisesRegex(DataError, '^response_too_large$'):
            read_public(self.req, 10, opener=self.opener)

    def test_log_does_not_include_query_or_error_detail(self):
        self.opener.open.side_effect = HTTPError(self.req.full_url, 403, 'private detail', {}, io.BytesIO())
        with self.assertLogs('uvicorn.error', level='INFO') as logs:
            with self.assertRaises(DataError):
                read_public(self.req, 10, opener=self.opener)
        joined = ' '.join(logs.output)
        self.assertIn('host=api.open-meteo.com', joined)
        self.assertIn('status=403', joined)
        self.assertIn('elapsed_ms=', joined)
        self.assertNotIn('private_test_marker', joined)
        self.assertNotIn('private detail', joined)

    def test_status_contract(self):
        self.assertEqual(obs.status()['upstream_socket_timeout_seconds'], 25)
        self.assertEqual(obs.status()['automatic_upstream_retries'], 0)
        self.assertEqual(UPSTREAM_TIMEOUT_SECONDS, 25)
