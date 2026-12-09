(function () {
'use strict';
const W = {
  pt: ['Instituições oficiais', 'Em auditoria', 'Erro ao carregar a seleção oficial. Tentar novamente.'],
  en: ['Official institutions', 'Under audit', 'Could not load the official selection. Try again.'],
  es: ['Instituciones oficiales', 'En auditoría', 'No se pudo cargar la selección oficial. Reintentar.']
};
const registryURL = new URL('official-sources-registry.json', document.currentScript.src).href;
const loader = window.OfficialSources;
const language = () => window.ObservatoryLanguage?.get() || 'en';
const words = () => W[language()] || W.en;
let entries = [], inputs = new Map(), selectedRows = [], refresh = () => {}, key = '', generation = 0;
let pending = Promise.resolve(), initializing, loadFailed = false, knownManifests = new Map();
const label = entry => entry.labels[language()] || entry.labels.en;
const selected = () => entries.filter(e => inputs.get(e.id)?.checked);
const legacySelected = () => !inputs.size || selected().some(e => e.status === 'legacy');
const active = () => document.getElementById('sourceIbama')?.checked === true;
const normalize = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

function adapt(document, entry) {
  const items = document.seizure_items.filter(item => item && typeof item === 'object');
  const taxonEntries = new Map();
  for (const item of items) {
    const name = item.accepted_name || item.scientific_name;
    if (name && !taxonEntries.has(normalize(name))) {
      taxonEntries.set(normalize(name), {name, key: normalize(name), common: item.common_name_pt});
    }
  }
  const date = document.record_date || document.date_source_utc;
  const group = document.fauna_groups?.length ? document.fauna_groups : ['Fauna não especificada'];
  const source = /^https:\/\//.test(document.source_url || '') ? document.source_url : '';
  const p = {
    date, municipality: document.municipality, uf: document.uf, country: document.country,
    description: document.legal_description_pt,
    geographic_precision: document.geographic_precision,
    notice: document.notice, type: document.legal_category_pt,
    seized_specimens: items.map(i => ({
      scientific_name: i.accepted_name || i.scientific_name,
      common_name: i.common_name_pt, quantity: i.quantity, unit: i.unit_source
    })),
    official: {reference: source},
    descriptions: {pt: document.legal_description_pt, en: document.description_en, es: document.description_es}
  };
  const id = document.canonical_event_id;
  return {
    id, case_id: id, institution: document.institution, sourceLabel: entry.labels, sourceType: 'ibama',
    eligibilityStatus: document.eligibility_status, dateBasis: document.date_basis || 'notice',
    country: document.country || 'Brasil', uf: document.uf || '', year: date.slice(0, 4), day: date, date,
    groups: group, modeGroup: '', lat: document.latitude, lng: document.longitude, p,
    taxa: [...taxonEntries.keys()], taxonEntries: [...taxonEntries.values()],
    search: normalize(JSON.stringify(p) + ' ' + items.map(i=>i.scientific_name).join(' ') + ' ' + Object.values(entry.labels).join(' '))
  };
}
function visibleRange() {
  const time = window.ObservatoryTime?.state();
  return time?.visible === 'b' ? time.comparison : time?.range;
}
function queue(force = false) {
  const sources = active() ? selected().filter(e => e.status === 'published') : [];
  const year = document.getElementById('year')?.value;
  const range = visibleRange();
  const next = JSON.stringify([sources.map(e => e.id), year, range]);
  if (!force && next === key) return pending;
  key = next;
  const token = ++generation;
  selectedRows = [];
  loadFailed = false;
  const retry = document.getElementById('officialSourceRetry');
  if (retry) retry.hidden = true;
  pending = Promise.all(sources.map(async entry => {
    const url = new URL(entry.manifest, registryURL).href;
    const manifest = await loader.getManifest(url);
    if (manifest.institution !== entry.institution) throw Error('Official institution mismatch');
    knownManifests.set(entry.id, manifest);
    const {records} = await loader.loadSource(url, {years: loader.selectYears(manifest, {year, range})});
    return records.map(row => ({row, entry}));
  })).then(sets => {
    if (token !== generation) return;
    const records = new Map();
    for (const {row, entry} of sets.flat()) {
      const r = adapt(row, entry), prior = records.get(r.id);
      if (!prior) {
        r.documents = [{institution: r.institution, id: row.id, notice: r.p.notice, url: r.p.official.reference}];
        records.set(r.id, r);
        continue;
      }
      prior.documents.push({institution: r.institution, id: row.id, notice: r.p.notice, url: r.p.official.reference});
      prior.groups = [...new Set(prior.groups.concat(r.groups))];
      const taxa = new Map(prior.taxonEntries.map(e => [e.key, e]));
      for (const taxon of r.taxonEntries) if (!taxa.has(taxon.key)) taxa.set(taxon.key, taxon);
      prior.taxonEntries = [...taxa.values()];
      prior.taxa = [...taxa.keys()];
      prior.search += ' ' + r.search;
    }
    selectedRows = [...records.values()];
    window.IbamaFauna?.addOfficialOptions();
    if (sources.length) refresh();
  }).catch(error => {
    if (token !== generation) return;
    loadFailed = true;
    if (retry) retry.hidden = false;
    console.warn('Additional official source unavailable', error);
    refresh();
  });
  return pending;
}
function localize() {
  const legend = document.getElementById('officialInstitutionsHeading');
  if (!legend) return;
  legend.textContent = words()[0];
  document.getElementById('officialSourceRetry').textContent = words()[2];
  for (const entry of entries) {
    document.getElementById('officialInstitutionLabel-' + entry.id).textContent =
      label(entry) + (entry.status === 'staging_only' ? ' · ' + words()[1] : '');
  }
}
function init(onChange) {
  refresh = onChange;
  if (initializing) return initializing;
  initializing = (async () => {
    const parent = document.getElementById('ibamaFilters');
    if (!parent) return;
    const response = await fetch(registryURL, {credentials: 'omit', cache:'no-cache', signal:AbortSignal.timeout(10000)});
    if (!response.ok) throw Error('Official registry HTTP ' + response.status);
    entries = loader.validateRegistry(await response.json());
    const section = document.createElement('fieldset'), legend = document.createElement('legend');
    section.className = 'ibama-state-filter';
    section.id = 'officialInstitutions';
    legend.id = 'officialInstitutionsHeading';
    section.append(legend);
    for (const entry of entries) {
      const wrapper = document.createElement('label'), input = document.createElement('input'), name = document.createElement('span');
      input.type = 'checkbox';
      input.id = 'officialInstitution-' + entry.id;
      input.checked = entry.status === 'legacy' || Boolean(entry.default_selected && entry.status === 'published');
      input.disabled = entry.status === 'staging_only';
      input.onchange = () => { window.IbamaFauna?.load(); queue(); refresh(); };
      name.id = 'officialInstitutionLabel-' + entry.id;
      wrapper.append(input, name);
      section.append(wrapper);
      inputs.set(entry.id, input);
    }
    const retry = document.createElement('button');
    retry.id = 'officialSourceRetry';
    retry.type = 'button';
    retry.hidden = true;
    retry.onclick = () => queue(true);
    section.append(retry);
    parent.prepend(section);
    window.ObservatoryLanguage?.subscribe(localize);
    localize();
    queue();
  })().catch(error => console.warn('Official registry unavailable', error));
  return initializing;
}
window.OfficialSourcesUI = Object.freeze({
  init, queue, legacySelected, rows: () => selectedRows, failed: () => loadFailed,
  hasAdditional: () => active() && selected().some(e => e.status === 'published'),
  years: () => selected().flatMap(e => knownManifests.get(e.id)?.years.map(a => a.year) || []),
  whenReady: async () => {
    await initializing;
    let request;
    do { request = queue(); await request; } while (request !== pending);
    return !loadFailed;
  }
});
})();
