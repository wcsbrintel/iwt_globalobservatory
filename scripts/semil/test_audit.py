from datetime import date
import unittest

from shapely.geometry import box

from audit import cross_candidates, eligibility, geography_lookup, meliponini, normalize_place, source_day, taxon_record
from conservation_evidence import cms_index, lookup
from project import project


class AuditTests(unittest.TestCase):
    def test_place_and_date_normalization(self):
        self.assertEqual(normalize_place('MOGI-GUAÇU'), normalize_place('Mogi Guaçu'))
        self.assertEqual(normalize_place('SÃO PAULO (CBRN/NFM4)'), normalize_place('São Paulo'))
        self.assertEqual(source_day('05/02/2025 11:00:00'), '2025-02-05')
        self.assertIsNone(source_day('2025-02-30'))

    def test_municipality_drives_spatial_review(self):
        geo = geography_lookup({'1': ('São Paulo', box(-48, -25, -46, -22))})
        self.assertEqual(geo('1', 'São Paulo', -23, -47, True, '')[:2], ('municipal_seat_approximate', True))
        self.assertEqual(geo('1', 'São Paulo', -20, -45, False, '')[:2], ('outside_declared_municipality', False))
        self.assertEqual(geo('1', 'Campinas', -23, -47, False, '')[0], 'municipal_code_or_name_review')
        self.assertEqual(geo('1', 'São Paulo', None, None, False, '')[0], 'missing_or_invalid_coordinates')

    def test_scope_preserves_uncertainty(self):
        row = {'multa_cancelada':'False', 'triagem':'candidato', 'regra':'E01'}
        self.assertEqual(eligibility(row, [], 'TER EM CATIVEIRO', '')[0], 'candidate')
        self.assertEqual(eligibility(row, [{'scientific_name':'Canis familiaris'}], 'TER EM CATIVEIRO', '')[0], 'excluded')
        self.assertEqual(eligibility({**row, 'regra':'E07'}, [], 'VENDER OU...', '')[0], 'review')
        self.assertEqual(meliponini('Tetragonisca angustula', 'jataí'), 'taxonomic_name')
        self.assertEqual(meliponini('', '', 'DANIFICAR NINHO'), 'generic_reference_review')

    def test_fuzzy_matches_do_not_become_accepted_or_upgrade_genus(self):
        observed = {'common': {'teste'}, 'groups': {'Fauna'}, 'items': 1}
        raw = {'kingdom':'Animalia', 'status':'ACCEPTED', 'rank':'SPECIES', 'canonicalName':'Plebeia minima', 'usageKey':1}
        for kind in ('EXACT', 'FUZZY'):
            row = taxon_record('Plebeia sp.', observed, {}, {'Plebeia': {'response':{**raw,'matchType':kind}}},
                               date(2026,12,8).isoformat())
            self.assertIsNone(row['accepted'])

    def test_near_date_dedup_requires_a_species_match(self):
        candidates = {('sao paulo', '2025-01-01'): [('IBAMA','a','fact',{'amazona aestiva'},{2}),
            ('OSINT','b','occurrence',set(),set())]}
        result = cross_candidates(candidates, 'São Paulo', '2025-01-02',
                                  [{'scientific_name':'Amazona aestiva','quantity':2}], {})
        self.assertEqual([r['id'] for r in result], ['a'])
        self.assertEqual(result[0]['resolution'], 'review')

    def test_cms_higher_taxon_is_evidence_with_its_qualifier(self):
        index = cms_index('Convention on MSC  Appendix II\n'
                          '   Accipitridae   A. spp. (only European populations)\n')
        row = {'original':'Buteo buteo','accepted':'Buteo buteo','hierarchy':{'family':'Accipitridae'}}
        self.assertEqual(lookup(row, index)[0]['match_kind'], 'higher_taxon')
        self.assertIn('only European populations', lookup(row, index)[0]['line'])


    def test_public_projection_omits_internal_identifiers_and_requires_eligibility(self):
        raw = {'id':'SEMIL-SP-1', 'municipality':'São Paulo','date_source_utc':'2026-08-01',
               'date_basis':'notice','description_en':'Legal label','description_es':'Clasificación',
               'legal_description_pt':'Rótulo legal','eligibility_status':'candidate','latitude':None,
               'longitude':None,'geographic_precision':'outside_declared_municipality','seizure_items':[],
               'notice':'private','process_detail_id':'private','date_raw_ms':'private'}
        with self.assertRaises(ValueError):
            project(raw, 'event-1', {}, {})
        result = project({**raw,'eligibility_status':'eligible'}, 'event-1', {}, {})
        self.assertTrue({'notice','process_detail_id','date_raw_ms'}.isdisjoint(result))
        self.assertEqual(result['publication_status'], 'approved')


if __name__ == '__main__':
    unittest.main()
