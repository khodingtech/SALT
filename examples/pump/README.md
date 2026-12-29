# SALT water pump demo

SALT helps a product remember what happened, recognise repeated input and
queue a message for another application. Here a simulated water pump supplies
temperature and water flow. The example decides when to report a fault.

## Try it

Use Python 3.10+ with SQLite. Run Start-Pump.cmd from a checkout on Windows
or run `python examples/pump/demo.py --open` from the repository root.
The portable ZIP also includes a generated HTML replay. Open that file in
a browser without installing anything. JavaScript must be enabled.

1. Start with Overheating. Reading 5 is unusual. Reading 6 opens one alert.
2. Press Play. Two in-range samples clear the alert at reading 10.
3. Select Brief spike and play it. One high sample creates no messages.
4. Select Signal loss. The earlier heat alert stays open across missing
   readings. Select Water flow or Temperature to change the chart.
5. Expand the checks to see all runs or save the readings as JSON.

The browser replays recorded results. It never drives a pump or contacts
a service. All numbers and thresholds are fictional. This is a programming
example for a single local writer. It has no equipment safety function.

## How the example works

The simulator uses consecutive sample numbers, integers and null for a
missing measurement. It accepts one ordered stream per fresh SALT folder.
A gap breaks a streak. Missing data raises an immediate signal alert.
Two valid complete samples restore the signal. Temperature and flow have
independent alerts. No history is inferred from a missing measurement.

The pipeline reserves each decision in SALT State, publishes stable event
IDs for changes, then saves the completed checkpoint. These steps commit
separately. Repeat exactly the unfinished input after an interruption.
Repeating the last completed input leaves state unchanged. Changed, older
and skipped sample numbers are refused. Never run concurrent producers
against this example. Events stay in a local queue with no external delivery.

Each run uses a new temporary workspace. SALT Monitor checks the database
before cleanup. Only the HTML replay remains in benchmark-results. Rerunning
replaces that report. Use the --json option for machine-readable results.

Run `python -B -m unittest discover -s tests -p test_pump.py -v` to check
invalid input, combined faults, recovery, retries and a forced process exit.
