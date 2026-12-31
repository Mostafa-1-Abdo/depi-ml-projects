"""Streaming company-manifest intake with explicit temporal holdouts."""
from __future__ import annotations

import csv
import json
import shutil
import tempfile
from collections import Counter
from dataclasses import replace
from datetime import date
from itertools import groupby
from pathlib import Path

from .adapters import _optional, _single_value, manifest_from_rows
from .schema import MAX_STOPS, identifier


def _cutoffs(train_end, validation_end):
    if (train_end is None) != (validation_end is None):
        raise ValueError('Provide both --train-end and --validation-end or neither.')
    if train_end is None:
        return None
    train, val = date.fromisoformat(train_end), date.fromisoformat(validation_end)
    if train >= val:
        raise ValueError('Training cutoff must precede validation cutoff.')
    return train, val


def iter_bulk_csv(path, *, depots, source_kind, source_name, train_end=None, validation_end=None):
    """Read a CSV grouped by route_id; keep only one route in memory.

    Split boundaries are inclusive by date: train <= train_end, validation <=
    validation_end, test thereafter. An explicit per-route split column may be
    used instead. Mixed/conflicting definitions are rejected, not overwritten.
    Driver order is accepted only when complete explicit 1..N visit indices are
    present. CSV row order alone is not a historical driver sequence.
    """
    cutoffs = _cutoffs(train_end, validation_end)
    seen = set()
    with Path(path).open(newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not {'route_id','station_code','stop_id','lat','lng'} <= set(fields):
            raise ValueError('Bulk CSV requires unique route_id, station_code, stop_id, lat, lng columns.')
        def checked_rows():
            for row in reader:
                if None in row or any(row[key] is None for key in fields):
                    raise ValueError(f'Malformed CSV row {reader.line_num}.')
                yield row
        for route_id, group in groupby(checked_rows(), key=lambda row: identifier(row['route_id'], 'route_id')):
            if route_id in seen:
                raise ValueError(f'Route {route_id} is not contiguous in CSV; sort by route_id before import.')
            seen.add(route_id)
            rows = []
            for row in group:
                rows.append(row)
                if len(rows) > MAX_STOPS:
                    raise ValueError(f'Route {route_id} exceeds {MAX_STOPS} stops.')
            explicit_split = _single_value([r.get('split') for r in rows], 'split')
            if cutoffs and explicit_split is not None:
                raise ValueError('Use explicit splits or temporal cutoffs, not both.')
            route = manifest_from_rows(rows, source_kind=source_kind, source_name=source_name,
                                       depots=depots, route_id=route_id, split=explicit_split or 'unspecified')
            if cutoffs:
                if route.departure_date is None:
                    raise ValueError(f'Temporal split requires departure_date on route {route_id}.')
                day = date.fromisoformat(route.departure_date)
                route = replace(route, split='train' if day <= cutoffs[0] else 'val' if day <= cutoffs[1] else 'test')
            visit = [_optional(r.get('driver_visit_index')) for r in rows]
            if any(value is not None for value in visit):
                try:
                    indices = [int(v) for v in visit]
                except (ValueError, TypeError) as exc:
                    raise ValueError(f'Route {route_id} requires complete integer driver visit indices.') from exc
                if sorted(indices) != list(range(1, len(rows)+1)):
                    raise ValueError(f'Route {route_id} driver visit indices must cover 1..N exactly.')
                order = (route.depot.node_id, *(stop.stop_id for _, stop in sorted(zip(indices,route.stops),key=lambda x:x[0])))
                route = replace(route, driver_order=order)
            yield route


def export_bulk_csv(path, output_dir, **kwargs):
    """Write per-route manifests and a staging case index atomically.

    Filenames are serial, never derived from user-provided route IDs. A failed
    row or missing split leaves no partial output directory. No inputs are edited.
    """
    dest = Path(output_dir).resolve()
    if dest.exists():
        raise FileExistsError(f'Output already exists: {dest}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.optimile-bulk-', dir=dest.parent))
    counts = Counter()
    cases = []
    try:
        (temp/'manifests').mkdir()
        for i, route in enumerate(iter_bulk_csv(path, **kwargs), 1):
            rel = f'manifests/route-{i:08d}.json'
            (temp/rel).write_text(json.dumps(route.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
            cases.append({'manifest': rel})
            counts[f'routes_{route.split}'] += 1
            counts['stops'] += len(route.stops)
            counts['routes_with_driver_order'] += route.driver_order is not None
        if not cases:
            raise ValueError('Bulk CSV contains no routes.')
        summary = {'route_count':len(cases),'counts':dict(counts), 'split_policy': {'train_end': kwargs.get('train_end'),
                                                                                  'validation_end':kwargs.get('validation_end')},
                   'notes':['No matrices generated and no model trained.', 'Case index is ready for attaching approved matrix/leg files.']}
        for name, data in [('cases.json',cases), ('summary.json',summary)]:
            (temp/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        if dest.exists():
            raise FileExistsError(f'Output already exists: {dest}')
        temp.rename(dest)
        return summary
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise
