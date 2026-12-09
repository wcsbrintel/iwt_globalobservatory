"""Draft missing English and Spanish legal-label translations using local Argos models."""
import argparse
import json
import re
from pathlib import Path

from audit import write_json

# Keep legal references, source abbreviations and numeric clauses intact.
REFERENCE = re.compile(r'(\bART\.?\s*\d+(?:\s*\(\d+\))?|§\s*\d+(?:[º°])?|'
                       r'\b(?:IBAMA|CITES|SISPASS|SISFAUNA|SIGAM|SIPAI|RGP|AIA|TCRA)\b|'
                       r'\((?:FA|PE)\)|\b\d+(?:[.,/-]\d+)*\b|\.{3}|…)', re.I)


def translated_texts(labels, path):
    import ctranslate2
    import sentencepiece
    processor = sentencepiece.SentencePieceProcessor(model_file=str(path/'sentencepiece.model'))
    translator = ctranslate2.Translator(str(path/'model'), device='cpu', compute_type='int8',
                                        intra_threads=2, inter_threads=1)
    parts = {label: REFERENCE.split(label) for label in labels}
    texts = list(dict.fromkeys(p.strip() for ps in parts.values() for p in ps[::2]
                               if any(c.isalpha() for c in p)))
    if not texts:
        return {label: '' for label in labels}
    result = translator.translate_batch(processor.encode([t.lower().capitalize() if t.upper() == t else t for t in texts], out_type=str), beam_size=3,
                                        max_batch_size=24, max_decoding_length=220)
    replacements = {text: processor.decode(r.hypotheses[0]).replace('▁', ' ').strip() for text, r in zip(texts, result, strict=True)}
    out = {}
    for label, ps in parts.items():
        translated = []
        for i, part in enumerate(ps):
            if i % 2 or part.strip() not in replacements:
                translated.append(part)
            else:
                left = len(part) - len(part.lstrip())
                right = len(part) - len(part.rstrip())
                translated.append(' ' * left + replacements[part.strip()] + ' ' * right)
        out[label] = ''.join(translated).strip()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('dictionary','en','es','output'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    records = json.loads(args.dictionary.read_text())
    labels = [r['pt'] for r in records if r['status'] == 'pending' and r['pt'].strip()]
    en, es = (translated_texts(labels, models) for models in (args.en, args.es))
    drafts = {key: [en[key], es[key], 'machine_draft_for_review'] for key in labels if en[key] and es[key]}
    write_json(args.output, drafts)
    print(f'{len(drafts)} translated labels awaiting linguistic review')


if __name__ == '__main__':
    main()
