// Node.js client for trusted local programs. Each call starts one short-lived process.
import { spawn } from "node:child_process";
import { resolve } from "node:path";

export function connect(folder, { python = "python", script } = {}) {
  if (typeof folder !== "string" || !folder) throw new TypeError("Folder required");
  return client(["--folder", resolve(folder)], python, script);
}

export function connectProject(project, product, { python = "python", script } = {}) {
  if (typeof product !== "string" || !product) throw new TypeError("Product required");
  return client(["--project", resolve(project), "--product", product], python, script);
}

function client(selection, python, script) {
  const entry = script ? [resolve(script)] : ["-I", "-m", "salt_runtime.services.bridge"];
  const args = [...entry, ...selection];
  function send(message) {
    return new Promise((accept, reject) => {
      const request = Buffer.from(JSON.stringify(message, (_, value) => {
        if (typeof value === "number" &&
            (!Number.isFinite(value) || Math.abs(value) > Number.MAX_SAFE_INTEGER)) {
          throw new RangeError("Invalid JSON number");
        }
        if (["undefined", "function", "symbol"].includes(typeof value)) {
          throw new TypeError("JSON-compatible parameters required");
        }
        return value;
      }));
      if (request.length > 262144) throw new RangeError("Request exceeds 256 KiB");
      const child = spawn(python, args, {
        windowsHide: true, shell: false, stdio: ["pipe", "pipe", "ignore"]
      });
      const output = [];
      child.on("error", reject);
      child.stdin.on("error", reject);
      child.stdout.on("data", chunk => output.push(chunk));
      child.on("close", code => {
        try {
          const reply = JSON.parse(Buffer.concat(output).toString("utf8"));
          if (code !== 0 || reply.version !== 1 || !Object.hasOwn(reply, "result")) {
            throw new Error(reply.error || "Unexpected SALT response");
          }
          accept(reply.result);
        } catch (error) {
          reject(error);
        }
      });
      child.stdin.end(request);
    });
  };
  const call = (method, params = {}) => send({ method, params });
  function sales(method, text, options = {}) {
    if (typeof text !== "string" || !options || typeof options !== "object" ||
        Array.isArray(options) || Object.hasOwn(options, "text")) {
      throw new TypeError("Supply CSV text followed by an options object");
    }
    return call(method, {...options, text});
  }
  call.sales = {
    inspect: (text, options) => sales("sales.inspect", text, options),
    analyze: (text, options) => sales("sales.analyze", text, options)
  };
  call.batch = requests => send({ batch: requests });
  call.pipeline = (pipeline, inputs = {}, dry_run = false) => send({pipeline, inputs, dry_run});
  return call;
}
