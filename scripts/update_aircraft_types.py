"""Update static/aircraft_types.json, the names of ICAO aircraft type codes.

Run it with `uv run scripts/update_aircraft_types.py`, then check `git diff`.
"""

import io
import json
import zipfile
from pathlib import Path

import httpx2

# Published under the Open Data Commons Attribution License (ODC-By).
DATABASE_URL = (
    'https://raw.githubusercontent.com/Mictronics/aircraft-database/'
    'main/indexedDB.zip'
)
OUTPUT = (
    Path(__file__).resolve().parent.parent / 'static' / 'aircraft_types.json'
)


def read_type_names(archive: bytes) -> dict[str, str]:
    """Names by type code, without the few codes that have no name."""
    with zipfile.ZipFile(io.BytesIO(archive)) as database:
        types = json.loads(database.read('types.json'))
    return {code: entry[0] for code, entry in sorted(types.items()) if entry[0]}


def main() -> None:
    response = httpx2.get(DATABASE_URL, timeout=60)
    response.raise_for_status()
    names = read_type_names(response.content)
    OUTPUT.write_text(
        json.dumps(names, indent=4) + '\n', encoding='utf-8', newline='\n'
    )
    print(f'Wrote {len(names)} aircraft types to {OUTPUT}')


if __name__ == '__main__':
    main()
