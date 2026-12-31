import unittest
from urllib.parse import parse_qs, urlsplit

import numpy as np
from src.localization.road_network import build_osrm_matrix
from src.localization.schema import Depot, Stop, RouteManifest


class OSRMTests(unittest.TestCase):
    def setUp(self):
        self.route = RouteManifest('r', Depot('D', 30, 31, 'fixture', 'D'),
                                  tuple(Stop(str(i), 30, 31+i) for i in range(1, 5)),
                                  'fixture', 'unit test')

    def test_blocked_asymmetric_table_preserves_order(self):
        requests = []
        def fake(url, timeout):
            parsed = urlsplit(url)
            requests.append(parsed)
            coords = parsed.path.rsplit('/', 1)[1].split(';')
            ids = [int(float(coordinate.split(',')[0])) - 31 for coordinate in coords]
            q = parse_qs(parsed.query)
            origins = [ids[int(x)] for x in q['sources'][0].split(';')]
            targets = [ids[int(x)] for x in q['destinations'][0].split(';')]
            return {'code': 'Ok', 'durations': [[0 if a == b else 100*a+b for b in targets] for a in origins]}
        matrix = build_osrm_matrix(self.route, source_name='test extract', block_size=2, fetch=fake)
        expected = [[0 if i == j else 100*i+j for j in range(5)] for i in range(5)]
        np.testing.assert_array_equal(matrix.values, expected)
        self.assertEqual(matrix.node_ids, self.route.node_ids)
        self.assertEqual(matrix.source_kind, 'road_network_estimate')
        self.assertEqual(len(requests), 9)
        self.assertTrue(all(len(p.path.rsplit('/', 1)[1].split(';')) <= 4 for p in requests))

    def test_nonlocal_and_malformed_endpoints_rejected_without_requests(self):
        def unexpected(*args):
            self.fail('Network must not be contacted')
        for endpoint in ('https://example.com:5000', 'http://127.0.0.1', 'http://127.0.0.1:5000/path',
                         'http://127.0.0.1:5000@outside.example', 'http://localhost:5000', 'http://127.0.0.1:5000?x=1'):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                build_osrm_matrix(self.route, endpoint=endpoint, source_name='test', fetch=unexpected)

    def test_bad_response_and_unreachable_rejected(self):
        for response in ({'code': 'NoTable'}, {'code': 'Ok', 'durations': [[0]]},
                         {'code': 'Ok', 'durations': [[None]*5 for _ in range(5)]},
                         {'code': 'Ok', 'durations': [[False]*5 for _ in range(5)]}):
            with self.subTest(response=response), self.assertRaises(ValueError):
                build_osrm_matrix(self.route, source_name='test', fetch=lambda *_: response)


if __name__ == '__main__':
    unittest.main()
