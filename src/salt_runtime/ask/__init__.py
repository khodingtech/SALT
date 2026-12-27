"""Offline documentation retrieval and a tiny conditional word generator."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import log, sqrt, tanh
from pathlib import Path
import re

MODEL = Path(__file__).with_name("mini.json")
LIMIT = 48
UNKNOWN = "I couldn't match that to the SALT guides. Try one topic, like backups or resuming a job."
IGNORE = set("""a an and are as at be by can could did do does for from give have help
how i if in into is it its me my of on or please s show should t tell that the this
to use using we what when where which will made mean with would you your salt need get
am reading going through explain about there much after without has any want like""".split())


def normalize(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join("it" if w == "this" else w for w in words)


# Used only for topic selection. Never rewrite document quotes or data values.
ALIASES = {"huge": "large", "massive": "large", "big": "large",
           "analyze": "analyse", "sentence": "passage", "line": "passage",
           "find": "search", "spreadsheet": "excel", "summarize": "summarise",
           "watching": "watch", "watched": "watch", "make": "create"}


def terms(text):
    text = re.sub(r"\blook up\b", "search", text.lower())
    words = re.findall(r"[a-z0-9]+", text)
    result = set()
    for word in words:
        if word in IGNORE or word in ("d", "ve", "ll"):
            continue
        if word.endswith("ches"):
            word = word[:-2]
        elif len(word) > 4 and word.endswith("s") and not word.endswith("ss") and word != "windows":
            word = word[:-1]
        result.add(ALIASES.get(word, word))
    return result


def build_index(passages):
    rows = []
    counts = Counter()
    for p in passages:
        prompts = [terms(q) for q in p["queries"]]
        evidence = terms(p["excerpt"])
        counts.update(evidence.union(*prompts))
        questions = {normalize(q) for q in p["queries"]}
        rows.append((questions, prompts, evidence))
    weights = {w: log((1 + len(rows)) / count) + 1 for w, count in counts.items()}
    return rows, weights


def retrieve(question, index):
    rows, weights = index
    # Retain question words for short, otherwise empty definition queries.
    normalized = normalize(question)
    for i, (questions, _, _) in enumerate(rows):
        if normalized in questions:
            return i
    query = terms(question)
    if not query:
        return None

    # A hardware purchase is outside the scope of the SALT cost guide.
    if query & {"price", "cost", "buy"} and query & {"gpu", "card", "laptop", "computer"}:
        return None

    def total(words):
        return sum(weights.get(w, 4) for w in sorted(words))

    size = total(query)
    scores = []
    for i, (_, prompts, evidence) in enumerate(rows):
        # Require a match to a reviewed question, not just incidental prose.
        hits = query.intersection(set().union(*prompts))
        if len(hits) * 2 < len(query) or (len(hits) == 1 and len(query) > 1):
            continue
        sim = max(total(query & q) / sqrt(size * total(q)) for q in prompts if q)
        score = .8 * sim + .25 * total(hits) / size + .15 * total(query & evidence) / size
        scores.append((score, i))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < .58:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < .055:
        return None
    return scores[0][1]


def hidden(net, doc, pos, previous):
    return [tanh(a+b+c) for a, b, c in zip(net["docs"][doc],
            net["positions"][pos], net["tokens"][previous])]


def decode(net, doc):
    """Greedy binary-tree word prediction. Index 0 starts and ends an answer."""
    words = []
    previous = 0
    for pos in range(LIMIT):
        state = hidden(net, doc, pos, previous)
        node = 1
        while node < net["leaves"]:
            score = sum(a*b for a, b in zip(state, net["tree"][node]))
            node = 2*node + int(score > 0)
        previous = node - net["leaves"]
        if previous == 0:
            return " ".join(words)
        if previous >= len(net["vocab"]):
            break
        words.append(net["vocab"][previous])
    return ""


@lru_cache(maxsize=1)
def _load():
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    return model, build_index(model["passages"])


def ask(question):
    """Answer a single question without opening any workload or database."""
    if not isinstance(question, str) or not question.strip() or len(question) > 320:
        raise ValueError("Enter a question of 1 to 320 characters.")
    model, index = _load()
    doc = retrieve(question, index)
    if doc is None:
        return dict(answer=UNKNOWN, source=None, excerpt=None, topic=None)
    p = model["passages"][doc]
    answer = decode(model["net"], doc)
    # Only allow exact reviewed generations. A digest cannot validate retrieval.
    if sha256(answer.encode()).hexdigest() != p["target"]:
        answer = p["excerpt"]
    result = dict(answer=answer, source=p["source"], excerpt=p["excerpt"], topic=p["topic"])
    if p["topic"] in ("business", "machine", "documents"):
        result["workflow"] = p["topic"]
    return result


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="+")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = ask(" ".join(args.question))
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result))
    else:
        print(result["answer"])
        if result["source"]:
            print("Source:", result["source"])
