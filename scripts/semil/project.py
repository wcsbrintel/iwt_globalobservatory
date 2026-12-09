"""Generate a public-use SEMIL projection from explicitly approved audit rows."""
import argparse
import base64
import gzip
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from audit import AUTO, ITEM, write_json

SAFE_SEIZURE = ('scientific_name', 'common_name_pt', 'quantity', 'unit_source')


def approved_notices(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        approvals = {}
        for row in csv.DictReader(handle):
            if any(row[field] != 'verified' for field in ('geography', 'taxonomy', 'conservation',
                    'translation', 'eligibility', 'deduplication', 'privacy', 'date')):
                raise ValueError(f"Incomplete verification for {row['id']}")
            if not row['id'] or not row['canonical_event_id'].strip() or row['id'] in approvals:
                raise ValueError('Invalid or duplicate approval ID')
            approvals[row['id']] = row['canonical_event_id'].strip()
    if not approvals:
        raise ValueError('No approved rows')
    return approvals


def project(row, canonical, items, taxa):
    if row['eligibility_status'] != 'eligible' or not row['description_en'] or not row['description_es'] or row.get('translation_status') == 'machine_draft_for_review':
        raise ValueError(f"Update the audited eligibility and translations first: {row['id']}")
    if not row['date_source_utc']:
        raise ValueError(f"Approved notice requires a date: {row['id']}")
    latitude, longitude = row['latitude'], row['longitude']
    if row['geographic_precision'] in {'outside_declared_municipality', 'missing_or_invalid_coordinates',
                                       'municipal_code_or_name_review'} and (latitude is not None or longitude is not None):
        raise ValueError(f"Coordinates would misrepresent the declared locality: {row['id']}")
    seizure = []
    groups = set()
    for item_id in row['seizure_items']:
        item = items[item_id]
        taxon = taxa.get(item['scientific_name'].strip(), {})
        safe = {key: item[key] for key in SAFE_SEIZURE}
        if taxon.get('accepted'):
            safe['accepted_name'] = taxon['accepted']
        group = taxon.get('fauna_group')
        if group:
            groups.add(group)
        seizure.append(safe)
    return {
        'id': row['id'], 'institution': 'SEMIL-SP',
        'country': 'Brasil', 'uf': 'SP', 'municipality': row['municipality'],
        'date_source_utc': row['date_source_utc'], 'record_date': row.get('record_date') or row['date_source_utc'],
        'date_basis': row['date_basis'],
        'latitude': latitude, 'longitude': longitude, 'geographic_precision': row['geographic_precision'],
        'source_url': AUTO, 'legal_description_pt': row['legal_description_pt'], 'description_en': row['description_en'],
        'description_es': row['description_es'], 'fauna_groups': sorted(groups),
        'canonical_event_id': canonical, 'eligibility_status': 'eligible',
        'cross_source_dedup_status': 'verified', 'publication_status': 'approved',
        'description_type': 'legal_classification_not_fact_narrative', 'seizure_items': seizure, 'audit_flags': []
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('audit', 'approvals', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--compress', action='store_true', help='Store annual JSON in a gzip/base64 envelope')
    args = parser.parse_args()
    approval = approved_notices(args.approvals)
    if args.output.exists() and any(args.output.iterdir()):
        raise ValueError('Projection requires an empty destination')
    rows = []
    for path in sorted((args.audit/'annual').glob('semil-*.json')):
        batch = json.loads(path.read_text())
        rows.extend((batch['year'], row) for row in batch['records'] if row['id'] in approval)
    if set(row['id'] for _, row in rows) != set(approval):
        raise ValueError('Approved notice missing from dated annual audit')
    wanted_items = {i for _, row in rows for i in row['seizure_items']}
    with (args.audit/'itens_apreendidos.ndjson').open() as handle:
        items = {r['id']: r for line in handle if (r := json.loads(line))['id'] in wanted_items}
    taxa = {r['original']:r for r in json.loads((args.audit/'catalogo_taxonomico.json').read_text())}
    per_year = defaultdict(list)
    for year, row in rows:
        per_year[year].append(project(row, approval[row['id']], items, taxa))
    args.output.mkdir(exist_ok=True, parents=True)
    entries = []
    for year, approved in sorted(per_year.items()):
        path = args.output / f'semil-{year}.json'
        batch = {'schema_version':1, 'institution':'SEMIL-SP', 'year':year, 'records':approved}
        entry = {'year':year, 'file':path.name, 'records':len(approved)}
        if args.compress:
            contents = json.dumps(batch, ensure_ascii=False, separators=(',', ':')).encode()
            batch = {'gzip': base64.b64encode(gzip.compress(contents, mtime=0)).decode('ascii')}
            entry['encoding'] = 'gzip-base64'
        write_json(path, batch)
        entry['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append(entry)
    write_json(args.output/'manifest.json', {'schema_version':1, 'institution':'SEMIL-SP',
        'unit':'administrative_infraction_notice', 'status':'published', 'records':len(rows),
        'years':entries, 'sources':[AUTO, ITEM]})


if __name__ == '__main__':
    main()
