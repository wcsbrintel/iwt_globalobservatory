const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createHash, webcrypto} = require('node:crypto');
const official = require('../official-sources.js');
globalThis.crypto ||= webcrypto;

const url = 'https://example.invalid/official/semil/manifest.json';
const notice = (id, year, overrides = {}) => ({
  id, institution: 'SEMIL-SP', date_source_utc: year + '-08-12', audit_flags: [], seizure_items: [],
  publication_status: 'approved', eligibility_status: 'eligible',
  cross_source_dedup_status: 'verified', canonical_event_id: 'event-' + id, ...overrides
});

function fixture(years, status = 'published') {
  const batches = Object.fromEntries(Object.entries(years).map(([year, records]) => [
    'semil-' + year + '.json', JSON.stringify({schema_version: 1, institution: 'SEMIL-SP', year: +year, records})
  ]));
  const entries = Object.entries(batches).map(([file, content]) => ({
    file, year: +file.match(/\d+/)[0], records: JSON.parse(content).records.length,
    sha256: createHash('sha256').update(content).digest('hex')
  }));
  const manifest = {schema_version: 1, institution: 'SEMIL-SP', unit: 'administrative_infraction_notice',
    years: entries, records: entries.reduce((n, e) => n + e.records, 0), status};
  const fetched = [];
  const fetcher = async request => {
    const file = new URL(request).pathname.split('/').at(-1);
    fetched.push(file);
    return new Response(file === 'manifest.json' ? JSON.stringify(manifest) : batches[file]);
  };
  return {manifest, fetcher, batches, fetched, loader: official.sourceLoader(fetcher)};
}

test('selects annual shards by date and explicit year and reuses the validated shard', async () => {
  const f = fixture({1896: [notice('a', 1896)], 2035: [notice('b', 2035)]});
  const manifest = await f.loader.getManifest(url);
  const years = official.selectYears(manifest, {range: {start: '2029-06-03', end: '2040-01-01'}});
  assert.deepEqual(years, [2035]);
  assert.deepEqual(official.selectYears(manifest, {year: '1896', range: {start: '2000-01-01'}}), []);
  for (let i = 0; i < 2; i++) {
    assert.deepEqual((await f.loader.loadSource(url, {years})).records.map(r => r.id), ['b']);
  }
  assert.deepEqual(f.fetched, ['manifest.json', 'semil-2035.json']);
});

test('keeps staging rows private and requires explicit publication, eligibility and dedup approval', async () => {
  const rows = [notice('valid', 2026), notice('a', 2026, {publication_status: 'pending_review'}),
    notice('b', 2026, {eligibility_status: 'candidate'}), notice('c', 2026, {cross_source_dedup_status: 'review'})];
  const prod = fixture({2026: rows}), staging = fixture({2026: rows}, 'staging_only');
  assert.deepEqual((await prod.loader.loadSource(url)).records.map(r => r.id), ['valid']);
  await assert.rejects(staging.loader.loadSource(url), /not published/);
  assert.deepEqual(staging.fetched, ['manifest.json']);
  assert.equal((await staging.loader.loadSource(url, {allowStaging: true})).records.length, 4);
});

test('rejects traversal, conflicting manifest totals, corrupt files and cross-year duplicate IDs', async () => {
  const f = fixture({2025: [notice('dup', 2025)], 2026: [notice('dup', 2026)]});
  assert.throws(() => official.validateManifest({...f.manifest, records: 12}), /count mismatch/);
  assert.throws(() => official.validateManifest({...f.manifest, years: [{...f.manifest.years[0], file:'../p.json'}]}), /annual entry/);
  await assert.rejects(f.loader.loadSource(url), /across years/);
  const g = fixture({2026: [notice('a', 2026)]});
  const bytes = g.batches['semil-2026.json'];
  g.batches['semil-2026.json'] += ' ';
  await assert.rejects(g.loader.loadSource(url), /checksum mismatch/i);
  g.batches['semil-2026.json'] = bytes;
  assert.equal((await g.loader.loadSource(url)).records.length, 1);
});

test('loads explicitly published SEMIL review notices only through the review view', async () => {
  const row = notice('review-a', 2026, {publication_status: 'published_review',
    eligibility_status: 'review', cross_source_dedup_status: 'pending', canonical_event_id: null});
  const f = fixture({2026: [row]});
  f.manifest.view = 'review';
  await assert.rejects(f.loader.loadSource(url), /publication view/);
  assert.deepEqual((await f.loader.loadSource(url, {reviewOnly: true})).records, [row]);
  assert.deepEqual(official.uniqueEvents([row]), []);
  const staging = fixture({2026: [row]}, 'staging_only');
  staging.manifest.view = 'review';
  await assert.rejects(staging.loader.loadSource(url, {reviewOnly: true, allowStaging: true}), /publication view/);
  const bad = fixture({2026: [{...row, canonical_event_id: 'confirmed'}]});
  bad.manifest.view = 'review';
  await assert.rejects(bad.loader.loadSource(url, {reviewOnly: true}), /review record/);
});

test('combines approved documents with the same canonical event ID', () => {
  const documents = ['semil-a', 'ibama-b'].map(id => notice(id, 2026, {canonical_event_id: 'shared'}));
  assert.equal(official.uniqueEvents(documents).length, 1);
  assert.equal(official.uniqueEvents(documents)[0].documents.length, 2);
});

test('registry requires localized labels and an identified manifest for published sources', () => {
  const institutions = [{id:'semil-sp', status:'staging_only', labels:{pt:'SEMIL', en:'SEMIL', es:'SEMIL'}}];
  assert.deepEqual(official.validateRegistry({schema_version: 1, institutions}), institutions);
  assert.throws(() => official.validateRegistry({schema_version: 1, institutions:[{...institutions[0], status:'published'}]}));
});

test('combined occurrence totals retain separate documents for source selection and export', () => {
  const vm = require('node:vm');
  const fs = require('node:fs');
  const window = {};
  vm.runInNewContext(fs.readFileSync(require.resolve('../globe-data.js'), 'utf8'), {window});
  const osint = [{id:'osint-row', case_id:'canonical', lat:1, lng:2}];
  const official = [{id:'semil-a', canonicalEventId:'canonical', lat:1, lng:2},
    {id:'ibama-b', lat:1, lng:2}, {id:'semil-b', canonicalEventId:'ibama-b', lat:1, lng:2},
    {id:'semil-review', officialReview:true, lat:1, lng:2}];
  const view = window.GlobeData;
  assert.deepEqual(Array.from(view.mappedRecords(osint, official), row => row.id),
    ['osint-row','semil-a','ibama-b','semil-b','semil-review']);
  assert.deepEqual(Array.from(view.uniqueEvents(view.mappedRecords(osint, official)), row => row.id),
    ['osint-row','ibama-b']);
  assert.equal(view.uniqueEvents(official.slice(0, 1))[0].id, 'semil-a');
});

test('verifies and reads gzip annual files alongside plain JSON files', async () => {
  const {gzipSync} = require('node:zlib');
  const f = fixture({2025:[notice('plain',2025)],2026:[notice('compressed',2026)]});
  const file = 'semil-2026.json';
  f.batches[file] = JSON.stringify({gzip:gzipSync(f.batches[file]).toString('base64')});
  Object.assign(f.manifest.years[1], {encoding:'gzip-base64', sha256:createHash('sha256').update(f.batches[file]).digest('hex')});
  assert.deepEqual((await f.loader.loadSource(url)).records.map(r => r.id), ['plain','compressed']);
  f.batches[file] += ' ';
  await assert.rejects(official.sourceLoader(f.fetcher).loadSource(url), /checksum mismatch/i);
});
