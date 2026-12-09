"""Cache GBIF candidate matches for every distinct source identification."""
import argparse
import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

ENDPOINT = 'https://api.gbif.org/v1/species/match'
MISSING = {'', 'null', 'não identificado', 'nao identificado', 'não identificada'}
QUALIFIER = re.compile(r'\b(?:spp?|cf|aff)\b\.?', re.I)


def atomic(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def prepare(name):
    if name.lower() in MISSING:
        return '', 'no_scientific_identification'
    qualifier = QUALIFIER.search(name)
    if qualifier:
        if name[:qualifier.start()].strip().count(' ') > 0:
            return '', 'qualified_name_requires_review'
        name = name[:qualifier.start()].strip()
    if not re.fullmatch(r'[A-Za-z][A-Za-z-]*(?: [A-Za-z][A-Za-z-]*){0,2}', name):
        return '', 'verbatim_requires_review'
    return name[0].upper() + name[1:], ''


def lookup(name):
    query = ENDPOINT + '?' + urlencode({'name': name, 'kingdom': 'Animalia', 'strict': 'true'})
    for attempt in range(3):
        try:
            with urlopen(query, timeout=13) as result:
                return {'source': query, 'response': json.load(result)}
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            if attempt < 2:
                time.sleep(1 + 2 * attempt)
    return {'source': query, 'error': 'network_or_service_failure'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fauna', type=Path)
    parser.add_argument('cache', type=Path)
    args = parser.parse_args()
    with args.fauna.open(encoding='utf-8-sig') as handle:
        names = sorted({r['OK_NCientifico'].strip() for r in csv.DictReader(handle, delimiter=';')})
    queries = sorted({prepare(name)[0] for name in names} - {''})
    cache = json.loads(args.cache.read_text()) if args.cache.exists() else {}
    remaining = [name for name in queries if not cache.get(name, {}).get('response')]
    print(f'{len(names)} identifications, {len(remaining)} queries', flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0, len(remaining), 50):
            for name, result in zip(remaining[start:start + 50], pool.map(lookup, remaining[start:start + 50])):
                cache[name] = result
            atomic(args.cache, cache)
            print(f'{min(start + 50, len(remaining))}/{len(remaining)}', flush=True)


if __name__ == '__main__':
    main()
