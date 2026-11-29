/* Presentation only: single-asterisk emphasis, never general Markdown or raw HTML. */
window.ScientificText = (() => {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  function tokens(value) {
    const text = String(value ?? ''), result = [];
    // No double stars, intraword multiplication, escaped stars, blank spans or newlines.
    const pattern = /(^|[^\p{L}\p{N}_*\\])\*([^\s*](?:[^*\r\n]*[^\s*])?)\*(?![\p{L}\p{N}_*])/gu;
    const add = (text, italic = false) => { if (text) result.push({text, italic}); };
    let last = 0, match;
    while ((match = pattern.exec(text))) {
      const body = match[2];
      if (!/\p{L}/u.test(body) || body.endsWith('\\') || /https?:\/\//i.test(body)) continue;
      const start = match.index + match[1].length;
      add(text.slice(last, start));
      // Taxonomic qualifiers remain roman even if an editor included them inside a pair.
      const qualifier = /\b(?:spp?|cf|aff|subsp|ssp)\./gi;
      let from = 0, q;
      while ((q = qualifier.exec(body))) {
        add(body.slice(from, q.index), true); add(q[0]); from = qualifier.lastIndex;
      }
      add(body.slice(from), true);
      last = pattern.lastIndex;
    }
    add(text.slice(last));
    return result;
  }
  // Every text token is escaped; the sole generated element is a literal <em>.
  function knownTokens(value,names=[]){
    const unique=[...new Set(names.filter(n=>typeof n==='string'&&/^[a-z]+(?:\s+(?:[a-z][a-z-]+|(?:spp?|cf|aff|subsp|ssp)\.)){0,3}$/i.test(n)))].sort((a,b)=>b.length-a.length);
    if(!unique.length)return tokens(value);
    const literal=x=>x.replace(/[.*+?^$\u007b\u007d()|[\]\\]/g,'\\$&');const pattern=new RegExp('(^|[^\\p{L}\\p{N}_])('+unique.map(literal).join('|')+')(?![\\p{L}\\p{N}_])','giu');
    return tokens(value).flatMap(part=>{if(part.italic)return [part];const out=[];let last=0;pattern.lastIndex=0;for(const m of part.text.matchAll(pattern)){const i=m.index+m[1].length;if(i>last)out.push({text:part.text.slice(last,i),italic:false});const raw=m[2],q=/\b(?:spp?|cf|aff|subsp|ssp)\./gi;let from=0;for(const qualifier of raw.matchAll(q)){if(qualifier.index>from)out.push({text:raw.slice(from,qualifier.index),italic:true});out.push({text:qualifier[0],italic:false});from=qualifier.index+qualifier[0].length;}if(from<raw.length)out.push({text:raw.slice(from),italic:true});last=i+m[2].length;}if(last<part.text.length)out.push({text:part.text.slice(last),italic:false});return out;});
  }
  const html = (value,names=[]) => knownTokens(value,Array.isArray(names)?names:[]).map(part => part.italic ? '<em>'+escape(part.text)+'</em>' : escape(part.text)).join('');
  // Native title/alt/ARIA attributes cannot contain emphasis elements.
  const plain = value => tokens(value).map(part => part.text).join('');
  return Object.freeze({tokens, knownTokens, html, plain});
})();
