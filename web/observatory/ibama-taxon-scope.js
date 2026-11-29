/* Taxonomic scope of IBAMA official notices: exact reported names, not inferred species. */
window.IbamaTaxonScope=(()=>{
'use strict';
const T=window.IbamaTaxonomy;
const genusSeed='Pseudacanthicus Amazona Sporophila Podocnemis Octopus Sapajus Farfantepenaeus Ara Mylossoma Axis Capreolus Geochelone Hypancistrus Squatina Tragelaphus Baryancistrus Sphyrna Paralichthys Ancistrus Scobinancistrus Tangara Saltator Anodorhynchus Callinectes Hippocampus Brotogeris Callithrix Agapornis Ovis Iguana Caridina Anilius Python Pheidole Macropus Plebeia Mazama Penaeus Mugil Cyriocosmus Manis Siderastrea Leopardus Sardinella Lasiodora Pogona Palinurus Panulirus Cynoscion Platycercus Atta Holothuria Columbina Psittacula Prochilodus Pantherophis Rhynchopsitta'.split(' ');
const aliases={shpyrna:'Sphyrna',hipancistrus:'Hypancistrus',pseusacanthicus:'Pseudacanthicus',calithrix:'Callithrix'};
const higher=new Map([['testudinidae','Testudinidae'],['ancistrini','Ancistrini']]);
const trinomialSeed=['Sicalis flaveola brasiliensis','Sicalis flaveola flaveola','Gallus gallus domesticus','Canis lupus familiaris','Sporophila maximiliani maximiliani','Python molurus bivittatus','Tyto alba furcata','Mustela putorius furo','Lampropeltis getula nigrita','Saguinus labiatus labiatus','Sus scrofa scrofa','Melipona quadrifasciata anthidioides'];
const subAliases={'sicalis flaveola brasilienses':'Sicalis flaveola brasiliensis','python molurus bivitattus':'Python molurus bivittatus','mustela putorius subsp. furio':'Mustela putorius furo'};
const norm=T.norm,cap=s=>s[0].toUpperCase()+s.slice(1).toLowerCase();
const genusNames=new Set(genusSeed.map(norm)),tri=new Map(trinomialSeed.map(n=>[norm(n),n]));
let known=new Set();
function catalog(names,index){known=new Set(names||[]);for(const r of index||[]){if(!r?.name)continue;known.add(norm(r.name));}for(const n of known){const g=n.split(' ')[0];if(g)genusNames.add(g);}}
function entry(name,sourceName,rank='species',common=''){const key=norm(rank==='species'?T.canonicalName(name):name),v=T.verified(name);return {key,name:rank==='species'?T.canonicalName(name):name,sourceName,rank,common,group:v?.group||''};}
function explicitGenus(g,q,raw){const k=norm(g),genus=aliases[k]||cap(g);if(higher.has(k))return entry(higher.get(k),raw,'higher');if(!genusNames.has(norm(genus))&&!T.verified(genus))return null;return entry(genus+(q?' '+q.toLowerCase()+'.':''),raw,'genus');}
function explicitSub(raw){const key=norm(raw).replace(/\s+/g,' '),candidate=key.replace(/\b(?:subsp|ssp)\.\s+/,' ');const canonical=tri.get(candidate)||subAliases[key]||subAliases[candidate]||T.verified(cap(candidate))?.name;if(!canonical||!/\b[a-z]+\s+[a-z]+\s+[a-z]+\b/i.test(canonical))return null;return entry(canonical,raw,'subspecies');}
function extract(text){const raw=String(text||'').replace(/\*/g,''),out=new Map(),add=e=>{if(e&&!out.has(e.key))out.set(e.key,e);};
 for(const m of raw.matchAll(/\b([A-Za-z]{3,})\s+(spp?)\.(?!\w)/gi))add(explicitGenus(m[1],m[2],m[0]));
 for(const m of raw.matchAll(/\b(?:g[êe]nero|genus)\s+([A-Za-z]{3,})\b/gi))add(explicitGenus(m[1],'',m[1]));
 for(const m of raw.matchAll(/(?=\b([A-Za-z]{3,})\s+([A-Za-z][A-Za-z-]{2,})(?:\s+((?:subsp\.\s+|ssp\.\s+)?[A-Za-z][A-Za-z-]{2,}))?)/gi)){
  const base=cap(m[1])+' '+m[2].toLowerCase(),third=m[3];if(third){const sub=explicitSub(m[1]+' '+m[2]+' '+third);if(sub)add(sub);}
  if(T.verified(base)||known.has(norm(base)))add(entry(base,m[1]+' '+m[2]));
 }
 return [...out.values()];}
function structured(value){const raw=String(value||'').replace(/\*/g,'').trim(),out=new Map(),add=e=>{if(e&&!out.has(e.key))out.set(e.key,e);};if(!raw)return [];
 const g=/^([A-Za-z]{3,})(?:\s+(spp?)\.)?$/i.exec(raw);if(g)add(explicitGenus(g[1],g[2],raw));
 const sub=explicitSub(raw);if(sub)add(sub);
 for(const name of T.speciesNames(raw))add(entry(name,name));
 for(const e of extract(raw))add(e);
 return [...out.values()];}
function merge(reviewed,p){const out=new Map(reviewed.map(e=>[e.key,e])),add=e=>{if(!out.has(e.key))out.set(e.key,e);};for(const item of T.allItems(p)){if(T.plantItem(item))continue;for(const e of structured(item.scientific_name)){if(e.rank!=='species'||T.animalItem(item)||T.verified(e.name)||known.has(e.key))add(e);}}for(const e of extract([p.official?.narrative_detail,p.official?.infraction_description,p.description].filter(Boolean).join('\n')))add(e);return [...out.values()];}
function italicNames(entries){return [...new Set(entries.filter(e=>e.rank!=='higher').flatMap(e=>[e.name,e.sourceName]).filter(Boolean))];}
function filterKeys(entries){const keys=new Set(entries.map(e=>e.key));for(const e of entries)if(e.rank==='subspecies')keys.add(norm(e.name.split(' ').slice(0,2).join(' ')));return [...keys];}
const isHigher=n=>higher.has(norm(n));
return Object.freeze({catalog,extract,structured,merge,italicNames,filterKeys,isHigher});
})();
