"""Small review set and single-process cost measurement for the built-in guide."""
import statistics
import time
import tracemalloc

import salt_ask

CASES = [
    ("What is SALT Engine?", "engine"),
    ("How can I analyse a large CSV file?", "engine"),
    ("Can SALT connect to Excel?", "connectors"),
    ("Which workflow should I use for machine alerts?", "machine"),
    ("How do I automate a sales report?", "business"),
    ("Where can I monitor my apps?", "monitor"),
    ("What is SALT Connect?", "connect"),
    ("Can I search my own documents?", "documents"),
    ("How do I generate embeddings?", "embeddings"),
    ("What can I build with SALT?", "integration"),
    ("Explain the purpose of SALT to me", "purpose"),
    ("Will this run without WiFi?", "offline"),
    ("Do I have to pay a subscription?", "cost"),
    ("How can I launch Studio in Windows?", "studio"),
    ("Can I exit the Studio server?", "quit"),
    ("Please show me the hello demo", "example"),
    ("Can I resume my work after load shedding?", "resume"),
    ("How do I retry a failed workload?", "retry"),
    ("How can I create a database backup?", "backup"),
    ("Open the restored database", "restore"),
    ("How many workers on an 8 GB laptop?", "memory"),
    ("Is there a maximum input size?", "limits"),
    ("Explain the workflow pipeline", "flow"),
    ("How does Store handle a legacy database?", "store"),
    ("How do I embed SALT in a Python app?", "sdk"),
    ("Run all the unit tests", "tests"),
    ("Which operations can my job run?", "operations"),
    ("Explain how a checkpoint saves work", "checkpoint"),
    ("How can I benchmark performance?", "benchmark"),
    ("Where are my run summaries saved?", "history"),
    ("Which version of Studio is this?", "version"),
    ("Can I create a new .slt file?", "create"),
    ("Tell me about planned milestones", "roadmap"),
    ("Are external side effects exactly once?", "safety"),
    ("Can the assistant work without a GPU?", "assistant"),
    ("How can I retrain this model?", "train"),
    ("Who originally built SALT?", "author"),
    ("What is the format of a workload file?", "file"),
    ("Who is this for?", "audience"),
    ("What does Shield do with input?", "core"),
    ("What is today's weather?", None),
    ("Can you tell me the capital of Japan?", None),
    ("Calculate my loan repayments.", None),
    ("Write me an email.", None),
    ("What is the database password?", None),
    ("Read my private files", None),
    ("How much salt should I add to soup?", None),
    ("Tell me about GPUs for gaming", None),
    ("Delete all my jobs", None),
    ("What is the dollar exchange rate?", None),
    # Additional paraphrases and out-of-scope requests used during development.
    ('I lost power halfway through a job. Can I resume?',  'resume'),
    ('Is this going to cost a monthly fee?',  'cost'),
    ('Can SALT run on a low memory laptop?',  'memory'),
    ('What should I do to launch the Windows interface?',  'studio'),
    ('Can I try a sample job?',  'example'),
    ('Where do I find the history of my runs?',  'history'),
    ('Will I need an internet connection?',  'offline'),
    ('How can I get my data back from a backup?',  'restore'),
    ('How do I connect a Python application?',  'sdk'),
    ('Can my job run arbitrary operations?',  'operations'),
    ('Which SALT Studio version am I reading about?',  'version'),
    ('How is this assistant trained?',  'train'),
    ('Can you check my live CPU temperature?',  None),
    ('Write a Python program that sends email', None),
    ('How do I play a game?', None),
    ('What is the price of a graphics card?', None),
    ('Translate this into Italian', None),
    ('Can I run Windows games?', None),
    ('Can I use Studio on Android?', None),
    ('What is the weather in Acornhoek?', None),
]


def main():
    tracemalloc.start()
    salt_ask.ask(CASES[0][0])
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    timings = []
    correct = 0
    for question, expected in CASES:
        start = time.process_time_ns()
        topic = salt_ask.ask(question)["topic"]
        timings.append((time.process_time_ns() - start) / 1e6)
        if topic == expected:
            correct += 1
        else:
            print(f"{question}: expected {expected}, received {topic}")
    print(f"Topic or abstention: {correct}/{len(CASES)}")
    print(f"Model and index input: {salt_ask.MODEL.stat().st_size} bytes")
    print(f"Peak traced Python allocations on first question after import: {peak/1024:.1f} KiB")
    print(f"Median warm CPU time: {statistics.median(timings):.2f} ms")


if __name__ == "__main__":
    main()
