const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const root=path.resolve(__dirname,'..');
const context=vm.createContext({window:{},console});
for(const file of ['temporal-core.js','temporal-filter.js'])
 vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),context,{filename:file});
const C=context.window.ObservatoryTimeCore,T=context.window.ObservatoryTime;
const period={start:'2026-11-06',end:'2026-11-12'};
const mk=(event_date,publication_date,other={})=>({event_date,publication_date,event_date_precision:event_date?'day':'unknown',exclude_from_totals:false,...other});
test('Initial map defaults to last seven days, occurred OR published',()=>{
 const state=T.state();
 assert.equal(state.preset,'last7');assert.equal(state.basis,'occurrence_or_publication');
 assert.equal(C.preset('last7',Date.parse('2026-11-12T17:00:00Z')).start,period.start);
 assert.equal(C.preset('last7',Date.parse('2026-11-12T17:00:00Z')).end,period.end);
});
test('Published recently but occurred earlier is displayed without changing its occurrence date',()=>{
 const event=mk('2025-08-20','2026-11-10');
 assert.equal(C.contains(event,period,'occurrence_or_publication'),true);
 assert.equal(C.contains(event,period,'occurrence'),false);
 assert.equal(C.contains(event,period,'publication'),true);
 assert.equal(event.event_date,'2025-08-20');
});
test('Recent occurrence with older publication is displayed and selectable separately',()=>{
 const event=mk('2026-11-09','2026-11-03');
 assert.equal(C.contains(event,period,'occurrence_or_publication'),true);
 assert.equal(C.contains(event,period,'occurrence'),true);
 assert.equal(C.contains(event,period,'publication'),false);
});
test('Overlap counts each case exactly once in map selection and time series',()=>{
 const both=mk('2026-11-08','2026-11-11');
 const published=mk('2024-01-01','2026-11-12');
 const occurred=mk('2026-11-07','2026-11-01');
 const out=C.cumulative([both,published,occurred],period,'occurrence_or_publication');
 assert.equal(out.at(-1).total,3);
 assert.equal(out.find(x=>x.day==='2026-11-07').total,1);
 assert.equal(out.find(x=>x.day==='2026-11-08').total,2);
 assert.equal(out.find(x=>x.day==='2026-11-12').total,3);
});
test('Publication rescues imprecise or absent occurrence; neither date remains excluded',()=>{
 const pub=mk('2026-11-09','2026-11-10',{event_date_precision:'month'});
 assert.equal(C.contains(pub,period,'occurrence'),false);
 assert.equal(C.contains(pub,period,'occurrence_or_publication'),true);
 const undated=mk(null,null,{added_at:'2026-11-12T12:00:00Z',status:'VALIDATED'});
 assert.equal(C.contains(undated,period,'occurrence_or_publication'),false);
 assert.equal(C.contains(undated,period,'publication'),false);
});
test('Imprecise publication and outside-range dates do not enter the seven-day window',()=>{
 const imprecise=mk('2025-11-10','2026-11-10',{publication_date_precision:'month'});
 assert.equal(C.contains(imprecise,period,'occurrence_or_publication'),false);
 assert.equal(C.contains(mk('2026-11-05','2026-11-05'),period,'occurrence_or_publication'),false);
 assert.equal(C.contains(mk('2026-11-13','2026-11-13'),period,'occurrence_or_publication'),false);
});
test('Range-specific matching counts publication in later period even if occurrence predates it',()=>{
 const first={start:'2024-01-01',end:'2024-01-31'},second=period;
 const event=mk('2024-01-02','2026-11-10');
 assert.equal(C.cumulative([event],first,'occurrence_or_publication').at(-1).total,1);
 assert.equal(C.cumulative([event],second,'occurrence_or_publication').at(-1).total,1);
});
test('Seven-day boundaries use Manaus calendar days, not UTC calendar days',()=>{
 assert.equal(C.day('2026-11-12T03:59:00Z'),'2026-11-11');
 assert.equal(C.day('2026-11-12T04:00:00Z'),'2026-11-12');
});
test('The time dialog supports publication-only, occurrence-only and combination',()=>{
 for(const basis of ['publication','occurrence','occurrence_or_publication']){
  T.apply({basis,preset:'last7'});
  assert.equal(T.state().basis,basis);
 }
 T.reset();
 assert.equal(T.state().preset,'all');
});

// Display counts must match the markers even when statistical totals exclude records.
test('map and country summary count all 11 displayed events, not only six countable events',()=>{
 const w={CaseContext:{isRecent:()=>false}};const c=vm.createContext({window:w});
 for(const file of ['globe-data.js','clean-map-country-chart.js'])vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),c,{filename:file});
 const data=Array.from({length:11},(_,i)=>({id:'osint-'+i,country:i<7?'Brasil':'Indonésia',lat:i<2?0:i,lng:0,date:'2026-12-07',exclude_from_totals:i>=6}));
 const invalid={id:'missing',country:'Brasil',lat:null,lng:0};const mapped=w.GlobeData.mappedRecords([...data,invalid]);
 assert.equal(data.filter(e=>!e.exclude_from_totals).length,6);
 assert.equal(mapped.length,11);assert.equal(w.GlobeData.exactGroups(mapped).reduce((n,g)=>n+g.members.length,0),11);
 assert.equal(w.CleanMapCountryChart.summarize(mapped).total,11);
 const official=[{id:'official-1',sourceType:'ibama',country:'Brasil',uf:'AM',lat:0,lng:0}];
 assert.equal(w.CleanMapCountryChart.summarize(w.GlobeData.mappedRecords(data,official)).total,12);
 assert.equal(w.GlobeData.mappedRecords(data.slice(0,3),[]).length,3);
 assert.equal(w.GlobeData.mappedRecords([],official).length,1);
});

test('case species conservation reviews fill catalog gaps without replacing verified global entries',()=>{
 const w={IbamaTaxonomy:{norm:s=>s.toLowerCase(),canonicalName:s=>s},ObservatoryConservationSeed:{schema_version:1,records:{}}};const c=vm.createContext({window:w});vm.runInContext(fs.readFileSync(path.join(root,'species-conservation.js'),'utf8'),c);const S=w.ObservatoryConservation;
 S.ingestCaseReviews([{species_conservation_review:{records:[{name:'Kinosternon vogti',iucn:'CR',source:'https://example.org/redlist',cites:'I',cites_source:'https://example.org/cites'},{name:'Aves spp.',cites:'I',cites_source:'https://example.org/cites'}]}}]);
 assert.equal(S.get('Kinosternon vogti').iucn.value,'CR');assert.equal(S.get('Kinosternon vogti').cites.values[0],'I');assert.equal(S.matches(['Kinosternon vogti'],'',{iucn:'CR',cites:'I',cms:''}),true);assert.equal(S.get('Aves spp.'),undefined);assert.equal(S.get('Kinosternon vogti').cms,undefined);
});

// Exact-coordinate groups do not collapse the independent minicard rotation.
test('minicards rotate through every visible member of a shared marker, including statistical exclusions',()=>{
 const w={};vm.runInNewContext(fs.readFileSync(path.join(root,'clean-map-story-cards.js'),'utf8'),{window:w});
 const S=w.CleanMapStoryCards,rotation=S.createRotation();
 const birds=[{id:'surabaya-135',lat:-7.2046,lng:112.7397,event_date:'2026-12-05',exclude_from_totals:true},{id:'surabaya-1395',lat:-7.2046,lng:112.7397,event_date:'2026-12-05',exclude_from_totals:false}];
 assert.equal(S.candidates(birds).length,2);
 const ids=Array.from({length:2},()=>rotation.next(birds).id);
 assert.equal(new Set(ids).size,2);assert.ok(ids.includes('surabaya-135'));assert.ok(ids.includes('surabaya-1395'));
 assert.notEqual(rotation.next(birds).id,ids[1]);
});
test('minicard rotation is fair across unequal source pools and identical IDs',()=>{
 const w={};vm.runInNewContext(fs.readFileSync(path.join(root,'clean-map-story-cards.js'),'utf8'),{window:w});
 const S=w.CleanMapStoryCards,rotation=S.createRotation();
 const rows=[...Array.from({length:7},(_,i)=>({id:String(i),lat:1,lng:2,exclude_from_totals:i%2===0})),{id:'0',sourceType:'ibama',lat:1,lng:2}];
 const key=e=>(e.sourceType||'osint')+':'+e.id;
 const first=Array.from({length:rows.length},()=>key(rotation.next(rows)));
 assert.equal(new Set(first).size,rows.length);
 const second=Array.from({length:rows.length},()=>key(rotation.next(rows)));
 assert.equal(new Set(second).size,rows.length);
 assert.equal(rotation.next([rows[2]]).id,'2');assert.equal(rotation.next([]),null);
});

test('prospective analysis uses selected cases only, including partial-month events and documented routes',()=>{
 const w={};vm.runInNewContext(fs.readFileSync(path.join(root,'prospective-core.js'),'utf8'),{window:w});const P=w.ProspectiveCore;
 const rows=[{id:'one',country:'Brasil',groups:['Aves'],mode:'air',day:'2026-12-03',indicatorDay:'2026-12-03',indicatorMonth:'2026-12',countable:true},{id:'two',country:'Indonésia',groups:['Aves'],mode:'sea',day:'2026-12-05',indicatorDay:'2026-12-05',indicatorMonth:'2026-12',countable:false}];
 const edges=[{eventId:'one',from:'A',to:'B',direction:'forward'},{eventId:'outside',from:'X',to:'Y',direction:'forward'}];
 const a=P.analyzeSelection({rows,edges,range:{start:'2026-12-02',end:'2026-12-08'},now:'2026-12-08'});
 assert.equal(a.visible,2);assert.equal(a.indicators.selected,2);assert.equal(a.indicators.count,2);assert.equal(a.areas.reduce((n,x)=>n+x.n,0),2);assert.equal(a.modeRows[2].reduce((n,x)=>n+x.n,0),2);assert.equal(a.route.pairs.length,1);assert.equal(a.forecast,null);assert.equal(a.months.length,0);
 const filtered=P.analyzeSelection({rows:rows.slice(1),edges,range:{start:'2026-12-02',end:'2026-12-08'},now:'2026-12-08'});assert.equal(filtered.total,1);assert.equal(filtered.areas[0].key,'Indonésia');assert.equal(filtered.route.pairs.length,0);assert.equal(filtered.forecast,null);
});

// KDE must use every distinct georeferenced record in the active map selection.
test('hotspot weights equal the map event count, not the count of statistical events or marker locations',()=>{
 const w={CaseContext:{isRecent:()=>false,countable:e=>!e.exclude_from_totals}};const c=vm.createContext({window:w});
 for(const file of ['globe-data.js','seizure-hotspots.js'])vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),c);
 const rows=[{id:'surabaya-135',lat:-7.2046,lng:112.7397,exclude_from_totals:true},{id:'surabaya-1395',lat:-7.2046,lng:112.7397},{id:'quito',lat:-0.107777,lng:-78.497222,exclude_from_totals:true},{id:'bilbao-azal',lat:43.263,lng:-2.935,exclude_from_totals:true},{id:'bilbao-rib',lat:43.263,lng:-2.935,exclude_from_totals:true},{id:'missing',lat:null,lng:0}];
 const kde=w.SeizureHotspots.build(rows);
 assert.equal(kde.total,w.GlobeData.mappedRecords(rows).length);assert.equal(kde.total,5);assert.equal(kde.locations,3);assert.equal(kde.unmapped,1);assert.equal(kde.excluded,0);
 assert.equal(kde.collection.features.reduce((n,f)=>n+f.properties.event_count,0),5);
 assert.equal(kde.collection.features.find(f=>f.geometry.coordinates[0]===112.7397).properties.event_count,2);
 assert.equal(w.SeizureHotspots.build([rows[0],rows[0]]).duplicates,1);
 assert.equal(w.SeizureHotspots.build(rows.slice(0,1)).total,1);assert.equal(w.SeizureHotspots.build([]).total,0);
 const ibama=[{id:'notice-1',sourceType:'ibama',lat:1,lng:2},{id:'notice-2',sourceType:'ibama',lat:1,lng:2}];assert.equal(w.SeizureHotspots.build(ibama).collection.features[0].properties.event_count,2);
});

test('LIGHT and DARK globes share the identical cached starfield',()=>{
 const canvas={style:{}},container={style:{}},host={style:{},clientWidth:800,clientHeight:600};let frames=0,stars=0;
 const map={getCanvas:()=>canvas,getCanvasContainer:()=>container,on:()=>{}};
 const document={createElement:()=>({getContext:()=>({scale(){},beginPath(){},arc(){stars++;},fill(){}}),toDataURL:()=>{frames++;return 'data:image/png;base64,stars';}})};
 const source=fs.readFileSync(path.join(root,'maplibre-surface.js'),'utf8'),w={devicePixelRatio:1};const c=vm.createContext({window:w,document});
 vm.runInContext(source,c);const space=c.createObservatoryGlobeSpace(host,map);const image=host.style.backgroundImage;
 assert.ok(stars>0);assert.ok(image.includes('data:image/png'));assert.equal(host.style.backgroundColor,'#05070d');space.setTheme('light');assert.equal(host.style.backgroundColor,'#05070d');assert.equal(host.style.backgroundImage,image);assert.equal(canvas.style.backgroundColor,'transparent');assert.equal(container.style.backgroundColor,'transparent');space.setTheme('dark');assert.equal(host.style.backgroundImage,image);assert.equal(frames,1);
});
