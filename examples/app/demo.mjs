// A local Node.js app, with only the two sales permissions in salt.json.
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { connectProject } from "../../integrations/node/salt.mjs";

const here = name => fileURLToPath(new URL(name, import.meta.url));
const app = connectProject(here("salt.json"), "shop", {
  python: process.env.SALT_PYTHON || "python",
  script: here("../../salt_services.py")
});
const text = await readFile(here("orders.csv"), "utf8");
const report = await app.sales.analyze(text);
console.log(JSON.stringify(report));
