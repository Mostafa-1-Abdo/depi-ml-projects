"""Build directed travel-time estimates from an explicitly local OSRM server.

No public routing endpoint is contacted. Coordinates remain on the operator's
machine (unless the operator intentionally forwards a local port elsewhere).
"""
from __future__ import annotations

import json
import math
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

import numpy as np

from .schema import RouteManifest, TravelMatrix, identifier


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _local_endpoint(endpoint: str) -> str:
    try:
        url = urlsplit(endpoint)
        port = url.port
    except (ValueError, AttributeError) as exc:
        raise ValueError('Invalid local OSRM URL.') from exc
    if (url.scheme != 'http' or url.hostname not in {'127.0.0.1', '::1'} or
            url.username is not None or url.password is not None or url.query or url.fragment or
            url.path not in ('', '/') or port is None):
        raise ValueError('OSRM endpoint must be an explicit loopback HTTP URL, e.g. http://127.0.0.1:5000.')
    return endpoint.rstrip('/')


def _fetch(url: str, timeout: float) -> dict:
    # Never use environment proxy settings or follow redirects with coordinates.
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(url, timeout=timeout) as response:
            payload = response.read(16 * 1024 * 1024 + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        # Do not include the request URL (it contains stop coordinates).
        raise RuntimeError('Local OSRM request failed; check server availability and table-size configuration.') from exc
    if len(payload) > 16 * 1024 * 1024:
        raise ValueError('OSRM response exceeds the allowed response size.')
    try:
        return json.loads(payload)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('OSRM returned invalid JSON.') from exc


def build_osrm_matrix(manifest: RouteManifest, *, endpoint: str = 'http://127.0.0.1:5000',
                      source_name: str, block_size: int = 40, timeout: float = 30.0,
                      fetch=None) -> TravelMatrix:
    """Compute all ordered pairs with rectangular table requests.

    Blocks contain at most 2*block_size distinct coordinates. Null/unreachable
    results are errors, never zero-filled or approximated automatically. A
    diagonal cell must be zero. Estimates are not observations or live traffic.
    ``fetch`` allows offline tests with deterministic server responses.
    """
    base = _local_endpoint(endpoint)
    source_name = identifier(source_name, 'source_name')
    if isinstance(block_size, bool) or not isinstance(block_size, int) or not 1 <= block_size <= 50:
        raise ValueError('block_size must be a whole number between 1 and 50.')
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise ValueError('timeout must be positive and no greater than 120 seconds.')
    fetch = _fetch if fetch is None else fetch
    nodes = (manifest.depot, *manifest.stops)
    n = len(nodes)
    costs = np.empty((n, n), dtype=np.float64)
    for i in range(0, n, block_size):
        src = list(range(i, min(i + block_size, n)))
        for j in range(0, n, block_size):
            dst = list(range(j, min(j + block_size, n)))
            union = list(dict.fromkeys(src + dst))
            local = {node: k for k, node in enumerate(union)}
            coords = ';'.join(f'{nodes[k].lng:.8f},{nodes[k].lat:.8f}' for k in union)
            params = urlencode({'sources': ';'.join(str(local[k]) for k in src),
                                'destinations': ';'.join(str(local[k]) for k in dst),
                                'annotations': 'duration'})
            payload = fetch(f'{base}/table/v1/driving/{coords}?{params}', timeout)
            if not isinstance(payload, dict) or payload.get('code') != 'Ok':
                raise ValueError('OSRM failed to calculate a complete table.')
            rows = payload.get('durations')
            if not isinstance(rows, list) or len(rows) != len(src) or any(
                    not isinstance(row, list) or len(row) != len(dst) for row in rows):
                raise ValueError('OSRM duration table has unexpected dimensions.')
            for r, origin in enumerate(src):
                for c, destination in enumerate(dst):
                    value = rows[r][c]
                    if (isinstance(value, bool) or not isinstance(value, (int, float)) or
                            not math.isfinite(value) or value < 0):
                        raise ValueError(f'Missing or invalid road estimate from {manifest.node_ids[origin]} to {manifest.node_ids[destination]}.')
                    costs[origin, destination] = value
    return TravelMatrix(manifest.node_ids, costs, 'road_network_estimate', source_name)
