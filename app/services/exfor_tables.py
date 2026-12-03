"""Official IAEA EXFORTABLES mirror, with immutable blob provenance and disk cache."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import time
from pathlib import Path
from typing import Any

import requests

from app.config import STORAGE_ROOT
from app.services.dataset_frame import canonical_dataset_frame
from app.services.nuclear_utils import parse_nucleus, exfor_projectile

ROOT = STORAGE_ROOT / 'external' / 'exfortables'
REPO = 'https://api.github.com/repos/IAEA-NDS/exfortables_py'


def parse_table(text: str) -> dict[str, Any]:
    """Accept only explicitly labelled angular tables; never infer units from numbers."""
    def header(name):
        m = re.search(r'^#\s*' + re.escape(name) + r':\s*(.+)$', text, re.M)
        return m.group(1).strip() if m else None
    columns = re.search(r'^#\s*Angle_(?P<angle>lab|cm)\(degrees\)\s+dAngle_(?P=angle)\(degrees\)\s+data(?P<suffix>_(?:lab|cm))?\((?P<unit>[^)]+)\)\s+ddata(?P=suffix)?\((?P=unit)\)\s*$', text, re.M | re.I)
    energy = re.search(r'^#\s*Incident energy:\s*([\d.Ee+-]+)\s*(MeV|keV|eV)\s*$', text, re.M)
    if not columns or not energy:
        raise ValueError('Unsupported EXFORTABLES axes or missing incident energy')
    unit = columns['unit'].upper()
    scales = {'B/SR': 1000., 'MB/SR': 1., 'MICRO-B/SR': .001, 'UB/SR': .001}
    reaction = header('Reaction code') or ''
    ratio = unit in {'NO-DIM', '1'} and 'RTH' in reaction.upper()
    if unit not in scales and not ratio:
        raise ValueError(f'Unsupported EXFORTABLES unit: {unit}')
    scale = 1. if ratio else scales[unit]
    points = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        values = line.split()
        if len(values) != 4:
            raise ValueError('EXFORTABLES angular table must have four columns')
        angle, dx, value, error = (float(x) for x in values)
        if not all(math.isfinite(x) for x in (angle, dx, value, error)):
            continue
        if not 0 <= angle <= 180 or value < 0 or error < 0 or dx < 0:
            raise ValueError('Invalid physical angular table values')
        points.append({'angle_deg': angle, 'angle_uncertainty_deg': dx, 'value': value * scale, 'uncertainty': error * scale})
    return {'points': points, 'energy_mev': float(energy[1]) * {'MeV': 1, 'keV': .001, 'eV': 1e-6}[energy[2]],
            'angle_frame': columns['angle'].lower(), 'value_frame': (columns['suffix'] or '_'+columns['angle'])[1:].lower(),
            'observable': 'ratio_to_rutherford' if ratio else 'dsigma_domega',
            'units': 'dimensionless' if ratio else 'mb/sr', 'entry': header('Entry id'),
            'author': header('First author'), 'reference': header('Reference'),
            'evaluation_date': header('Date created'), 'reaction_code': reaction}


def search_tables(projectile: str, target: str, energy_mev: float | None, *, max_datasets=2, timeout=8.) -> dict[str, Any]:
    p, t = parse_nucleus(projectile), parse_nucleus(target)
    if not p or not t:
        raise ValueError('EXFORTABLES requires explicit projectile and target isotopes')
    code = exfor_projectile(p).lower()
    target_name = f'{t.symbol}-{t.a}'
    path = f'{code}/{target_name}/{code}-el/angle' if code in {'n','p','d','t','a','h','g'} else f'ion/{target_name}/{p.symbol}-{p.a}/el/angle'
    ROOT.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(path.encode()).hexdigest()
    listing_path = ROOT / f'{key}.json'
    session = requests.Session()
    session.headers['User-Agent'] = 'NRV nuclear research'
    errors = []
    listing = None
    if listing_path.is_file():
        try:
            listing = json.loads(listing_path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            pass
    if listing is None or time.time() - listing_path.stat().st_mtime > 7 * 86400:
        try:
            response = session.get(f'{REPO}/contents/{path}', timeout=timeout)
            response.raise_for_status()
            fresh = response.json()
            if not isinstance(fresh, list):
                raise ValueError('Invalid EXFORTABLES directory listing')
            listing = fresh
            tmp = listing_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(listing), encoding='utf8'); tmp.replace(listing_path)
        except (requests.RequestException, ValueError) as exc:
            errors.append(str(exc))
    def distance(item):
        match = re.search(r'_E([\d.eE+-]+)_', item.get('name', ''))
        return abs(float(match[1]) / 1e6 - energy_mev) if match and energy_mev is not None else 0.
    frames = []
    # Multi-point tables first; individual points remain available in the source.
    candidates = sorted(listing or [], key=lambda item: (item.get('size', 0) < 1200, distance(item)))
    for item in candidates[:8]:
        if len(frames) >= max_datasets:
            break
        sha = str(item.get('sha') or '')
        if not re.fullmatch('[a-f0-9]{40}', sha) or not str(item.get('name', '')).endswith('.txt'):
            continue
        cache = ROOT / f'{sha}.txt'
        try:
            if cache.is_file():
                raw = cache.read_bytes(); source = 'disk-cache'
            else:
                raw_path = str(item.get('path', ''))
                if not raw_path.startswith(path + '/') or '..' in Path(raw_path).parts:
                    raise ValueError('Unexpected EXFORTABLES path')
                response = session.get(f'https://raw.githubusercontent.com/IAEA-NDS/exfortables_py/main/{raw_path}', timeout=timeout)
                response.raise_for_status()
                raw = response.content; source = 'remote'
            if hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() != sha:
                raise ValueError('EXFORTABLES blob checksum mismatch')
            cache.write_bytes(raw)
            table = parse_table(raw.decode('utf8'))
            if len(table['points']) < 3:
                continue
            metadata = {'angle_frame': table['angle_frame'], 'value_frame': table['value_frame'], 'energy_frame': 'lab', 'value_unit': table['units'],
                          'observable': table['observable'], 'authors': [table['author']],
                          'source_url': f"https://github.com/IAEA-NDS/exfortables_py/blob/main/{item['path']}",
                          'version': sha, 'evaluation_date': table['evaluation_date'], 'cache_status': source,
                          'requested_energy_mev': energy_mev, 'actual_energy_mev': table['energy_mev'],
                          'energy_match': energy_mev is None or math.isclose(table['energy_mev'], energy_mev, abs_tol=.001),
                          'reaction_code': table['reaction_code']}
            frame = canonical_dataset_frame({'points': table['points'], 'observable': table['observable'],
                'y_unit': table['units'], 'metadata': metadata}, projectile=projectile, target=target,
                energy_mev=table['energy_mev'], source='exfor_api', source_id=table['entry'])
            frames.append(frame)
        except (requests.RequestException, ValueError, KeyError) as exc:
            errors.append(str(exc))
    session.close()
    return {'dataset_frames': frames, 'errors': errors, 'connector': 'IAEA-NDS/exfortables_py', 'path': path}
