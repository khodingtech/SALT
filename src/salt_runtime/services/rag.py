"""Offline sparse embeddings, indexed document retrieval and source-grounded answers."""
from collections import Counter
from hashlib import blake2s, sha256
import math
import re
import unicodedata

from ..shield.validation import integer
from .storage import _name, _session

APP_ID = 0x534C5452
MODEL = "salt-lexical-v1"
DIMENSIONS = 1 << 24
SCHEMA = (
    """CREATE TABLE documents (
        collection TEXT NOT NULL, source TEXT NOT NULL, digest TEXT NOT NULL,
        PRIMARY KEY(collection,source))""",
    """CREATE TABLE chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL, source TEXT NOT NULL,
        part INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(collection,source,part))""",
    """CREATE TABLE postings (
        collection TEXT NOT NULL, feature INTEGER NOT NULL, chunk INTEGER NOT NULL,
        weight REAL NOT NULL, PRIMARY KEY(collection,feature,chunk)) WITHOUT ROWID""",
    "CREATE INDEX by_chunk ON postings(chunk)",
)
STOP = frozenset(("a an and are as at be can do does for from how i in is it my of on or "
                  "please that the this to we what when where which who why with you").split())


def _words(text):
    tokens = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
    return [t for t in tokens if t not in STOP]


def _vector(words):
    features = Counter("w:" + word for word in words)
    features.update("p:" + a + " " + b for a, b in zip(words, words[1:]))
    values = Counter()
    for token, count in features.items():
        index = int.from_bytes(blake2s(token.encode(), digest_size=3).digest(), "big")
        values[index] += (1 + math.log(count)) * (0.55 if token.startswith("p:") else 1)
    norm = math.sqrt(sum(v*v for v in values.values()))
    return {k: v/norm for k, v in sorted(values.items())}


def _check(text, maximum):
    if type(text) is not str or not text.strip() or len(text.encode()) > maximum or "\x00" in text:
        raise ValueError("Invalid text or size limit exceeded.")


QUESTION_WORDS = frozenset("""
what when where which who how long do does did can could would should will
i we you my our your please tell me about many
""".split())


def _forms(word):
    # Expand only plain words. Identifiers and numbers must match literally.
    if len(word) < 4 or not word.isalpha():
        return (word,)
    if word.endswith("ies") and len(word) > 4:
        return (word, word[:-3]+"y")
    if word.endswith("s"):
        return (word,) if word.endswith(("ss", "us", "is")) else (word, word[:-1])
    if word.endswith("y") and word[-2] not in "aeiou":
        return (word, word[:-1]+"ies")
    return (word, word+"s")


def _chunks(text):
    """Split at paragraphs or word boundaries with a small overlap for long passages."""
    for paragraph in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        tokens = paragraph.split()
        for start in range(0, len(tokens), 80):
            body = " ".join(tokens[start:start+96])
            if len(body.encode()) > 8192:
                raise ValueError("Passage exceeds 8 KiB. Break up long words.")
            vector = _vector(_words(body))
            if vector:
                yield body, vector
            if start + 96 >= len(tokens):
                break


class Knowledge:
    """A private, collection-scoped document index. No externally hosted model."""

    def __init__(self, path):
        self._path = path

    def _db(self, write=False):
        return _session(self._path, write=write, application=APP_ID, schema=SCHEMA)

    @staticmethod
    def embed(text):
        """Export a sparse unit vector as matching index and value arrays."""
        _check(text, 8192)
        vector = _vector(_words(text))
        if not vector:
            raise ValueError("No indexable words.")
        return dict(model=MODEL, dimensions=DIMENSIONS, indices=list(vector),
                    values=list(vector.values()))

    @staticmethod
    def _remove(db, collection, source):
        params = (collection, source)
        db.execute("DELETE FROM postings WHERE chunk IN "
                   "(SELECT id FROM chunks WHERE collection=? AND source=?)", params)
        db.execute("DELETE FROM chunks WHERE collection=? AND source=?", params)
        return db.execute("DELETE FROM documents WHERE collection=? AND source=?", params).rowcount

    def delete(self, source, *, collection="default"):
        with self._db(write=True) as db:
            return bool(self._remove(db, _name(collection), _name(source)))

    def index(self, source, text, *, collection="default"):
        """Atomically replace one source. No directory traversal or file lookups."""
        _name(source)
        _name(collection)
        _check(text, 65536)
        digest = sha256(text.encode()).hexdigest()
        chunks = list(_chunks(text))
        if not 1 <= len(chunks) <= 256:
            raise ValueError("Expected 1 to 256 indexable passages.")
        with self._db(write=True) as db:
            old = db.execute("SELECT digest FROM documents WHERE collection=? AND source=?",
                             (collection, source)).fetchone()
            if old and old[0] == digest:
                return dict(source=source, chunks=len(chunks), changed=False)
            self._remove(db, collection, source)
            db.execute("INSERT INTO documents VALUES(?,?,?)", (collection, source, digest))
            for part, (body, vector) in enumerate(chunks, 1):
                idx = db.execute("INSERT INTO chunks(collection,source,part,body) "
                                 "VALUES(?,?,?,?)", (collection, source, part, body)).lastrowid
                db.executemany("INSERT INTO postings VALUES(?,?,?,?)",
                               ((collection, k, idx, weight) for k, weight in vector.items()))
        return dict(source=source, chunks=len(chunks), changed=True)

    def search(self, query, *, collection="default", limit=4):
        """Rank by sparse cosine and reject candidates without literal term overlap."""
        _name(collection)
        _check(query, 1024)
        integer("limit", limit, high=10)
        words = _words(query)
        if not words:
            return []
        if len(words) > 64:
            raise ValueError("Query exceeds 64 terms.")
        return self._rank(words, collection, limit, False)

    def _rank(self, words, collection, limit, expand):
        vector = _vector(words)
        allowed = set(words)
        if expand:
            for word in words:
                for alternate in _forms(word)[1:]:
                    allowed.add(alternate)
                    key = next(iter(_vector([alternate])))
                    vector.setdefault(key, 0.6 / math.sqrt(len(words)))
        params = [item for pair in vector.items() for item in pair]
        marks = ",".join("(?,?)" for _ in vector)
        sql = f"""WITH q(feature,weight) AS (VALUES {marks}),
                 hits AS (SELECT p.chunk, sum(q.weight*p.weight) AS score
                          FROM q JOIN postings p ON p.feature=q.feature
                          WHERE p.collection=? GROUP BY p.chunk)
                 SELECT c.source,c.part,c.body,h.score FROM hits h JOIN chunks c ON h.chunk=c.id
                 WHERE c.collection=? ORDER BY h.score DESC,c.source,c.part LIMIT ?"""
        hits = []
        with self._db() as db:
            for source, part, body, score in db.execute(sql, (*params, collection, collection, limit*4)):
                if allowed.intersection(_words(body)):
                    hits.append(dict(source=source, part=part, text=body, score=round(score, 6)))
                    if len(hits) == limit:
                        break
        return hits

    def answer(self, question, *, collection="default", limit=3):
        """Return an extractive answer with citations and machine-consumable context."""
        _name(collection)
        _check(question, 1024)
        integer("limit", limit, high=10)
        tokens = _words(question)
        if len(tokens) > 64:
            raise ValueError("Query exceeds 64 terms.")
        words = [w for w in tokens if w not in QUESTION_WORDS]
        forms = [_forms(w) for w in dict.fromkeys(words)]
        hits = self._rank(words, collection, 10, True) if words else []
        candidates = []
        for hit in hits:
            for sentence in re.split(r"(?<=[.!?])\s+", hit["text"]):
                terms = set(_words(sentence))
                # One matching sentence must support all content terms. A mention
                # of a different product, location or number cannot fill a gap.
                if all(terms.intersection(options) for options in forms):
                    exact = len(terms.intersection(words))
                    candidates.append((exact, hit, sentence))
        candidates.sort(key=lambda item: (-item[0], -item[1]["score"]))
        quotes, citations = [], []
        selected = []
        for _, hit, sentence in candidates:
            if sentence in quotes:
                continue
            if hit not in selected:
                if len(selected) == limit:
                    continue
                selected.append(hit)
            quotes.append(sentence)
            citations.append({"source": hit["source"], "part": hit["part"]})
            if len(quotes) == 2:
                break
        return dict(answer="\n".join(quotes) or None, citations=citations,
                    context=(selected+[h for h in hits if h not in selected])[:limit],
                    collection=collection, mode="extractive")

    def generate(self, question, generator, *, collection="default", limit=3):
        """Python only. The calling program owns the generator and its privacy policy."""
        if not callable(generator):
            raise ValueError("Expected a local generator callback.")
        result = self.answer(question, collection=collection, limit=limit)
        if result["answer"] is None:
            return result
        matches = {(c["source"], c["part"]) for c in result["citations"]}
        context = [dict(h) for h in result["context"] if (h["source"], h["part"]) in matches]
        generated = generator(question, context)
        _check(generated, 16384)
        return dict(result, answer=generated, mode="custom", verified=False)

    def vectors(self, *, collection="default", after=0, limit=10):
        """Export indexed text and stored vectors, one page at a time."""
        _name(collection)
        integer("after", after, low=0)
        integer("limit", limit, high=20)
        result = []
        with self._db() as db:
            for idx, source, part, body in db.execute(
                    "SELECT id,source,part,body FROM chunks WHERE collection=? "
                    "AND id>? ORDER BY id LIMIT ?", (collection, after, limit)):
                pairs = db.execute("SELECT feature,weight FROM postings WHERE chunk=? "
                                   "AND collection=? ORDER BY feature", (idx, collection)).fetchall()
                result.append(dict(sequence=idx, source=source, part=part, text=body,
                                   collection=collection, model=MODEL, dimensions=DIMENSIONS,
                                   indices=[k for k, _ in pairs], values=[v for _, v in pairs]))
        return result
