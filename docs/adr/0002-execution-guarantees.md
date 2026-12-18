# 0002 Define durability at commit

A process can exit after computing but before committing. Preserve the unique
job/index key, deterministic transforms and fencing. Report the full serial batch
as the potential recomputation bound. A smaller adaptive ceiling can cost extra
writes. External effects will require application-level idempotency and reconciliation.
