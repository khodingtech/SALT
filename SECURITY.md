# SALT security boundary

Use a private, local directory with OS access controls. Keep workloads and
SQLite state separate from public uploads. Treat the database, the Python
installation, benchmark runner paths and CLI flags as trusted. A person able
to modify the database can change results. SHA-256 job identity is not authentication.

Only uppercase and sha256 are supported. Workloads cannot load plugins, set
their own safety limits or run commands. Validation checks the file byte count,
JSON shape, duplicate keys, finite numbers, input and expected output bytes.
The CLI prints successful results, which may contain confidential data.
Protect stdout, logs, backups and temporary calibration databases accordingly.
Failures omit result records. Avoid logging raw exceptions from external libraries.

Keep fault injection switches out of production launch commands. They terminate
processes deliberately. SALT currently has no network listener, remote worker
authentication, encryption at rest or built-in secret store.

Report security concerns privately to Khoding Technologies. Include the
revision, Python and SQLite versions and a synthetic reproducer. Do not publish
customer records, state files, tokens or personal data in an issue.
