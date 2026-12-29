"""BM25 over explicitly reviewed, identity-filtered case records."""
import re

from rank_bm25 import BM25Okapi

from .packages import digest, encode


def tokens(text):
    return re.findall(r'[a-z0-9_]+|[\u3400-\u9fff]', text.casefold())


def retrieve(question: str, records: list[dict], identity: dict,
             exclude_families: set[str], limit: int = 3) -> list[dict]:
    eligible, seen = [], set()
    for case in records:
        if case.get('reviewed') is not True or case.get('experiment_id') in exclude_families:
            continue
        if not case.get('experiment_id') or not case.get('evidence_sha256'):
            continue
        if not identity or any(v is None or case.get(k) != v for k, v in identity.items()):
            continue
        fingerprint = case['evidence_sha256']
        if fingerprint in seen or not tokens(case.get('text', '')):
            continue
        seen.add(fingerprint)
        eligible.append(case)
    query = tokens(question)
    if not eligible or not query:
        return []
    corpus = [tokens(c['text']) for c in eligible]
    scores = BM25Okapi(corpus, epsilon=0.25).get_scores(query)
    # Small corpora may have non-positive IDF: match presence is still required,
    # scores are ordering signals, never probabilities or evidence of causation.
    ranked = sorted(enumerate(scores), key=lambda x: (-float(x[1]), x[0]))
    return [{**eligible[i], 'bm25_score': float(score),
             'record_sha256': digest(encode(eligible[i]))}
            for i, score in ranked if set(query) & set(corpus[i])][:limit]
