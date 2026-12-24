# SALT job retention notes

A completed job keeps its result and checkpoint metadata in the local store.
Retention cleanup is an explicit maintenance action; normal job execution does not
silently remove completed records.

A restart can resume a job from its durable checkpoint when the workflow and store
remain compatible. This behavior is separate from the optional RAG prototype.
