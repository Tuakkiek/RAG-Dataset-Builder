"""Source-aligned token windows over the canonical MinerU document."""
from bisect import bisect_left, bisect_right
from functools import lru_cache
import re

import build_baseline_chunks as legacy

ENC = legacy.common.ENCODING
PATTERNS = {
    "paragraph": re.compile(r"(?:\r?\n[ \t]*){2,}"),
    "line": re.compile(r"\r?\n"),
    "sentence": re.compile(r"""[.!?…。！？]+["'’”)\]]*(?=\s|$)"""),
    "word": re.compile(r"\s+"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def count(text):
    return len(ENC.encode(text, disallowed_special=()))


@lru_cache(maxsize=110000)
def token_shape(token):
    raw = ENC.decode_single_token_bytes(token)
    return raw[0] & 0xC0 != 0x80, sum(byte & 0xC0 != 0x80 for byte in raw)


class TokenStream:
    def __init__(self, text):
        self.text = text
        self.char = []
        self.safe_chars = []
        self.safe_tokens = []
        position = 0
        for i, token in enumerate(ENC.encode(text, disallowed_special=())):
            safe, length = token_shape(token)
            self.char.append(position if safe else None)
            if safe:
                self.safe_chars.append(position)
                self.safe_tokens.append(i)
            position += length
        require(position == len(text) and position > 0, "Invalid Unicode token stream")
        self.size = len(self.char)
        self.char.append(position)
        self.safe_chars.append(position)
        self.safe_tokens.append(self.size)

    def floor(self, token):
        return self.safe_tokens[bisect_right(self.safe_tokens, token) - 1]

    def ceil(self, token):
        return self.safe_tokens[bisect_left(self.safe_tokens, token)]


class NaturalBreaks:
    """Precompute separator positions and envelopes of indivisible structured blocks."""
    def __init__(self, stream, spans, spec):
        tokens = dict(zip(stream.safe_chars, stream.safe_tokens))
        boundaries = {}
        for kind in spec["separators"]:
            points = set()
            for match in PATTERNS[kind].finditer(stream.text):
                # Preserve punctuation with the sentence. Whitespace may belong to either side.
                chars = (match.end(),) if kind == "sentence" else (match.start(), match.end())
                points.update(tokens[c] for c in chars if c in tokens)
            boundaries[kind] = points
        self.left, self.right = [], []
        for span in spans:
            if span["type"] not in spec["preserve_block_types"]:
                continue
            a, b = span["char_start"], span["char_end"]
            left = stream.safe_tokens[bisect_right(stream.safe_chars, a) - 1]
            right = stream.safe_tokens[bisect_left(stream.safe_chars, b)]
            if right - left <= spec["chunk_size"] and count(stream.text[stream.char[left]:stream.char[right]]) <= spec["chunk_size"]:
                self.left.append(left)
                self.right.append(right)
                boundaries["paragraph"].update([left, right])
        self.levels = [(kind, sorted(p for p in points if not self.inside(p)))
                       for kind, points in boundaries.items()]

    def inside(self, token):
        i = bisect_left(self.left, token) - 1
        return i >= 0 and token < self.right[i]

    def end(self, low, high):
        for kind, points in self.levels:
            i = bisect_right(points, high) - 1
            if i >= 0 and points[i] > low:
                return points[i], kind
        if self.inside(high):
            high = self.left[bisect_left(self.left, high) - 1]
        return high, "token"

    def start(self, low, end):
        for _, points in self.levels:
            i = bisect_left(points, low)
            if i < len(points) and points[i] < end:
                return points[i]
        if self.inside(low):
            return min(end, self.right[bisect_left(self.left, low) - 1])
        return low


def windows(stream, spans, spec):
    size, overlap = spec["chunk_size"], spec["overlap"]
    require(0 <= overlap < size, "Require 0 <= overlap < chunk size")
    breaks = NaturalBreaks(stream, spans, spec) if spec["method"] == "recursive" else None
    start = frontier = previous_start = 0
    while frontier < stream.size:
        nominal = min(start + size, stream.size)
        limit = stream.floor(nominal)
        unicode_end = limit != nominal
        while True:
            end, kind = limit, "eof" if limit == stream.size else "token"
            if breaks and end < stream.size:
                end, kind = breaks.end(frontier, limit)
            if end <= frontier:
                # Overlap can leave too little room for the next whole block/character.
                require(start < frontier, f"Cannot fit complete Unicode character at token {start}")
                start = frontier
                break
            a, b = stream.char[start], stream.char[end]
            value = stream.text[a:b]
            length = count(value)
            if length > size:
                limit = stream.floor(end - 1)
                continue
            target_start = max(previous_start + 1, frontier - overlap) if frontier else 0
            yield dict(char_start=a, char_end=b, token_start=start, token_end=end,
                       token_count=length, source_token_count=end-start, text=value,
                       boundary_kind=kind, boundary_adjustment_tokens=nominal-end,
                       unicode_end_adjusted=unicode_end,
                       unicode_start_adjusted=stream.char[target_start] is None,
                       actual_overlap_tokens=frontier-start if frontier else 0,
                       actual_stride_tokens=start-previous_start if frontier else None)
            previous_start, frontier = start, end
            start = stream.ceil(max(start + 1, end - overlap))
            if breaks:
                start = breaks.start(start, end)
            break


class SourceMap:
    def __init__(self, spans, text_length):
        self.spans = spans
        self.starts = [s["char_start"] for s in spans]
        self.ends = [s["char_end"] for s in spans]
        self.length = text_length

    def metadata(self, a, b):
        left = bisect_left(self.ends, a)
        right = bisect_right(self.starts, b) if b == self.length else bisect_left(self.starts, b)
        refs, paths, types, pages = [], [], [], set()
        media = {key: [] for key in ("images", "tables", "equations")}
        for s in self.spans[left:right]:
            x, y = s["char_start"], s["char_end"]
            if y == a and x < y:
                continue
            lo, hi = max(x, a), min(y, b)
            refs.append(dict(**s["source_blocks"][0], char_start=lo, char_end=hi,
                             block_char_start=x, block_char_end=y,
                             chunk_char_start=lo-a, chunk_char_end=hi-a, metadata_only=x == y))
            pages.add(s["page_idx"])
            if s["section_path"] not in paths:
                paths.append(s["section_path"])
            if s["type"] not in types:
                types.append(s["type"])
            for key in media:
                media[key].extend(s[key])
        require(pages, f"No source block in [{a},{b})")
        return dict(page_start=min(pages), page_end=max(pages), page_indices=sorted(pages),
                    source_blocks=refs, section_paths=paths, block_types=types,
                    **{key: legacy.common.unique_items(v) for key, v in media.items()})


def chunk_id(doc_id, spec, number):
    tag = {"fixed_size": "FIXED", "sliding_window": "SLIDING", "recursive": "RECURSIVE"}[spec["method"]]
    suffix = f"_{spec['overlap']}" if spec["overlap"] else ""
    return f"{doc_id}_{tag}{spec['chunk_size']}{suffix}_C{number:06d}"


def records(row, stream, source, spec):
    for number, w in enumerate(windows(stream, source.spans, spec), 1):
        yield dict(schema_version=legacy.SCHEMA_VERSION,
                   chunk_id=chunk_id(row["doc_id"], spec, number), doc_id=row["doc_id"],
                   document_title=row["document_title"], chunking_method=spec["method"],
                   chunk_size=spec["chunk_size"], chunk_overlap=spec["overlap"],
                   encoding=legacy.common.ENCODING_NAME, source_path=row["source_path"],
                   **w, **source.metadata(w["char_start"], w["char_end"]))
