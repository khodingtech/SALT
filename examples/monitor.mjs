// A second application consumes the Python example's readings after it exits.
import { fileURLToPath } from "node:url";
import { connect } from "../integrations/node/salt.mjs";

const call = connect(process.argv[2] ?? "demo-data", {
  python: process.env.SALT_PYTHON || "python",
  script: fileURLToPath(new URL("../salt_services.py", import.meta.url))
});
const topic = "sensor.temperature";
const pending = await call("events.pending", { topic });
for (const event of pending) {
  // Rewriting the same key after a crash leaves a single logical reading.
  await call("state.put", { key: "reading/" + event.event_id, value: event.payload });
  await call("events.ack", { event_id: event.event_id });
}
const latest = await call("events.latest", { topic });
console.log(JSON.stringify({ processed: pending.length, latest: latest?.payload ?? null }));
