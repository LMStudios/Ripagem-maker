"""Gemini sobrecarregado (HTTP 503) é tentado de novo; cota e chave voltam na hora."""
import unittest
from unittest.mock import patch

import requests

from plataforma import gemini_config as G


class Resp:
    def __init__(self, status, headers=None):
        self.status_code, self.headers = status, headers or {}
        self.ok = status < 400


class RetryTests(unittest.TestCase):
    def run_with(self, answers):
        waits, calls = [], []

        def fake(*a, **k):
            calls.append(1)
            item = answers[len(calls) - 1]
            if isinstance(item, Exception):
                raise item
            return item
        with patch.object(requests, 'post', side_effect=fake):
            result = G.post('u', 'k', {}, (5, 60), sleep=waits.append)
        return result, len(calls), waits

    def test_503_then_success(self):
        r, n, waits = self.run_with([Resp(503), Resp(200)])
        self.assertEqual((r.status_code, n, waits), (200, 2, [2]))

    def test_gives_up_after_three_attempts(self):
        r, n, waits = self.run_with([Resp(503), Resp(502), Resp(503)])
        self.assertEqual((r.status_code, n, waits), (503, 3, [2, 6]))

    def test_quota_and_key_errors_are_not_repeated(self):
        for status in (429, 401, 404):
            r, n, waits = self.run_with([Resp(status)])
            self.assertEqual((r.status_code, n, waits), (status, 1, []))

    def test_connection_drop_is_retried_then_raised(self):
        r, n, waits = self.run_with([requests.ConnectionError(), Resp(200)])
        self.assertEqual((r.status_code, n), (200, 2))
        with self.assertRaises(requests.ConnectionError):
            self.run_with([requests.ConnectionError()] * 3)

    def test_retry_after_is_respected_up_to_20s(self):
        _, _, waits = self.run_with([Resp(503, {'Retry-After': '9'}), Resp(200)])
        self.assertEqual(waits, [9.0])
        _, _, waits = self.run_with([Resp(503, {'Retry-After': '300'}), Resp(200)])
        self.assertEqual(waits, [20.0])


if __name__ == '__main__':
    unittest.main()
