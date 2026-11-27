#!/usr/bin/env python3
"""Read-only verification of dated reports and the reader's latest date."""
import argparse
import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import ProxyHandler, build_opener
from zoneinfo import ZoneInfo


def check_delivery(start, end, project, runtime, vault, base_url):
    errors = []
    reports = []
    day = date.fromisoformat(start)
    last = date.fromisoformat(end)
    if day > last:
        raise ValueError('start must not be after end')
    while day <= last:
        stamp = day.isoformat()
        paths = [project / f'{stamp}.json', runtime / f'{stamp}.json', vault / f'{stamp} 信息雷达.md']
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            errors.append({'date': stamp, 'missing': missing})
        else:
            try:
                payloads = [json.loads(path.read_text()) for path in paths[:2]]
                hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths[:2]]
                if hashes[0] != hashes[1]:
                    errors.append({'date': stamp, 'error': 'JSON SHA-256 mismatch'})
                for payload in payloads:
                    if payload.get('date') != stamp:
                        errors.append({'date': stamp, 'error': 'JSON date mismatch'})
                    for layer in ('core_items', 'deep_items', 'evidence_items'):
                        if not payload.get(layer) or any(not item.get('direction_id') for item in payload[layer]):
                            errors.append({'date': stamp, 'error': f'{layer} empty or missing direction'})
                reports.append({'date': stamp, 'sha256': hashes[0]})
            except (ValueError, OSError) as exc:
                errors.append({'date': stamp, 'error': str(exc)})
        day += timedelta(days=1)
    opener = build_opener(ProxyHandler({}))
    for endpoint in ('/api/health', '/api/reports/latest', '/'):
        try:
            with opener.open(base_url.rstrip('/') + endpoint, timeout=10) as response:
                body = response.read()
                if endpoint == '/api/reports/latest':
                    latest = json.loads(body)
                    if latest.get('date') != end:
                        errors.append({'endpoint': endpoint, 'expected': end, 'actual': latest.get('date')})
        except Exception as exc:
            errors.append({'endpoint': endpoint, 'error': str(exc)})
    return {'status': 'failed' if errors else 'ok', 'start': start, 'end': end, 'reports': reports, 'errors': errors}


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start')
    parser.add_argument('--end', default=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat())
    parser.add_argument('--project', type=Path, default=root / '.info_radar/published')
    parser.add_argument('--runtime', type=Path, default=Path.home() / 'Library/Application Support/InfoRadar/published')
    parser.add_argument('--vault', type=Path, default=Path.home() / 'Documents/Obsidian/Supcon/信息雷达')
    parser.add_argument('--base-url', default='http://127.0.0.1:8787')
    args = parser.parse_args()
    result = check_delivery(args.start or args.end, args.end, args.project, args.runtime, args.vault, args.base_url)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(result['status'] != 'ok')
