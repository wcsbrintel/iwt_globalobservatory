'use strict';

function validateManifest(manifest) {
  if (manifest?.schema_version !== 1 || !manifest.institution ||
      manifest.unit !== 'administrative_infraction_notice' ||
      !Array.isArray(manifest.years) || !Number.isSafeInteger(manifest.records) || manifest.records < 0) {
    throw Error('Invalid official source manifest');
  }
  const years = new Set(), files = new Set();
  let count = 0;
  for (const entry of manifest.years) {
    if (!Number.isInteger(entry.year) || years.has(entry.year) ||
        !Number.isSafeInteger(entry.records) || entry.records < 0 ||
        (entry.encoding !== undefined && entry.encoding !== 'gzip-base64') ||
        !/^[\w-]+\.json$/.test(entry.file) || files.has(entry.file) || !/^[a-f0-9]{64}$/.test(entry.sha256)) {
      throw Error('Invalid annual entry');
    }
    years.add(entry.year);
    files.add(entry.file);
    count += entry.records;
  }
  if (count !== manifest.records) throw Error('Manifest count mismatch');
  return manifest;
}

function validateRegistry(data) {
  if (data?.schema_version !== 1 || !Array.isArray(data.institutions)) throw Error('Invalid official registry');
  const seen = new Set();
  for (const entry of data.institutions) {
    if (!/^[\w-]+$/.test(entry.id) || seen.has(entry.id) ||
        !['legacy', 'published', 'staging_only'].includes(entry.status) ||
        !['pt', 'en', 'es'].every(k => typeof entry.labels?.[k] === 'string' && entry.labels[k]) ||
        (entry.status === 'published' && (!entry.institution || !entry.manifest)) ||
        (entry.review_manifest !== undefined && (entry.id !== 'semil-sp' || entry.status !== 'published' ||
          entry.review_manifest !== 'official-data/semil-sp/review-manifest.json'))) {
      throw Error('Invalid institution entry');
    }
    seen.add(entry.id);
  }
  return data.institutions;
}

function validateBatch(data, manifest, entry) {
  if (data?.schema_version !== 1 || data.institution !== manifest.institution ||
      data.year !== entry.year || !Array.isArray(data.records) || data.records.length !== entry.records) {
    throw Error('Invalid annual dataset');
  }
  const ids = new Set();
  for (const row of data.records) {
    const date = row.record_date || row.date_source_utc;
    if (typeof row.id !== 'string' || !row.id || ids.has(row.id) || row.institution !== manifest.institution ||
        !Array.isArray(row.seizure_items) || !Array.isArray(row.audit_flags) ||
        !/^\d{4}-\d{2}-\d{2}$/.test(date) || Number(date.slice(0, 4)) !== entry.year ||
        Number.isNaN(Date.parse(date)) || new Date(date).toISOString().slice(0, 10) !== date) {
      throw Error('Invalid or duplicate official record');
    }
    ids.add(row.id);
  }
  return data.records;
}

function publicRecords(records) {
  return records.filter(row => row.publication_status === 'approved' && row.eligibility_status === 'eligible' &&
    row.cross_source_dedup_status === 'verified' && typeof row.canonical_event_id === 'string' && row.canonical_event_id.trim());
}

function reviewRecords(records) {
  return records.filter(row => row.publication_status === 'published_review' && row.eligibility_status === 'review' &&
    row.cross_source_dedup_status === 'pending' && row.canonical_event_id === null && row.seizure_items.length === 0);
}

function uniqueEvents(records) {
  const map = new Map();
  for (const row of publicRecords(records)) {
    const key = row.canonical_event_id;
    if (!map.has(key)) map.set(key, {canonical_event_id: key, documents: []});
    map.get(key).documents.push(row);
  }
  return [...map.values()];
}

function selectYears(manifest, {year, range} = {}) {
  const start = range?.start ? Number(range.start.slice(0, 4)) : -Infinity;
  const end = range?.end ? Number(range.end.slice(0, 4)) : Infinity;
  return manifest.years.map(e => e.year).filter(y => (!year || y === Number(year)) && y >= start && y <= end);
}

function sourceLoader(fetcher = globalThis.fetch, limit = 16) {
  const batches = new Map(), manifests = new Map();
  async function checkedFetch(url, cache) {
    const response = await fetcher(url, {credentials: 'omit', cache, signal: AbortSignal.timeout(30000)});
    if (!response.ok) throw Error('Official data HTTP ' + response.status);
    return response;
  }
  function memo(map, key, callback) {
    const promise = map.get(key) || callback().catch(error => {map.delete(key); throw error;});
    map.delete(key);
    map.set(key, promise);
    return promise;
  }
  function getManifest(url) {
    return memo(manifests, url, async () => validateManifest(await (await checkedFetch(url, 'no-cache')).json()));
  }
  function getBatch(base, manifest, entry) {
    const url = new URL(entry.file, base);
    url.searchParams.set('sha', entry.sha256);
    return memo(batches, url.href, async () => {
      const bytes = await (await checkedFetch(url.href, 'default')).arrayBuffer();
      if (!globalThis.crypto?.subtle) throw Error('SHA-256 verification unavailable');
      const actual = Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', bytes)),
        value => value.toString(16).padStart(2, '0')).join('');
      if (actual !== entry.sha256) throw Error('Checksum mismatch ' + entry.year);
      const payload = JSON.parse(new TextDecoder().decode(bytes));
      if (entry.encoding === 'gzip-base64') {
        if (typeof payload.gzip !== 'string') throw Error('Invalid compressed annual dataset');
        if (typeof DecompressionStream !== 'function') throw Error('Gzip decompression unavailable');
        const gzip = Uint8Array.from(atob(payload.gzip), byte => byte.charCodeAt(0));
        const stream = new Blob([gzip]).stream().pipeThrough(new DecompressionStream('gzip'));
        return validateBatch(await new Response(stream).json(), manifest, entry);
      }
      return validateBatch(payload, manifest, entry);
    });
  }
  async function loadSource(manifestUrl, {years = null, allowStaging = false, reviewOnly = false} = {}) {
    const base = new URL(manifestUrl, globalThis.location?.href).href;
    const manifest = await getManifest(base);
    if (manifest.status !== 'published' && !allowStaging) throw Error('Source is not published');
    if (reviewOnly !== (manifest.view === 'review') ||
        (reviewOnly && (manifest.institution !== 'SEMIL-SP' || manifest.status !== 'published'))) {
      throw Error('Invalid official publication view');
    }
    const selection = years && new Set(years);
    const entries = manifest.years.filter(e => !selection || selection.has(e.year)).sort((a,b) => a.year - b.year);
    const ids = new Set(), records = [];
    for (let offset = 0; offset < entries.length; offset += 3) {
      const group = await Promise.all(entries.slice(offset, offset + 3).map(e => getBatch(base, manifest, e)));
      for (const batch of group) for (const record of batch) {
        if (ids.has(record.id)) throw Error('Duplicate official ID across years');
        ids.add(record.id);
        records.push(record);
      }
    }
    while (batches.size > limit) batches.delete(batches.keys().next().value);
    if (reviewOnly) {
      const published = reviewRecords(records);
      if (published.length !== records.length) throw Error('Invalid official review record');
      return {manifest, records: published};
    }
    return {manifest, records: allowStaging ? records : publicRecords(records)};
  }
  return {getManifest, loadSource};
}

const loader = sourceLoader();
const officialSources = Object.freeze({
  validateManifest, validateRegistry, validateBatch, publicRecords, uniqueEvents, selectYears, sourceLoader,
  getManifest: loader.getManifest,
  loadSource: (url, options = {}) => options.fetcher ? sourceLoader(options.fetcher).loadSource(url, options) : loader.loadSource(url, options)
});
if (typeof window !== 'undefined') window.OfficialSources = officialSources;
if (typeof module !== 'undefined') module.exports = officialSources;
