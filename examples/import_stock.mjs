// Run twice on the same folder. Each invocation starts new Python processes.
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { connect } from "../integrations/node/salt.mjs";

const call = connect(process.argv[2] || "demo-data", {
  python: process.env.SALT_PYTHON || "python",
  script: fileURLToPath(new URL("../salt_services.py", import.meta.url))
});
const text = await readFile(new URL("stock.csv", import.meta.url), "utf8");
const schema = JSON.parse(await readFile(new URL("stock.schema.json", import.meta.url), "utf8"));
const report = await call("data.import_csv", {dataset: "stock", text, key: "sku", schema});
const issues = await call("data.issues", {import_id: report.import_id});
const products = await call("data.rows", {dataset: "stock"});
console.log(JSON.stringify({report, issues, products}, null, 2));
