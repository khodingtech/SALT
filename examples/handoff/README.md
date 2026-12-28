# Shop and accounts integration check

Run **Validate-Integration.cmd** at the root of the extracted folder on Windows.
Python 3.10 or newer with SQLite is enough. The check opens a local HTML report
in your browser. The report contains only the fictional example and test results.
You can expand the last section to see the underlying measurements.
Each run uses new temporary databases. A report is saved in benchmark-results.

## What to expect

| Check | Expected |
| --- | --- |
| Shop and accounts | 11 unique orders in each database |
| Acornhoek | R4,375.00 |
| Polokwane | R4,050.50 |
| Combined | R8,425.50 |
| Five sales deliveries | Five returned receipts |
| Restart on day 3 | Two events pending before recovery, none at the end |
| Replayed day 1 after day 5 | No extra event or order |

Run the following from the project root. Omit --open to print JSON.
The second command uses the existing JavaScript adapter with Node 18 or newer.

    python -B examples/handoff/validate.py --open
    python -B examples/handoff/validate.py --accounts node --open

## How the two apps cooperate

1. The Python shop receives one day from orders.csv. It uses post.json to
   save that day's records and publish an order event with a stable ID.
2. SALT Connect relays the event to a different folder. The accounts app
   runs the same plan with its own database and a receipt topic. The Node
   version calls the local Python runtime through the JSON bridge.
3. On day 3 the accounts process deliberately exits with code 75 after
   saving the orders and queuing its receipt. The original incoming
   delivery is still pending. The coordinator reopens the workspace and
   starts a new process. The event ID and identical payload allow SALT
   to reuse the receipt. The consumer acknowledges the order only after
   posting succeeds.
4. Connect returns the receipt. The shop checks the delivery ID and all
   returned rows before acknowledging it. A mismatch remains pending.
5. The coordinator compares each app's order IDs, branches and exact
   decimal amounts with the CSV. It checks cumulative balances, per-branch
   totals, event counts and outstanding work. It retries each sale and
   repeats the first delivery after the last. Errors stop the check.

## Boundaries

This is a local, sequential integration test on one trusted PC. Use only the
fictional fixture. The imported rows and the outgoing event commit in separate
steps. If work stops between them, replay the same immutable input and ID.
Changed data requires reconciliation. The demo tests one particular interruption
and does not guarantee one-time delivery to external services or recovery from
disk failure. The demo deletes its temporary workspace on completion. Keep live
business data outside it. See docs/RELIABILITY.md for the existing workspace
backup and upgrade procedure.

The app logic uses the existing 1.1.0+services.12 runtime. This check adds no
runtime dependency, network service or subscription. The two-app comparison
is a controlled example. A real shop pilot and laptop measurements remain open.
