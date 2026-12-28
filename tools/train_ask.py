"""Train the small SALT word generator from scratch with CPU-only Python."""
from hashlib import sha256
import json
from math import exp
from pathlib import Path
from random import Random
import sys
import time

from ask_examples import EXAMPLES

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from salt_runtime.ask import LIMIT, MODEL, decode, hidden

WIDTH = 32


def dataset():
    passages = []
    for topic, path, start, end, target, prompts in EXAMPLES:
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
        if not 1 <= start <= end <= len(lines) or len(target.split()) >= LIMIT:
            raise ValueError(topic)
        passages.append(dict(topic=topic, source=f"{path}#L{start}-L{end}",
                             excerpt="\n".join(lines[start-1:end]),
                             target=sha256(target.encode()).hexdigest(),
                             queries=prompts.split("|")))
    return passages


def train():
    rng = Random(42)
    targets = [row[4] for row in EXAMPLES]
    vocab = [""] + sorted(set(" ".join(targets).split()))
    ids = {word: i for i, word in enumerate(vocab)}
    leaves = 1 << (len(vocab)-1).bit_length()

    def matrix(n):
        return [[rng.uniform(-.2, .2) for _ in range(WIDTH)] for _ in range(n)]

    net = dict(vocab=vocab, leaves=leaves, docs=matrix(len(targets)),
               tokens=matrix(len(vocab)), positions=matrix(LIMIT), tree=matrix(leaves))
    samples = []
    for doc, text in enumerate(targets):
        seq = [0] + [ids[w] for w in text.split()] + [0]
        samples.extend((doc, pos, a, b) for pos, (a, b) in enumerate(zip(seq, seq[1:])))

    for epoch in range(1, 201):
        rng.shuffle(samples)
        rate = .12 / (1 + .012 * epoch)
        for doc, pos, prev, label in samples:
            h = hidden(net, doc, pos, prev)
            grad = [0.] * WIDTH
            node = leaves + label
            # Hierarchical softmax: train only nodes on the target word's path.
            while node > 1:
                bit = node % 2
                node //= 2
                w = net["tree"][node]
                z = sum(x*y for x, y in zip(w, h))
                step = rate * (bit - 1 / (1 + exp(-z)))
                for j, value in enumerate(h):
                    grad[j] += step * w[j]
                    w[j] += step * value
            for j, value in enumerate(h):
                update = grad[j] * (1 - value * value)
                net["docs"][doc][j] += update
                net["tokens"][prev][j] += update
                net["positions"][pos][j] += update

        if epoch % 5 == 0 and all(decode(net, i) == s for i, s in enumerate(targets)):
            # Keep a compact, inspectable artifact. Re-test after rounding.
            compact = dict(net)
            for k in ("docs", "tokens", "positions", "tree"):
                compact[k] = [[round(v, 4) for v in row] for row in net[k]]
            if all(decode(compact, i) == s for i, s in enumerate(targets)):
                return compact, epoch
    raise RuntimeError("Decoder missed a reviewed answer. Existing model preserved.")


if __name__ == "__main__":
    start = time.process_time()
    data = dataset()
    net, epochs = train()
    text = json.dumps(dict(passages=data, net=net), separators=(",", ":"))
    temp = MODEL.with_suffix(".tmp")
    temp.write_text(text+"\n", encoding="utf-8", newline="\n")
    temp.replace(MODEL)
    params = WIDTH * sum(len(net[k]) for k in ("docs", "tokens", "positions", "tree"))
    print(f"{epochs} epochs, {params} parameters, {len(data)} passages, "
          f"{MODEL.stat().st_size} bytes, {time.process_time()-start:.2f} CPU seconds")
