"""Rebuild the private SEMIL audit from the original exports and verified reference files."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import shapefile
from shapely import intersects_xy, make_valid, prepare
from shapely.geometry import shape

from match_taxonomy import prepare as taxon_query

IBGE = ('https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/'
        'malhas_municipais/municipio_2025/UFs/SP/SP_Municipios_2025.zip')
SEMIL = 'https://mapas.semil.sp.gov.br/server/rest/services/'
AUTO = SEMIL + 'SIPAI/SIPAI_AIA_LocalOcorrencia_PUBLICO/MapServer/0'
ITEM = SEMIL + 'SIGAMGEO/FAUNA_APREENSAO_PUBLICO/MapServer/0'
NOTICE_ZONE = ZoneInfo('America/Sao_Paulo')
BEE_GENERA = ('Aparatrigona Austroplebeia Camargoia Cephalotrigona Cleptotrigona Dactylurina '
              'Dolichotrigona Duckeola Frieseomelitta Geotrigona Heterotrigona Hypotrigona '
              'Lepidotrigona Lestrimelitta Leurotrigona Liotrigona Lisotrigona Meliplebeia '
              'Melipona Meliponula Meliwillea Nannotrigona Nogueirapis Oxytrigona Paratrigona '
              'Pariotrigona Partamona Plebeia Ptilotrigona Scaptotrigona Scaura Schwarziana '
              'Schwarzula Tetragona Tetragonisca Tetragonula Trichotrigona Trigona Trigonisca')
BEE_TAXON = re.compile(r'\b(?:meliponini|' + '|'.join(BEE_GENERA.lower().split()) + r')\b')
BEE_COMMON = re.compile(r'\b(?:jatais?|urucus?|mandacaias?|manda[gç]uais?|mirins?|tubunas?|'
                        r'jandairas?|irais?|guarupus?|aracuas?|canudos?|uru[cç]us?|boras?|'
                        r'mombucas?|guaraipos?|uru[pç]e[mn]s?|meliponicultura|abelhas? sem ferrao)\b')
BEE_GENERIC = re.compile(r'\b(?:abelhas?|colmeias?|enxames?|ninhos?|colonias?)\b')
DOMESTIC = {'canis familiaris', 'canis lupus familiaris', 'felis catus', 'bos taurus',
            'capra hircus', 'ovis aries', 'equus caballus', 'equus asinus',
            'gallus gallus domesticus', 'sus scrofa domesticus', 'anas platyrhynchos domesticus'}
NAME = re.compile(r'\b[A-Z][a-z-]+ [a-z][a-z-]{2,}\b')
RANK_WORDS = {'SPECIES': 2, 'SUBSPECIES': 3}
GROUPS = {'Aves':'Aves', 'Mammalia':'Mamíferos', 'Reptilia':'Répteis', 'Amphibia':'Anfíbios',
          'Actinopterygii':'Peixes', 'Chondrichthyes':'Peixes', 'Insecta':'Insetos',
          'Arachnida':'Aracnídeos', 'Gastropoda':'Invertebrados', 'Bivalvia':'Invertebrados',
          'Clitellata':'Invertebrados', 'Chilopoda':'Invertebrados'}
TAXONOMIC_DECISIONS = json.loads(Path(__file__).with_name('taxonomy_decisions.json').read_text())


def normalize(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD', value.lower())
                           if not unicodedata.combining(c)).split())


def normalize_place(value):
    text = normalize(value)
    text = re.sub(r' \(cbrn/nfm\d+\)$', '', text)
    text = re.sub(r"[´’']+", '', text).replace('-', ' ')
    aliases = {'luiz antonio': 'luis antonio', 'sao luis do paraitinga': 'sao luiz do paraitinga'}
    return aliases.get(text, text)


def source_day(value):
    if not isinstance(value, str):
        return None
    raw = value.strip()
    short = re.match(r'^(\d{2})/(\d{2})/(\d{4})(?:$|\s)', raw)
    if short:
        day, month, year = short.groups()
        raw = f'{year}-{month}-{day}'
    if re.match(r'^\d{4}-\d{2}-\d{2}', raw):
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except ValueError:
            return None
    return None


def nonempty(value):
    return isinstance(value, str) and normalize(value) not in {'', 'null', 'none', 'nan', '-'}


def rows(handle):
    return csv.DictReader(handle, delimiter=';')


def write_json(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + '\n')
    tmp.replace(path)


def day_ms(raw, zone=timezone.utc):
    try:
        return datetime.fromtimestamp(int(raw) / 1000, zone).date().isoformat()
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def getnum(raw):
    try:
        n = float(str(raw).replace(',', '.'))
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def boundaries(path):
    with shapefile.Reader(str(path), encoding='utf-8') as dataset:
        polygons = {}
        for item in dataset.iterShapeRecords():
            geometry = shape(item.shape.__geo_interface__)
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            prepare(geometry)
            polygons[str(item.record['CD_MUN'])] = (str(item.record['NM_MUN']), geometry)
    if len(polygons) != 645:
        raise ValueError(f'Expected 645 municipal polygons, got {len(polygons)}')
    return polygons


def geography_lookup(polygons):
    @cache
    def classify(code, municipality, lat, lon, seat, correction):
        ref = polygons.get(code)
        inside = None
        if ref and lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180:
            inside = bool(intersects_xy(ref[1], lon, lat))
        if not ref or normalize_place(ref[0]) != normalize_place(municipality):
            status = 'municipal_code_or_name_review'
        elif inside is None:
            status = 'missing_or_invalid_coordinates'
        elif not inside:
            status = 'outside_declared_municipality'
        elif seat:
            status = 'municipal_seat_approximate'
        elif 'centroide' in normalize(correction):
            status = 'source_centroid_approximate'
        else:
            status = 'inside_exactness_unverified'
        return status, inside, ref[0] if ref else None
    return classify


def base_index(path, ibama):
    result = defaultdict(list)
    case_list = json.loads(path.read_text())['cases']
    for row in case_list:
        if row.get('country') not in {'Brasil', 'Brazil'} or row.get('aggregate_operation') is True:
            continue
        municipality = normalize_place(re.split(r'\s+[–—-]\s+|,', row.get('location_label_pt') or '')[0])
        when = source_day(row.get('occurred_at')) or source_day(row.get('event_date'))
        if municipality and when:
            result[municipality, when].append(('OSINT', row['id'], 'occurrence',
                {normalize(n) for n in NAME.findall(str(row.get('taxon_text') or ''))}, set()))
    for file in sorted(ibama.glob('ibama-????.json')):
        for feature in json.loads(file.read_text())['features']:
            row = feature['properties']
            if row.get('uf') != 'SP':
                continue
            office = row.get('official', {})
            fact = source_day(office.get('fact_date'))
            when = fact or source_day(row.get('date'))
            if not when:
                continue
            items = [x for field in ('seized_specimens', 'seized_goods', 'species_referenced')
                     for x in (row.get(field) or []) if isinstance(x, dict)]
            names = {normalize(x.get('scientific_name') or '') for x in items} - {''}
            quantities = {getnum(x.get('quantity')) for x in items} - {None, 0}
            result[normalize_place(row.get('municipality') or ''), when].append(
                ('IBAMA', row['id'], 'fact' if fact else 'notice', names, quantities))
    return result


def cross_candidates(index, municipality, day, items, catalogue):
    if not day:
        return []
    place = normalize_place(municipality)
    names = set()
    for item in items:
        raw = item['scientific_name']
        entry = catalogue.get(raw.strip(), {})
        candidate = entry.get('accepted') or raw
        if NAME.fullmatch(candidate):
            names.add(normalize(candidate))
    quantities = {x['quantity'] for x in items} - {None, 0}
    days = [date.fromisoformat(day) + timedelta(days=offset) for offset in (0, -1, 1)]
    result = []
    for i, d in enumerate(days):
        for source, ref, basis, other_names, other_quantities in index.get((place, d.isoformat()), []):
            shared = sorted(other_names & names)
            if i and not shared:
                continue
            result.append({'source': source, 'id': ref, 'other_date': d.isoformat(), 'date_basis': basis,
                           'shared_species': shared, 'shared_quantity': sorted(quantities & other_quantities),
                           'resolution': 'review'})
    return result


def taxon_record(original, observed, old, lookup, checked_on):
    query, why = taxon_query(original)
    evidence = lookup.get(query, {})
    result = evidence.get('response', {})
    decision = TAXONOMIC_DECISIONS.get(original)
    rank = result.get('rank')
    canonical = result.get('canonicalName', '')
    synonym = result.get('status') == 'SYNONYM'
    exact = (result.get('matchType') == 'EXACT' and result.get('kingdom') == 'Animalia'
             and result.get('status') in {'ACCEPTED', 'SYNONYM'}
             and normalize(query) == normalize(canonical)
             and result.get('usageKey') and rank
             and len(query.split()) == RANK_WORDS.get(rank, 1))
    accepted = result.get('acceptedScientificName') if synonym else canonical
    if synonym:
        # GBIF v1 may supply only acceptedUsageKey. Do not promote a name without accepted nomenclature.
        accepted = accepted or result.get('species') if rank == 'SPECIES' else accepted
    if accepted and len(accepted.split()) > RANK_WORDS.get(rank, 1):
        accepted = ' '.join(accepted.split()[:RANK_WORDS.get(rank, 1)])
    if synonym and rank == 'SUBSPECIES' and result.get('acceptedUsageKey') == result.get('speciesKey'):
        accepted = result.get('species')
        accepted_rank = 'SPECIES'
    else:
        accepted_rank = rank
    previous = old.get('accepted')
    if not previous and accepted and exact:
        status = 'gbif_exact_accepted' if not synonym else 'gbif_exact_synonym'
    elif previous:
        status = 'prior_source_match' if not (exact and accepted and normalize(accepted) != normalize(previous)) else 'authority_conflict'
    else:
        status = why or ('gbif_approximate_or_no_match' if result else 'gbif_query_pending')
    final_name = (previous or accepted) if status in {'prior_source_match', 'gbif_exact_accepted', 'gbif_exact_synonym'} else None
    if decision:
        final_name = decision['accepted']
        accepted_rank = decision['rank']
        status = 'manual_nomenclature_review'
    higher = accepted_rank and accepted_rank not in {'SPECIES', 'SUBSPECIES', 'VARIETY', 'FORM'}
    conservation = {}
    for convention in ('cites', 'cms', 'iucn'):
        previous_status = (old.get('conservation') or {}).get(convention)
        if previous_status:
            text = str(previous_status.get('verification') or '').lower()
            state = 'prior_evidence_requires_review' if 'pending' in text or status == 'authority_conflict' else 'prior_evidence'
        else:
            state = 'not_applicable_to_rank' if convention == 'iucn' and status != 'authority_conflict' and higher and (exact or decision) else 'not_verified'
        conservation[convention] = {'status': state, 'evidence': previous_status}
    matched = lookup.get(final_name, {}).get('response', {})
    classification = result if exact else matched if matched.get('matchType') == 'EXACT' and final_name else {}
    hierarchy = {k: classification[k] for k in ('kingdom', 'phylum', 'class', 'order', 'family', 'genus')
                 if k in classification}
    if decision and 'genus' in hierarchy:
        hierarchy['genus'] = final_name.split()[0]
    return {
        'original': original, 'common_names_original': sorted(observed['common']),
        'source_groups': sorted(observed['groups']), 'items': observed['items'],
        'accepted': final_name, 'synonym_of': final_name if synonym and exact else None,
        'status': status, 'rank': accepted_rank if exact or decision else None, 'name_review': decision,
        'identified_rank': rank if exact else (None if decision else rank),
        'hierarchy': hierarchy, 'fauna_group': GROUPS.get(hierarchy.get('class')),
        'domestic_or_conflicting_vernacular_review': normalize(original) in DOMESTIC or
          (status == 'manual_nomenclature_review' and len(observed['common']) > 1),
        'gbif_id': result.get('acceptedUsageKey', result.get('usageKey')) if exact and not decision else old.get('gbif_key'),
        'gbif_candidate': result if not exact or decision else None,
        'confidence': result.get('confidence'),
        'source': decision['source'] if decision else (evidence.get('source') or old.get('taxonomy_source')),
        'checked_on': checked_on if result or decision else old.get('checked_on'),
        'previous': old or None, 'conservation': conservation,
    }


def translation_dictionary(original, additions):
    out = {}
    counts = Counter()
    with ZipFile(original) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        for entry in manifest['years']:
            data = archive.read(entry['file'])
            if hashlib.sha256(data).hexdigest() != entry['sha256']:
                raise ValueError(f"Invalid source checksum: {entry['file']}")
            batch = json.loads(data)['records']
            if len(batch) != entry['records']:
                raise ValueError(f"Invalid source count: {entry['file']}")
            for row in batch:
                text, en, es = (row.get(k) for k in ('legal_description_pt', 'description_en', 'description_es'))
                if en and es:
                    key = normalize(text)
                    if key in out and out[key][:2] != [en, es]:
                        raise ValueError(f'Conflicting translations for {key}')
                    out[key] = [en, es, 'template_translation']
                counts['records'] += 1
                counts['items'] += len(row['seizure_items'])
                counts['translated' if en and es else 'pending'] += 1
    for action, verbs in {'CAÇAR': ('Hunting', 'Cazar'), 'UTILIZAR': ('Using', 'Utilizar'),
                          'MATAR': ('Killing', 'Matar'), 'APANHAR': ('Capturing', 'Capturar'),
                          'PERSEGUIR': ('Pursuing', 'Perseguir')}.items():
        for adjective, target in {'SILVESTRE': ('wild', 'silvestre'), 'NATIVA': ('native', 'nativa')}.items():
            for condition, qualifier in {
                'SEM AUTORIZAÇÃO DA AUTORIDADE COMPETENTE': ('without authorization from the competent authority', 'sin autorización de la autoridad competente'),
                'SEM LICENÇA DA AUTORIDADE COMPETENTE': ('without a license from the competent authority', 'sin licencia de la autoridad competente'),
                'SEM A DEVIDA PERMISSÃO DA AUTORIDADE COMPETENTE': ('without the required permission from the competent authority', 'sin el debido permiso de la autoridad competente'),
            }.items():
                for suffix in ('', '.'):
                    key = normalize(f'{action} ESPÉCIMES DA FAUNA {adjective} {condition}{suffix}')
                    out.setdefault(key, [f'{verbs[0]} specimens of {target[0]} fauna {qualifier[0]}{suffix}',
                                         f'{verbs[1]} especímenes de fauna {target[1]} {qualifier[1]}{suffix}', 'translated'])
    for key, value in additions.items():
        out[normalize(key)] = value
    with Path(__file__).with_name('translation_common.tsv').open() as handle:
        for entry in csv.DictReader(handle, delimiter='\t'):
            status = 'translated_truncated_source' if '...' in entry['pt'] else 'translated'
            out[normalize(entry['pt'])] = [entry['en'], entry['es'], status]
    return out, counts


def meliponini(scientific, common, textual=''):
    if BEE_TAXON.search(normalize(scientific)):
        return 'taxonomic_name'
    if BEE_COMMON.search(normalize(common + ' ' + textual)):
        return 'vernacular_or_management_candidate'
    if BEE_GENERIC.search(normalize(' '.join((scientific, common, textual)))):
        return 'generic_reference_review'
    return None


def source_item(raw):
    return {'id': raw['OBJECTID'], 'seizure_item_id': raw['IdApreensaoFauna'],
            'scientific_name': raw['OK_NCientifico'], 'common_name_pt': raw['OK_ncomum'],
            'group_source': raw['OK_Grupo'], 'order_source': raw['OK_Ordem'], 'type_source': raw['OK_Tipo'],
            'quantity': getnum(raw['OK_QtdApreendida']), 'quantity_original': raw['OK_QtdApreendida'],
            'unit_source': raw['OK_Unidade'], 'date_source_utc': day_ms(raw['datInfracao']),
            'date_raw_ms': raw['datInfracao'], 'municipality_source': raw['OK_Municipio'],
            'municipality_ibge_source': raw['CodIBGE'],
            'latitude_source': getnum(raw['AIA_Lat']), 'longitude_source': getnum(raw['AIA_Long']),
            'municipal_seat_source': raw['Sede']}


def eligibility(review, items, description, category):
    if review['multa_cancelada'] == 'True':
        return 'review', 'administrative_cancellation'
    if items and all(normalize(x['scientific_name']) in DOMESTIC for x in items):
        return 'excluded', 'exclusively_domestic_linked_items'
    text = normalize(description)
    if re.match(r'^(?:entrega voluntaria|resgate de fauna|resgate de animais)\b', text):
        return 'excluded', 'rescue_or_voluntary_surrender_label'
    if review['regra'] == 'E04':
        return 'review', 'professional_hunting_scope_requires_evidence'
    if review['regra'] == 'E07' or '...' in text or '…' in text:
        return 'review', 'mixed_or_truncated_enquadramento'
    if review['regra'] == 'E06' and not re.search(r'\b(?:pescar|exercer|praticar|realizar|exercicio|pratica)\b', text):
        return 'review', 'professional_fishing_activity_to_confirm'
    if review['triagem'] == 'candidato':
        return 'candidate', 'legal_classification_only'
    if review['triagem'] == 'fora_escopo_preliminar':
        return 'excluded', 'preliminary_legal_classification_outside_scope'
    return 'review', 'factual_evidence_required'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'initial', 'previous', 'gbif', 'ibge', 'cases', 'ibama', 'output'):
        parser.add_argument('--' + key, required=True, type=Path)
    parser.add_argument('--checked-on', required=True, type=date.fromisoformat)
    parser.add_argument('--draft-translations', type=Path)
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    annual = out / 'annual'
    annual.mkdir(exist_ok=True)
    originals = args.source
    previous = json.loads(args.previous.read_text())
    old = {r['original']: r for r in previous['records']}
    gbif = json.loads(args.gbif.read_text()) if args.gbif.exists() else {}
    translations, initial = translation_dictionary(args.initial, json.loads(
        Path(__file__).with_name('translation_additions.json').read_text()))
    if args.draft_translations:
        for text, translation in json.loads(args.draft_translations.read_text()).items():
            translations.setdefault(normalize(text), translation)
    boundary = geography_lookup(boundaries(args.ibge))
    cross = base_index(args.cases, args.ibama)
    summary = defaultdict(Counter)
    observed = defaultdict(lambda: {'common': set(), 'groups': set(), 'items': 0})
    item_map, item_by_auto = {}, defaultdict(list)
    extract = []
    with (originals / 'semil_fauna_apreendida.csv').open(encoding='utf-8-sig') as handle:
        for raw in rows(handle):
            item = source_item(raw)
            key = item['scientific_name'].strip()
            observed[key]['items'] += 1
            observed[key]['groups'].add(item['group_source'])
            if nonempty(item['common_name_pt']):
                observed[key]['common'].add(item['common_name_pt'])
            if item['id'] in item_map:
                raise ValueError('Duplicate item OBJECTID: ' + item['id'])
            item_map[item['id']] = item
            status, inside, ibge_name = boundary(item['municipality_ibge_source'], item['municipality_source'],
                                                 item['latitude_source'], item['longitude_source'],
                                                 item['municipal_seat_source'] == '1', '')
            item['geographic_status'], item['within_ibge_boundary'], item['ibge_name'] = status, inside, ibge_name
            summary['item_geography'][status] += 1
            scope = meliponini(item['scientific_name'], item['common_name_pt'], raw['ObjetoSIOPM'] + ' ' + raw['GrupoObjetoSIOPM'])
            if scope and scope != 'taxonomic_name' and normalize(item['order_source']) not in {'', 'null', 'hymenoptera'}:
                summary['meliponini_excluded_by_order'][item['order_source']] += 1
                scope = None
            if scope and '2006-01-01' <= (item['date_source_utc'] or '') <= '2026-12-31':
                extract.append({'record_type': 'seizure_item', 'scope': scope, **item,
                                'notice': raw['ProcessoExterno'], 'process_detail': raw['idProcDet']})
    catalogue = {k: taxon_record(k, observed[k], old.get(k, {}), gbif, args.checked_on.isoformat()) for k in sorted(observed)}
    write_json(out / 'catalogo_taxonomico.json', [{k: v for k, v in r.items() if k != 'conservation'}
                                               for r in catalogue.values()])
    write_json(out / 'catalogo_conservacao.json',
               [{'original': k, 'accepted': v['accepted'], **v['conservation']} for k, v in catalogue.items()])
    for k, r in catalogue.items():
        summary['taxonomy'][r['status']] += 1
        for convention, result in r['conservation'].items():
            summary[convention][result['status']] += 1
    with ZipFile(originals / 'semil_sp_auditoria_preliminar.zip') as audit:
        with io.TextIOWrapper(audit.open('cruzamento_apreensoes.csv'), encoding='utf-8-sig') as handle:
            with (out / 'itens_apreendidos.ndjson').open('w') as items_output:
                for rec in rows(handle):
                    item = item_map.pop(rec['OBJECTID'])
                    status = rec['status_cruzamento']
                    summary['item_link'][status] += 1
                    item.update({'link_status': status, 'notice': rec['ProcessoExterno'],
                                 'process_detail': rec['idProcDet']})
                    if status == 'par_exato_unico':
                        item_by_auto[rec['ProcessoExterno'], rec['idProcDet']].append(item)
                    items_output.write(json.dumps(item, ensure_ascii=False, separators=(',', ':')) + '\n')
        if item_map:
            raise ValueError('Items missing from the prior join')
        with io.TextIOWrapper(audit.open('triagem_autos.csv'), encoding='utf-8-sig') as handle:
            review = {r['OBJECTID']: r for r in rows(handle)}
    years, handles = Counter(), {}
    internal_pairs, ids, descriptions = defaultdict(list), set(), Counter()
    cross_file = (out / 'deduplicacao_candidatos.ndjson').open('w')
    geo_file = (out / 'auditoria_geografica.csv').open('w', newline='')
    elig_file = (out / 'auditoria_elegibilidade.csv').open('w', newline='')
    geo, elig = csv.writer(geo_file), csv.writer(elig_file)
    geo.writerow(['id', 'code_ibge', 'declared_municipality', 'ibge_municipality', 'lat_source', 'lon_source',
                  'in_declared_polygon', 'status', 'source_seat', 'source_correction'])
    elig.writerow(['id', 'rule_initial', 'classification_initial', 'status', 'reason', 'linked_items'])
    with (originals / 'semil_autos_fauna_pesca.csv').open(encoding='utf-8-sig') as handle:
        for i, raw in enumerate(rows(handle), 1):
            a = review.pop(raw['OBJECTID'])
            uid = 'SEMIL-SP-' + raw['OBJECTID']
            if uid in ids:
                raise ValueError('Duplicate notice OBJECTID: ' + uid)
            ids.add(uid)
            municipality, code = raw['Municipio'], raw['CodIBGE']
            lat, lon = getnum(raw['latCorrigida']), getnum(raw['lonCorrigida'])
            seat, correction = raw['Sede'] == '1', raw['CorrecaoGeorref']
            geographic, inside, ref_name = boundary(code, municipality, lat, lon, seat, correction)
            date_utc = day_ms(raw['DataInfracao'])
            record_date = day_ms(raw['DataInfracao'], NOTICE_ZONE)
            if date_utc != record_date:
                summary['date']['local_day_differs_from_utc'] += 1
            key = (raw['NumeroAuto'], raw['idProcDet'])
            linked = item_by_auto.pop(key, [])
            pt = raw['Infracao']
            eligibility_status, reason = eligibility(a, linked, pt, raw['TipoInfracao'])
            en, es, translated = translations.get(normalize(pt), [None, None, 'pending'])
            descriptions[pt] += 1
            candidates = cross_candidates(cross, municipality, record_date, linked, catalogue)
            if candidates:
                summary['dedup']['cross_records'] += 1
                for candidate in candidates:
                    cross_file.write(json.dumps({'semil_id': uid, **candidate}, ensure_ascii=False) + '\n')
                    summary['dedup'][candidate['source'] + '_pairs'] += 1
            for field in ('NumeroAuto', 'idProcDet', 'NumeroBoletim'):
                value = raw[field]
                if nonempty(value) and value not in {'0', '0000'}:
                    # Internal identifiers are used only to group; the export includes source row IDs.
                    internal_pairs[field, value].append(uid)
            flags = [k for k in ('data_revisar', 'auto_repetido', 'nis_repetido', 'multa_cancelada') if a[k] == 'True']
            if {normalize_place(x['municipality_source']) for x in linked if nonempty(x['municipality_source'])} - {normalize_place(municipality)}:
                flags.append('seizure_municipality_mismatch')
            if {x['date_source_utc'] for x in linked if x['date_source_utc']} - {date_utc}:
                flags.append('seizure_date_mismatch')
            yr = record_date[:4] if record_date else 'undated'
            batch = handles.get(yr)
            if batch is None:
                batch = handles[yr] = (annual / (yr + '.ndjson')).open('w')
            years[yr] += 1
            scope = meliponini('', '', raw['TipoInfracao'] + ' ' + pt)
            if scope and '2006-01-01' <= (record_date or '') <= '2026-12-31':
                extract.append({'record_type': 'notice_text', 'scope': scope, 'id': uid, 'notice': raw['NumeroAuto'],
                                'municipality_source': municipality, 'date_source_utc': date_utc, 'record_date': record_date,
                                'legal_description_pt': pt, 'eligibility_status': eligibility_status})
            record = {'id': uid, 'institution': 'SEMIL-SP', 'country': 'Brasil', 'uf': 'SP',
                      'municipality': municipality, 'municipality_ibge': code, 'date_source_utc': date_utc,
                      'date_raw_ms': raw['DataInfracao'], 'record_date': record_date,
                      'date_basis': 'official_infraction_date',
                      'latitude_source': lat, 'longitude_source': lon,
                      'latitude': lat if inside and geographic not in {'municipal_code_or_name_review'} else None,
                      'longitude': lon if inside and geographic not in {'municipal_code_or_name_review'} else None,
                      'geographic_precision': geographic, 'source_url': AUTO, 'seizure_source_url': ITEM,
                      'notice': raw['NumeroAuto'], 'process_detail_id': raw['idProcDet'],
                      'class': raw['ClasseInfracao'], 'legal_category_pt': raw['TipoInfracao'],
                      'legal_description_pt': pt, 'description_en': en, 'description_es': es,
                      'description_type': 'legal_classification_not_fact_narrative', 'translation_status': translated,
                      'eligibility_status': eligibility_status, 'eligibility_rule': a['regra'], 'eligibility_reason': reason,
                      'cross_source_dedup_status': 'candidate_for_review' if candidates else 'screened_not_verified',
                      'publication_status': 'pending_review', 'audit_flags': flags,
                      'seizure_items': [x['id'] for x in linked]}
            batch.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
            geo.writerow([uid, code, municipality, ref_name, lat, lon, inside, geographic, int(seat), correction])
            elig.writerow([uid, a['regra'], a['triagem'], eligibility_status, reason, len(linked)])
            summary['geography'][geographic] += 1
            summary['eligibility'][eligibility_status] += 1
            summary['preliminary'][a['triagem']] += 1
            summary['translation'][translated] += 1
            summary['audit_flags'].update(flags)
            if i % 1000 == 0:
                for file in [*handles.values(), cross_file, geo_file, elig_file]:
                    file.flush()
                write_json(out / 'checkpoint.json', {'records': i, 'years': years, 'counts': summary})
    for file in [*handles.values(), cross_file, geo_file, elig_file]:
        file.close()
    if review or item_by_auto:
        raise ValueError('Rows or exact item links left unmatched')
    with (out / 'deduplicacao_interna.ndjson').open('w') as handle:
        for (kind, _), members in internal_pairs.items():
            if len(members) > 1:
                summary['dedup'][kind + '_groups'] += 1
                handle.write(json.dumps({'kind': kind, 'document_ids': members, 'resolution': 'review'}) + '\n')
    for r in extract:
        if r['record_type'] == 'seizure_item':
            r['classification'] = 'item_record_only_eligibility_requires_notice'
        elif r['scope'] == 'generic_reference_review':
            r['classification'] = 'generic_legal_label_no_meliponini_evidence'
    write_json(out / 'meliponini_2006_2026.json', extract)
    write_json(out / 'dicionario_traducoes.json', [
        {'pt': text, 'records': count, 'en': values[0], 'es': values[1], 'status': values[2]}
        for text, count in descriptions.most_common()
        for values in [translations.get(normalize(text), [None, None, 'pending'])]
    ])
    index = []
    for yr, count in sorted(years.items()):
        if yr == 'undated':
            continue
        pred = annual / (yr + '.ndjson')
        path = annual / ('semil-' + yr + '.json')
        with pred.open() as inp, path.open('w') as handle:
            handle.write('{"schema_version":1,"institution":"SEMIL-SP","year":' + yr + ',"records":[')
            for i, line in enumerate(inp):
                handle.write((',' if i else '') + line.rstrip('\n'))
            handle.write(']}\n')
        index.append({'year': int(yr), 'records': count, 'file': path.name,
                      'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        pred.unlink()
    manifest = {'schema_version': 1, 'institution': 'SEMIL-SP', 'unit': 'administrative_infraction_notice',
                'status': 'staging_only', 'records': sum(x['records'] for x in index),
                'undated_records': years['undated'], 'years': index, 'sources': [AUTO, ITEM],
                'municipal_boundary': {'url': IBGE, 'sha256': hashlib.sha256(args.ibge.read_bytes()).hexdigest()},
                'calendar_basis': {'field': 'DataInfracao', 'zone': NOTICE_ZONE.key, 'source': AUTO + '?f=pjson'},
                'publication_ready': 0}
    write_json(annual / 'manifest.json', manifest)
    write_json(out / 'resumo.json', {'initial_lot': initial, 'full_notices': len(ids), 'full_items': sum(
        a['items'] for a in observed.values()), 'distinct_identifications': len(observed),
        'prior_taxonomy_summary': previous['summary'], 'legal_labels': len(descriptions),
        'years': years, 'counts': summary, 'meliponini': Counter(x['scope'] for x in extract)})


if __name__ == '__main__':
    main()
