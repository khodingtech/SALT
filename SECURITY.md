# SALT security boundary

Use a private, local directory with OS access controls. Keep workloads and
SQLite state separate from public uploads. Treat the database, the Python
installation, benchmark runner paths and CLI flags as trusted. A person able
to modify the database can change results. SHA-256 job identity is not authentication.

The core task runner supports only uppercase and sha256. Workloads cannot load plugins, set
their own safety limits or run commands. Validation checks the file byte count,
JSON shape, duplicate keys, finite numbers, input and expected output bytes.
The CLI prints successful results, which may contain confidential data.
Protect stdout, logs, backups and temporary calibration databases accordingly.
Failures omit result records. Avoid logging raw exceptions from external libraries.

Keep fault injection switches out of production launch commands. They terminate
processes deliberately. SALT has no remote worker
authentication, encryption at rest or built-in secret store.

Report security concerns privately to Khoding Technologies. Include the
revision, Python and SQLite versions and a synthetic reproducer. Do not publish
customer records, state files, tokens or personal data in an issue.

## Optional Studio listener

Only launching Studio starts its loopback HTTP server. Use it on a trusted,
single-user computer. Keep the printed URL private. Its random token is in
the URL fragment and tab session storage. Studio checks the exact loopback
Host, Origin and bearer token on API calls. Static assets contain no job data.
Do not expose Studio through port forwarding, a shared proxy or a public
preview. Close the server when done. Local users with process access,
browser extensions and anyone with the session link may see sensitive data.
Studio snapshots selected files in a temporary directory during execution.
Keep the folder, temporary storage and database private. Avoid links,
untrusted writers and simultaneous supervisors on the same database.

Reserve the database suffixes .studio.json and .backups for Studio. Protect
history metadata, snapshots and editor files with the same local permissions
as the database. The editor creates validated copies in the trusted workload
folder. The restore endpoint accepts only managed snapshots and creates a
fresh database. Benchmark temporary files can contain workload data.

## Local services in 2.0

Keep Studio on loopback. Use trusted applications and private folders for
workflows, connector inboxes and local indexes. Anyone who can write to an
inbox can supply data to its active workflow. Pause automation before copying
or restoring state. Treat exports, receipts, logs and database copies as
sensitive plaintext. Review all samples before using real customer data.
