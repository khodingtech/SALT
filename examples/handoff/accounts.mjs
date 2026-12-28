// The JavaScript client uses exactly the same posting plan as the Python shop.
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {connectProject} from "../../integrations/node/salt.mjs";

const [config, python, option] = process.argv.slice(2);
const script = fileURLToPath(new URL("../../salt_services.py", import.meta.url));
const client = connectProject(config, "accounts", {python, script});
const plan = JSON.parse(readFileSync(new URL("./post.json", import.meta.url), "utf8"));
const pending = await client("events.pending", {topic:"relay/shop/orders"});
if (pending.length !== 1) throw Error("Expected one pending sales delivery.");
const {event_id, payload:{records, delivery}} = pending[0];
const reply = await client.pipeline(plan, {topic:"receipts", records, delivery});
if (!reply.ok) throw Error([reply.failed_step, reply.error].join(" "));
if (option === "--interrupt") process.exit(75);
if (!await client("events.ack", {event_id})) throw Error("Another consumer acknowledged this delivery.");
console.log(JSON.stringify(reply.output));
