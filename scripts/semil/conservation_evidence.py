"""Index the official appendices as documentary evidence for manual reconciliation."""
import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

CITES = 'https://cites.org/sites/default/files/eng/app/2026/E-Appendices-2026-03-05.pdf'
CMS = 'https://www.cms.int/sites/default/files/basic_page_documents/revised-appendices_cop15_e.pdf'
IUCN = 'https://www.iucnredlist.org/assessment/updates'
IUCN_DWCA = 'https://doi.org/10.15468/0qnb58'
CATEGORIES = {'Extinct': 'EX', 'Extinct in the Wild': 'EW', 'Critically Endangered': 'CR',
              'Endangered': 'EN', 'Vulnerable': 'VU', 'Near Threatened': 'NT',
              'Least Concern': 'LC', 'Data Deficient': 'DD', 'Lower Risk/conservation dependent': 'LR/cd'}
SCIENCE = re.compile(r'^[A-Z][a-z-]+ [a-z][a-z-]+(?: [a-z][a-z-]+)?$')

TAXON = re.compile(r'^([A-Z][a-zA-Z-]+(?: [a-z][a-z-]+){0,2})\b')
HIGHER = re.compile(r'^([A-Z][a-zA-Z-]+) spp\.')
CMS_HEADER = re.compile(r'Appendix (II|I)\s*$')
CITES_HEADER = re.compile(r'^\s*I\s+II\s+III\s*$')


def evidence(index, name, source, version, appendix, page, kind, line):
    index[name.casefold()].append({
        'source': source, 'version': version, 'appendix': appendix, 'page': page,
        'match_kind': kind, 'line': line.strip()
    })


def cites_index(raw):
    index = defaultdict(list)
    for page_no, page in enumerate(raw.split('\f'), 1):
        if page_no < 3:
            continue
        lines = page.splitlines()
        head = next((i for i, line in enumerate(lines) if CITES_HEADER.fullmatch(line)), None)
        if head is None:
            continue
        starts = [m.start() for m in re.finditer(r'\bI{1,3}\b', lines[head])]
        a, b, c = starts
        boundary1, boundary2 = (a+b)/2, (b+c)/2
        for line in lines[head + 1:]:
            for cell in re.finditer(r'(?<!\S)\S.*?(?= {2,}|$)', line):
                start, content = cell.start(), cell.group()
                # The leftmost cell contains labels and classification headers.
                if start < 12:
                    continue
                band = 'III' if start >= boundary2 else 'II' if start >= boundary1 else 'I'
                higher = HIGHER.match(content)
                name = TAXON.match(content)
                if higher:
                    evidence(index, higher[1], CITES, '2026-03-05', band, page_no, 'higher_taxon', content)
                elif name and len(name[1].split()) >= 2 and not name[1].split()[0].isupper():
                    evidence(index, name[1], CITES, '2026-03-05', band, page_no, 'named_taxon', content)
    return index


def cms_index(raw):
    index = defaultdict(list)
    for page_no, page in enumerate(raw.split('\f'), 1):
        lines = page.splitlines()
        appendix = next((m[1] for line in lines[:6] if (m := CMS_HEADER.search(line))), None)
        if not appendix:
            continue
        for line in lines:
            parts = re.split(r'\s{2,}', line.strip())
            if line == line.lstrip() or not parts:
                continue
            entry = parts[-1]
            higher = HIGHER.match(entry)
            abbreviate = re.match(r'^([A-Z][a-z]?)\. spp\.', entry)
            name = TAXON.match(entry)
            if higher:
                evidence(index, higher[1], CMS, '2026-06-27', appendix, page_no, 'higher_taxon', entry)
            elif abbreviate and len(parts) == 2 and parts[0].startswith(abbreviate[1]) and parts[0].endswith('idae'):
                evidence(index, parts[0], CMS, '2026-06-27', appendix, page_no, 'higher_taxon', line)
            elif name and len(name[1].split()) >= 2 and not name[1].split()[0].isupper():
                evidence(index, name[1], CMS, '2026-06-27', appendix, page_no, 'named_taxon', entry)
    return index


def lookup(row, index):
    names = {row['original'], row.get('accepted') or ''}
    ancestors = set(row['hierarchy'].values())
    hits = []
    for name in names | ancestors:
        for h in index.get(name.casefold().strip(), []):
            if h['match_kind'] == 'higher_taxon' or name in names:
                hits.append(h)
    # Also identify population/subspecies records for an identified species.
    for name in names:
        if len(name.split()) == 2:
            for key in index:
                if key.startswith(name.casefold() + ' '):
                    hits.extend(index[key])
    return [dict(x) for x in sorted({tuple(hit.items()) for hit in hits})]


def iucn_checklist(path, names):
    """Read the IUCN publisher's Darwin Core archive and keep global assessments only."""
    names = {n.casefold() for n in names if n and SCIENCE.fullmatch(n)}
    matches = defaultdict(set)
    all_accepted = {}
    with ZipFile(path) as file:
        citation = file.read('eml.xml').decode()
        version = re.search(r'Version (\d{4}-\d+)', citation)[1]
        with io.TextIOWrapper(file.open('taxon.txt')) as text:
            for r in csv.reader(text, delimiter='\t', quoting=csv.QUOTE_NONE):
                if len(r) < 16 or r[2] != 'ANIMALIA':
                    continue
                if r[12] == 'accepted' and r[10] in {'species', 'subspecies'} and r[7] and r[8]:
                    name = ' '.join(n for n in (r[7], r[8], r[11]) if n)
                    all_accepted[r[0]] = {'accepted': name, 'rank': r[10].upper(), 'source': r[15],
                                          'reference': r[14], 'taxon_id': r[0],
                                          'hierarchy': {key: value.title() for key, value in zip(
                                              ('kingdom','phylum','class','order','family','genus'), r[2:8]) if value}}
                    if name.casefold() in names:
                        matches[name.casefold()].add(r[0])
                elif r[12] == 'synonym' and r[9] and r[13]:
                    name = r[1].removesuffix(r[9]).strip().casefold()
                    if name in names:
                        matches[name].add(r[13])
        relevant_ids = set().union(*matches.values())
        categories = defaultdict(set)
        with io.TextIOWrapper(file.open('distribution.txt')) as text:
            for r in csv.reader(text, delimiter='\t', quoting=csv.QUOTE_NONE):
                if len(r) > 5 and r[0] in relevant_ids and r[2] == 'Global' and r[5] in CATEGORIES:
                    categories[r[0]].add(CATEGORIES[r[5]])
    found = {}
    for name, ids in matches.items():
        entries = [{**all_accepted[i], 'categories': sorted(categories[i]), 'archive_version': version}
                   for i in sorted(ids) if i in all_accepted]
        if entries:
            found[name] = entries
    return version, found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('audit', 'cites', 'cms'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--iucn-archive', type=Path)
    args = parser.parse_args()
    from audit import GROUPS, write_json
    taxon = json.loads((args.audit/'catalogo_taxonomico.json').read_text())
    target = args.audit/'catalogo_conservacao.json'
    conservation = json.loads(target.read_text())
    indices = {'cites': cites_index(args.cites.read_text()), 'cms': cms_index(args.cms.read_text())}
    statuses = defaultdict(Counter)
    checked_version, assessments = None, {}
    if args.iucn_archive:
        names = {n for t in taxon for n in (t['original'],t['accepted'])}
        checked_version, assessments = iucn_checklist(args.iucn_archive, names)
    for t, row in zip(taxon, conservation, strict=True):
        if t['original'] != row['original']:
            raise ValueError('Taxonomic/conservation catalogue mismatch')
        entries = assessments.get((t['accepted'] or t['original']).casefold(), [])
        entries = entries or assessments.get(t['original'].casefold(), [])
        if entries:
            row['iucn']['archive_assessments'] = entries
        if len(entries) == 1 and t['status'] != 'authority_conflict':
            assessment = entries[0]
            if not t['accepted'] and t['status'] in {'gbif_query_pending','gbif_approximate_or_no_match'}:
                t['accepted'] = row['accepted'] = assessment['accepted']
                t['hierarchy'], t['rank'] = assessment['hierarchy'], assessment['rank']
                t['fauna_group'] = GROUPS.get(t['hierarchy'].get('class'))
                t['iucn_taxon_id'], t['source'] = assessment['taxon_id'], IUCN_DWCA
                t['status'] = 'iucn_archive_name_match'
            if len(assessment['categories']) == 1 and assessment['accepted'].casefold() == (t['accepted'] or '').casefold():
                row['iucn']['status'] = 'assessment_confirmed_in_archive'
                row['iucn']['assessment'] = {'category': assessment['categories'][0], 'source': assessment['source'],
                    'reference': assessment['reference'], 'archive_version': checked_version}
            elif assessment['categories']:
                row['iucn']['status'] = 'archive_name_or_rank_requires_review'
        elif len(entries) > 1:
            row['iucn']['status'] = 'archive_matches_require_taxonomic_review'
        elif checked_version:
            row['iucn']['archive_outcome'] = 'no_exact_assessment_in_archive'
        statuses['taxonomy'][t['status']] += 1
        for treaty, index in indices.items():
            matches = lookup(t, index)
            result = row[treaty]
            result['document_matches'] = matches
            if matches and result['status'] == 'not_verified':
                result['status'] = 'document_match_requires_annotation_review'
            if not matches:
                result['search_outcome'] = 'no_extracted_match_not_a_confirmed_absence'
        for scheme in ('cites', 'cms', 'iucn'):
            statuses[scheme][row[scheme]['status']] += 1
    write_json(target, conservation)
    write_json(args.audit/'catalogo_taxonomico.json', taxon)
    write_json(args.audit/'resumo_conservacao.json', {'counts': statuses,
        'reference_versions': {'cites_document': CITES, 'cms_document': CMS, 'iucn_updates': IUCN, 'iucn_archive': IUCN_DWCA, 'iucn_archive_version': checked_version},
        'limitation': 'PDF matches are screening evidence, including for named taxa; verify annotations, accepted taxonomy and effective dates.'})


if __name__ == '__main__':
    main()
