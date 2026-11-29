"""Generate unofficial EN/ES translations locally on GitHub Actions.
Input: already-public IBAMA official narrative. No text is sent to a translation API.
Do not publish incomplete, empty or mismatched translations.
"""
import argparse
import json
import re
import os
from pathlib import Path
import ctranslate2
from transformers import M2M100Tokenizer

MODEL = "facebook/m2m100_418M"
def source_hash(s):
    h = 2166136261
    for c in s:
        h = ((h ^ ord(c)) * 16777619) & 0xffffffff
    return f"{h:08x}"

def chunk_text(text, tokenizer, limit=320):
    # Split paragraphs/sentences, then long segments at whitespace. No truncation.
    segments = re.split(r"(?<=\n)|(?<=[.!?])\s+(?=[A-ZÀ-Ú])", text.strip())
    chunks, cur = [], ""
    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        if len(tokenizer.encode(segment)) > limit:
            if cur:
                chunks.append(cur)
                cur=""
            words = segment.split()
            for i in range(0, len(words), 80):
                part = " ".join(words[i:i+80])
                if len(tokenizer.encode(part)) > limit:
                    # Retain the full long token sequence, divided only when necessary.
                    tokens = tokenizer.encode(part, add_special_tokens=False)
                    chunks.extend(tokenizer.decode(tokens[j:j+limit-2], skip_special_tokens=True) for j in range(0,len(tokens),limit-2))
                else:
                    chunks.append(part)
            continue
        candidate = (cur+" "+segment).strip()
        if cur and len(tokenizer.encode(candidate))>limit:
            chunks.append(cur)
            cur=segment
        else:
            cur=candidate
    if cur:
        chunks.append(cur)
    return chunks

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--year",type=int,required=True)
    ap.add_argument("--source",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--model",type=Path,required=True)
    args=ap.parse_args()
    src=json.loads(args.source.read_text())
    assert src["year"]==args.year
    records={}
    for feature in src["features"]:
        p=feature["properties"]
        text=(p.get("official") or {}).get("narrative_detail")
        if isinstance(text,str) and text.strip():
            records[p["id"]]=text
    tokenizer=M2M100Tokenizer.from_pretrained(MODEL,src_lang="pt")
    translator=ctranslate2.Translator(str(args.model),device="cpu",compute_type="int8",inter_threads=1,intra_threads=max(1,min(4,os.cpu_count() or 2)))
    unique=list(dict.fromkeys(records.values()))
    chunks_by_text={s:chunk_text(s,tokenizer) for s in unique}
    chunks=list(dict.fromkeys(c for parts in chunks_by_text.values() for c in parts))
    chunks.sort(key=lambda c:len(c))
    translations={}
    for lang in ("en","es"):
        result={}
        for i in range(0,len(chunks),24):
            batch=chunks[i:i+24]
            inputs=[tokenizer.convert_ids_to_tokens(tokenizer.encode(c)) for c in batch]
            prefix=[[tokenizer.get_lang_token(lang)]]*len(batch)
            outputs=translator.translate_batch(inputs,target_prefix=prefix,beam_size=1,max_batch_size=2048,batch_type="tokens",max_decoding_length=640)
            for chunk,item in zip(batch,outputs,strict=True):
                target=tokenizer.decode(tokenizer.convert_tokens_to_ids(item.hypotheses[0]),skip_special_tokens=True).strip()
                if not target:
                    raise RuntimeError("Empty model translation")
                result[chunk]=target
            if i%480==0:
                print(f"{args.year} {lang}: {i}/{len(chunks)}",flush=True)
        translations[lang]={s:" ".join(result[c] for c in chunks_by_text[s]) for s in unique}
    out={id:{"source_hash":source_hash(s),"en":translations["en"][s],"es":translations["es"][s]} for id,s in records.items()}
    assert len(out)==len(records) and all(x["en"] and x["es"] for x in out.values())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({"schema_version":1,"year":args.year,"model":MODEL,"translation_status":"machine_unreviewed","records":out},ensure_ascii=False,separators=(",",":"))+"\n")
    print(f"{args.year}: {len(out)} translated notices",flush=True)
if __name__=="__main__":
    main()
