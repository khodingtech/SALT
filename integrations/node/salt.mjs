// Node.js client for trusted local programs. Each call starts one short-lived process.
import { spawn } from "node:child_process";
import { resolve } from "node:path";

export function connect(folder, { python = "python", script } = {}) {
  if (typeof folder !== "string" || !folder) throw new TypeError("Folder required");
  const entry = script ? [resolve(script)] : ["-I", "-m", "salt_runtime.services.bridge"];
  const args = [...entry, "--folder", resolve(folder)];
  return function call(method, params = {}) {
    return new Promise((accept, reject) => {
      const request = Buffer.from(JSON.stringify({ method, params }, (_, value) => {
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
}
