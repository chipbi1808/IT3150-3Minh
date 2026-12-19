"""Bounded, unambiguous token alignment for read-only OCR word candidates."""

import re
import unicodedata

from .protection import word_ranges

MAX_ALIGNMENT_TOKENS = 256


def normalized_word(text):
    return unicodedata.normalize('NFC', text).casefold()


def _tokens(text):
    # Keep numbers and punctuation as alignment anchors, never editable words.
    result, previous = [], 0
    for start, end in [*word_ranges(text), (len(text), len(text))]:
        for match in re.finditer(r'\d+|[^\s]', text[previous:start]):
            result.append((match.group(), previous + match.start(), previous + match.end(), False))
        if start < end:
            result.append((text[start:end], start, end, True))
        previous = end
    return result


def _distances(a, b):
    n, m = len(a), len(b)
    costs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): costs[i][0] = i
    for j in range(m + 1): costs[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            costs[i][j] = min(costs[i-1][j-1] + (a[i-1] != b[j-1]),
                              costs[i-1][j] + 1, costs[i][j-1] + 1)
    return costs


def _align_words(original, source):
    left, right = _tokens(original), _tokens(source)
    n, m = len(left), len(right)
    if max(n, m) > MAX_ALIGNMENT_TOKENS:
        return {}, 'token_limit'
    a, b = [normalized_word(t[0]) for t in left], [normalized_word(t[0]) for t in right]
    prefix, suffix = _distances(a, b), _distances(a[::-1], b[::-1])
    optimum = prefix[n][m]
    aligned, ambiguous = {}, False
    for i, ltoken in enumerate(left):
        # A word pair is evidence only if EVERY optimal alignment uses that pair.
        possible = [j for j in range(m) if
                    prefix[i][j] + (a[i] != b[j]) + suffix[n-i-1][m-j-1] == optimum]
        deleted = any(prefix[i][j] + 1 + suffix[n-i-1][m-j] == optimum for j in range(m + 1))
        if len(possible) == 1 and not deleted:
            rtoken = right[possible[0]]
            if ltoken[3] and rtoken[3]:
                aligned[(ltoken[1], ltoken[2])] = rtoken[0]
        elif possible:
            ambiguous = True
    return aligned, 'ambiguous' if ambiguous else 'aligned'


def align_candidates(record, protected):
    """Annotate writable spans; return independent immutable support sets.

    Single-source records retain the existing spelling-only behavior. Only word
    pairs shared by every optimal alignment supply candidates; length-mismatched
    SVTR supplies none. Ambiguity elsewhere cannot invalidate a stable pair.
    """
    sources = record.get('ocr_sources')
    if sources is None:
        return {}
    mappings = {}
    mappings['hunyuan'], _ = _align_words(record['text'], sources['hunyuan'])
    if sources['preferred_source'] == 'svtr':
        mappings['svtr'], state = _align_words(record['text'], sources['svtr'])
    else:
        state = 'length_mismatch'
    record['word_alignment'] = state
    support = {}
    for item in record['spans']:
        span = protected.spans[item['span_id']]
        candidates = [{'source': source, 'text': mapping[(span.start, span.end)]}
                      for source, mapping in mappings.items() if (span.start, span.end) in mapping]
        item['ocr_candidates'] = candidates
        support[span.span_id] = frozenset([normalized_word(span.word),
                                          *(normalized_word(c['text']) for c in candidates)])
    return support
