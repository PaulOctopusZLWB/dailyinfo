import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('delivery', Path(__file__).parents[1] / 'ops/bin/check-delivery.py')
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)


class Response:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps(self.value).encode()


class Reader:
    def __init__(self, latest):
        self.latest = latest

    def open(self, url, timeout):
        return Response({'date': self.latest} if url.endswith('/latest') else {'status': 'ok'})


def setup_reports(tmp_path, monkeypatch, latest='2026-09-14'):
    folders = [tmp_path / name for name in ('project', 'runtime', 'vault')]
    for folder in folders:
        folder.mkdir()
    payload = {
        'date': '2026-09-14',
        **{layer: [{'direction_id': 'temporal'}] for layer in ('core_items', 'deep_items', 'evidence_items')},
    }
    for folder in folders[:2]:
        (folder / '2026-09-14.json').write_text(json.dumps(payload))
    (folders[2] / '2026-09-14 信息雷达.md').write_text('snapshot')
    monkeypatch.setattr(delivery, 'build_opener', lambda *args: Reader(latest))
    return folders


def test_health_ok_does_not_hide_stale_latest(tmp_path, monkeypatch):
    folders = setup_reports(tmp_path, monkeypatch, '2026-09-09')
    result = delivery.check_delivery('2026-09-14', '2026-09-14', *folders, 'http://reader')
    assert result['status'] == 'failed'
    assert result['errors'][0]['actual'] == '2026-09-09'


def test_missing_history_is_not_hidden_by_current_report(tmp_path, monkeypatch):
    folders = setup_reports(tmp_path, monkeypatch)
    result = delivery.check_delivery('2026-09-13', '2026-09-14', *folders, 'http://reader')
    assert result['status'] == 'failed'
    assert result['errors'][0]['date'] == '2026-09-13'


def test_different_runtime_copy_fails(tmp_path, monkeypatch):
    folders = setup_reports(tmp_path, monkeypatch)
    path = folders[1] / '2026-09-14.json'
    path.write_text(path.read_text() + '\n')
    result = delivery.check_delivery('2026-09-14', '2026-09-14', *folders, 'http://reader')
    assert any(error.get('error') == 'JSON SHA-256 mismatch' for error in result['errors'])


def test_matching_delivery_passes(tmp_path, monkeypatch):
    folders = setup_reports(tmp_path, monkeypatch)
    assert delivery.check_delivery('2026-09-14', '2026-09-14', *folders, 'http://reader')['status'] == 'ok'
