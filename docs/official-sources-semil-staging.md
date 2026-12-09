# Integração SEMIL-SP

O seletor de instituições é compartilhado pelos modos mapa, globo e tela cheia. O arquivo official-sources-registry.json informa o nome em três idiomas e identifica fontes publicadas, em auditoria e adaptadores legados. A SEMIL-SP reúne 14.545 autos e 24.917 itens vinculados entre 2017 e 2026. A expansão foi conferida nas camadas oficiais de autos e itens. Cada ponto público representa o município do registro. O manifesto público está em official-data/semil-sp/manifest.json. O site também inclui a base revisada do IBAMA e as ocorrências OSINT.

O carregador consulta o manifesto de uma instituição selecionada, solicita apenas os anos que intersectam o recorte e confere SHA-256, identificação da instituição, data, contagens e unicidade. Com o filtro “Todo o período”, consulta os anos do manifesto. Os arquivos anuais já verificados são reaproveitados dentro da sessão. Entradas de manifesto com gzip-base64 contêm um JSON anual compactado. O carregador verifica o checksum do arquivo antes de descompactá-lo. O adaptador IBAMA mantém a leitura de seus arquivos legados, com os anos do manifesto nacional.

O seletor encaminha os eventos das novas instituições para os componentes de pontos oficiais, cards, minicards, busca, filtros, KDE, gráficos, inteligência prospectiva e exportação. Cada documento aprovado mantém o identificador e a consulta pela fonte. Documentos sobre a mesma ocorrência compartilham o identificador canônico usado nos totais consolidados. O XLSX inclui cada documento filtrado, o identificador canônico e os registros sem coordenadas. A classificação oficial aparece como enquadramento legal. Datas, modais e rotas seguem os dados disponíveis na fonte.

## Auditoria reproduzível

Os utilitários Python requerem Python 3.11 ou posterior, shapely 2.1 e pyshp 3. Extraia os arquivos originais num diretório de trabalho privado, fora de web/ e do repositório. A base normalizada, a auditoria integral e os resultados científicos são entregues separadamente.

1. Execute `python scripts/semil/match_taxonomy.py ARQUIVO_FAUNA CACHE_GBIF`. O cache guarda a evidência por consulta. Uma aproximação do GBIF permanece candidata à revisão.
2. Execute `python scripts/semil/audit.py --help` para obter os argumentos da auditoria. Ela combina a triagem anterior, o ZIP do lote inicial, as projeções do IBAMA e do OSINT e a malha municipal IBGE 2025. Os arquivos de auditoria usam os identificadores originais da fonte. O manifesto anual usa a data da infração em America/Sao_Paulo.
3. Extraia texto das duas referências oficiais com `pdftotext -layout`. Execute `python scripts/semil/conservation_evidence.py AUDITORIA CITES_TXT CMS_TXT --iucn-archive IUCN_ZIP`. O arquivo Darwin Core emitido pela IUCN traz a referência da avaliação e a categoria global. O catálogo identifica a versão lida e guarda correspondências CITES e CMS para revisão das condições de aplicação.
4. O projetor `python scripts/semil/project.py AUDITORIA APROVACOES_CSV DIRETORIO_VAZIO` exige a verificação explícita de cada auto. O CSV usa as colunas id,canonical_event_id,geography,taxonomy,conservation,translation,eligibility,deduplication,privacy,date. As oito verificações devem ser verified. O registro de auditoria correspondente deve trazer a decisão eligible e as duas traduções. O projetor mantém uma lista fechada de campos destinados à interface.

Textos legais truncados continuam identificados. Pontos fora do município mantêm as coordenadas da fonte na auditoria. O cruzamento entre instituições gera candidatos para revisão. Três registros de jataí foram identificados no arquivo de itens apreendidos. Menções genéricas a ninhos, abelhas ou colônias exigem evidência adicional para entrar no recorte científico como Meliponini.

## Testes

    node --test tests/*.test.cjs tests/prospective-core.test.js web/observatory/tests/*.test.cjs
    python -m unittest discover -s scripts/semil -p 'test_*.py'
    python scripts/sync_published_site.py --check
    python scripts/build_public_pages.py

## Referências

- [SEMIL-SP · autos de infração](https://mapas.semil.sp.gov.br/server/rest/services/SIPAI/SIPAI_AIA_LocalOcorrencia_PUBLICO/MapServer/0)
- [SEMIL-SP · itens de fauna apreendida](https://mapas.semil.sp.gov.br/server/rest/services/SIGAMGEO/FAUNA_APREENSAO_PUBLICO/MapServer/0)
- [IBGE · malha municipal de São Paulo 2025](https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2025/UFs/SP/)
- [IUCN · arquivo Darwin Core](https://doi.org/10.15468/0qnb58)
- [CMS · apêndices em vigor desde 27 de junho de 2026](https://www.cms.int/species/appendix-i-ii-cms)
- [CITES · apêndices de 5 de março de 2026](https://cites.org/sites/default/files/eng/app/2026/E-Appendices-2026-03-05.pdf)

## Traduções para revisão

O utilitário draft_translate.py aceita os diretórios extraídos dos modelos Argos de português para inglês e de português para espanhol. O processamento é local. Passe o resultado opcional em --draft-translations à auditoria. Esses rascunhos entram no dicionário com status de revisão. O projetor exige a revisão das traduções automáticas antes de gerar o lote público.
