"""Run with the installed wheel in an isolated environment, optionally with Node."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", action="store_true")
    options = parser.parse_args()
    script = "salt-services.exe" if sys.platform == "win32" else "salt-services"
    exe = Path(sysconfig.get_path("scripts")) / script
    with tempfile.TemporaryDirectory() as tmp:
        def call(method, **params):
            raw = json.dumps({"method": method, "params": params}).encode()
            reply = subprocess.check_output([str(exe), "--folder", "test app"],
                                            cwd=tmp, input=raw, timeout=20)
            return json.loads(reply)["result"]

        assert "events.pending" in call("catalog")
        assert call("ask", question="What is SALT?")["topic"] == "purpose"
        assert call("events.publish", topic="meter", event_id="test-1", payload=23.0)["created"]
        engine = exe.with_name("salt-engine" + exe.suffix)
        Path(tmp, "orders.csv").write_text("branch,sales,units\nAcornhoek,12.50,1\n")
        summary = json.loads(subprocess.check_output([
            str(engine), "summary", "orders.csv", "--workers", "2"], cwd=tmp, timeout=30))
        assert summary["results"]["sales"][0]["total"] == "12.50"
        print("::notice::Installed Engine CLI checked sales totals")
        data_exe = exe.with_name("salt-data" + exe.suffix)
        assert b"Repeat run processed 0" in subprocess.check_output(
            [str(data_exe), "demo"], cwd=tmp, timeout=20)
        progress = call("data.import_csv", dataset="store", key="id", schema={"id": "text"},
                        text="id\n01\n02", batch_size=1, max_batches=1)
        assert progress["processed"] == 1 and not progress["complete"]
        kit = exe.with_name("salt-kit" + exe.suffix)
        def run_kit(*args):
            return subprocess.check_output([str(kit), *args], cwd=tmp, timeout=25)

        assert json.loads(run_kit("demo", "--json"))["delivery"]["created"] == 1
        assert json.loads(run_kit("demo", "--json"))["compute"]["cache"] == "hit"
        run_kit("demo", "--html", "demo.html")
        assert "shop-handbook" in (Path(tmp) / "demo.html").read_text(encoding="utf-8")
        assert b"Acornhoek" in run_kit("showcase")
        for kind in ("business", "machine", "documents"):
            run_kit("init", kind, "--template", kind)
            work = Path(tmp) / kind
            args = ("pipeline", kind+"/salt.json", "app", kind+"/pipelines/main.json",
                    "--inputs", kind+"/inputs/sample.json")
            assert json.loads(run_kit(*args, "--dry-run"))["dry_run"]
            assert json.loads(run_kit(*args))["ok"]
            assert json.loads(subprocess.check_output([sys.executable, "main.py"],
                                                      cwd=work, timeout=20))["ok"]
            subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                           cwd=work, check=True, timeout=20)
        answer = json.loads(run_kit("question", "business/salt.json", "app", "orders", "total sales"))
        assert answer["values"][0]["value"] == "3900.50"
        example = Path(__file__).resolve().parents[1] / "examples/app"
        Path(tmp, "sales-app.csv").write_bytes((example / "orders.csv").read_bytes())
        Path(tmp, "sales-app.json").write_bytes((example / "salt.json").read_bytes())
        if sys.platform == "win32":
            test = Path(__file__).resolve().with_name("check_bridge.ps1")
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                            str(test), sys.executable], cwd=tmp, timeout=30, check=True)
        run_kit("init", "starter")
        relay = ("relay", "starter/salt.json", "shop", "desk", "stock")
        message = {"method": "events.publish_many", "params": {"events": [
            {"topic": "stock", "event_id": "sample-1", "payload": {"units": 2}}]}}
        subprocess.run([str(exe), "--project", "starter/salt.json", "--product", "shop"],
                       cwd=tmp, input=json.dumps(message).encode(), check=True, timeout=20)
        assert json.loads(run_kit(*relay))["ready"] == 1
        assert json.loads(run_kit(*relay, "--send"))["acknowledged"] == 1
        assert json.loads(run_kit(*relay))["ready"] == 0
        project = Path(tmp) / "starter"
        subprocess.run([sys.executable, "main.py"], cwd=project, check=True, timeout=30)
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                       cwd=project, check=True, timeout=30)
        report = json.loads(run_kit("monitor", "starter/salt.json", "--verify"))
        assert report["shop"]["databases"]["data"]["records"] == 2
        if options.node:
            adapter = Path(__file__).resolve().parents[1] / "integrations/node/salt.mjs"
            program = """
                const {connect, connectProject} = await import(process.argv[1]);
                const {readFileSync} = await import("node:fs");
                const read = path => JSON.parse(readFileSync(path, "utf8"));
                const business = connectProject("business/salt.json", "app", {python:process.argv[2]});
                const csv = readFileSync("sales-app.csv", "utf8");
                const sales = connectProject("sales-app.json", "shop", {python:process.argv[2]});
                const info = await sales.sales.inspect(csv);
                const summary = await sales.sales.analyze(csv);
                if (info.count !== 4 || summary.sales !== "3900.50" || summary.duplicates !== 1)
                    throw Error("Sales bridge mismatch");
                const issues = await sales.sales.analyze(csv.trimEnd()+"\\n003,Acornhoek,901");
                if (!issues.rejected || Object.hasOwn(issues,"sales")) throw Error("Partial result");
                const mapped = await sales.sales.analyze("ref;shop;amount\\n1;A;5,25", {
                  columns:{id:"ref",branch:"shop",sales:"amount"}, style:"decimal-comma", question:"total sales"
                });
                if (mapped.sales !== "5.25") throw Error("Wrong custom mapping");
                console.log("::notice::Installed Node sales checks passed");
                const pipeline = await business.pipeline(read("business/pipelines/main.json"),
                                                        read("business/inputs/sample.json"));
                if (!pipeline.ok || pipeline.output.values[0].value !== "2100.50")
                    throw Error("Pipeline failed");
                const desk = connectProject("starter/salt.json", "desk", {python:process.argv[2]});
                const results = await desk.batch([
                  {method:"rag.index", params:{source:"policy",text:"Stock alerts go to managers."}},
                  {method:"rag.answer",params:{question:"Stock alerts?"}},
                  {method:"state.get",params:{key:"denied"}},
                  {method:"monitor.snapshot"}
                ]);
                if (results[1].result.citations[0].source !== "policy" ||
                    results[2].error !== "invalid_request" ||
                    results[3].result.databases.knowledge.documents !== 1) throw Error("Connect check");
                const call = connect("test app", {python:process.argv[2]});
                const report = await call("data.import_csv", {
                  dataset:"store", key:"id", schema:{id:"text"}, text:"id\\n01\\n02"
                });
                if (report.newly_processed !== 1 || report.inserted !== 2) throw Error("Resume failed");
                const shop = connectProject("starter/salt.json", "shop", {python:process.argv[2]});
                const query = {method:"compute.summarize",
                    params:{dataset:"products", columns:["quantity"], use_cache:true}};
                const reports = await shop.batch([query, query]);
                if (reports[0].result.rows_scanned !== 2 || reports[1].result.cache !== "hit")
                    throw Error("Compute cache failed");
                const [vectors] = await desk.batch([{method:"compute.embed_many",
                    params:{texts:["Brush", "Brush"]}}]);
                if (vectors.result.vectors.length !== 1) throw Error("Embedding batch failed");
                await call("cache.put", {key:"latest", value:42});
                if ((await call("cache.get", {key:"latest"})).value !== 42)
                    throw Error("Cache restart failed");
                const [event] = await call("events.pending");
                if (event.payload !== 23) throw Error("Unexpected reading");
                await call("state.put", {key:"sample", value:event.payload});
                await call("events.ack", {event_id:event.event_id});
            """
            subprocess.run(["node", "--input-type=module", "-e", program,
                            adapter.as_uri(), sys.executable], cwd=tmp, check=True, timeout=45)
            run_kit("export", "starter/salt.json", "desk", "vectors.jsonl")
            assert json.loads((Path(tmp)/"vectors.jsonl").read_text())["source"] == "policy"
            assert call("data.status", import_id=progress["import_id"])["complete"]
            assert call("state.get", key="sample")["value"] == 23
            assert call("events.pending") == []
        else:
            assert call("events.pending")[0]["payload"] == 23
        print("Installed SALT services passed. Node integration checked:", options.node)


if __name__ == "__main__":
    main()
