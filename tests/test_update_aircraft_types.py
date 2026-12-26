import io
import json
import zipfile

import httpx2
import pytest

from scripts import update_aircraft_types


def database_zip(types: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as database:
        database.writestr('types.json', json.dumps(types))
    return buffer.getvalue()


@pytest.fixture
def output(monkeypatch, tmp_path):
    path = tmp_path / 'aircraft_types.json'
    path.write_text('old')
    monkeypatch.setattr(update_aircraft_types, 'OUTPUT', path)
    return path


def answer_with(monkeypatch, status: int, content: bytes) -> None:
    def get(url, **kwargs):
        return httpx2.Response(
            status, content=content, request=httpx2.Request('GET', url)
        )

    monkeypatch.setattr(update_aircraft_types.httpx2, 'get', get)


def test_update_writes_sorted_names_and_skips_unnamed_codes(
    monkeypatch, output
):
    types = {
        'B738': ['BOEING 737-800', 'L2J', 'M'],
        'GND': ['', 'V0-', '-'],
        'A320': ['AIRBUS A-320', 'L2J', 'M'],
    }
    answer_with(monkeypatch, 200, database_zip(types))

    update_aircraft_types.main()

    assert list(json.loads(output.read_text()).items()) == [
        ('A320', 'AIRBUS A-320'),
        ('B738', 'BOEING 737-800'),
    ]


def test_failed_download_keeps_the_current_table(monkeypatch, output):
    answer_with(monkeypatch, 404, b'not found')

    with pytest.raises(httpx2.HTTPStatusError):
        update_aircraft_types.main()

    assert output.read_text() == 'old'
