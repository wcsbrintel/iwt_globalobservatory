# Official sources — staged integration

This branch adds a standalone dynamic annual data loader. The existing IBAMA layer, public interface and main branch remain untouched.

## Contract
Each institution supplies a schema_version 1 manifest with unit administrative_infraction_notice, institution, status, records and years (year, file, records, sha256). Annual files contain schema_version, institution, year and records. No hardcoded start/end year. SHA-256 and record counts are checked before loading.

Publication gate: only approved + eligible + verified cross-source dedup + canonical_event_id are returned in normal mode. Source documents remain separate from canonical events. Staging manifests are rejected unless allowStaging is explicitly true. Do not put unreviewed raw files in the public repository.

## SEMIL-SP pilot (2026-12-08 Manaus)
- 29,235 candidate autos, 64,864 linked seizure items, 555 distinct original taxonomic labels.
- 27,954 without listed automated flags; 1,281 with at least one flag.
- 2017–2026 in first lot; no temporal restriction on future ingestion.
- 0 approved for publication at this stage.
- Source legal classification is not a factual narrative; UNI is not necessarily a count of animals.
- Exact match of NumeroAuto + idProcDet; independent IDs preserved.
- Outstanding: geographic boundary check, dates/time zone, taxonomy, conservation, translation, cross-institution/OSINT dedup, UI adapters, KDE, charts and export integration tests.

Sources:
https://mapas.semil.sp.gov.br/server/rest/services/SIGAMGEO/FAUNA_APREENSAO_PUBLICO/MapServer/0
https://mapas.semil.sp.gov.br/server/rest/services/SIPAI/SIPAI_AIA_LocalOcorrencia_PUBLICO/MapServer/0

The data package is retained separately pending review; this branch only stages code.
