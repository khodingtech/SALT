"""Exercise the installed web UI in a local headless browser on a disposable workspace."""
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import threading

from salt_runtime.studio import Studio, Handler, Builder, Automate

SCRIPT = b"""
(async function () {
  const get = id => document.getElementById(id);
  const assert = (ok, label) => { if (!ok) throw Error(label); };
  const wait = async (test, label) => {
    for (let i=0; i<160; i++) {
      if (test()) return;
      await new Promise(resolve=>setTimeout(resolve,50));
    }
    throw Error(label);
  };
  const runCheck = async () => {
    get("test").click();
    await wait(()=>!get("app").inert && get("panel").querySelector(".success"), "test result");
  };
  let message = "passed";
  try {
    await wait(()=>!get("app").hidden, "initial load");
    assert(get("steps").querySelectorAll(".card").length===5, "five cards");
    await runCheck();
    assert(get("panel").textContent.includes("2100.50"), "sales total");
    get("steps").querySelector(".card").click();
    assert(get("panel").textContent.includes("inserted"), "inspect step");
    get("workflow").value="machine";
    get("workflow").dispatchEvent(new Event("change"));
    await runCheck();
    assert(get("panel").textContent.includes('"pending": 1'), "fault alert");
    get("inputsTab").click();
    const fault=get("panel").querySelector("select");
    fault.value="false";
    fault.dispatchEvent(new Event("change"));
    await runCheck();
    assert(get("steps").querySelector(".skipped"), "skipped alert");
    assert(get("panel").textContent.includes('"pending": 0'), "isolated run");
    const tool=get("tools").querySelector(".item");
    const transfer=new DataTransfer();
    tool.dispatchEvent(new DragEvent("dragstart",{dataTransfer:transfer}));
    get("steps").querySelector(".drop").dispatchEvent(new DragEvent("drop",{dataTransfer:transfer}));
    assert(get("steps").querySelectorAll(".card").length===4,"insert");
    get("undo").click();
    assert(get("steps").querySelectorAll(".card").length===3,"undo");
    get("save").click();
    get("dialogBody").querySelector("input").value="test-copy";
    get("dialogBody").querySelector("button").click();
    await wait(()=>get("workflow").value==="file:test-copy","save");
    get("automate").click();
    await wait(()=>get("jobName")?.closest("details").open, "create schedule form");
    get("jobName").value="demo";
    get("enableJob").click();
    await wait(()=>get("jobStatus")?.textContent==="Completed", "scheduled workflow");
    assert(get("jobDetail").textContent.includes("pending"), "scheduled output");
    get("job-pause").click();
    await wait(()=>get("jobStatus")?.textContent==="Paused","pause");
    get("job-resume").click();
    await wait(()=>get("jobStatus")?.textContent==="Completed","resume");
    const closed = new Promise(resolve=>get("dialog").addEventListener("close",resolve,{once:true}));
    get("close").click();
    await closed;
    // The earlier input edit is intentionally separate from the saved plan.
    // Approve discarding only this disposable fixture when switching templates.
    const originalConfirm=window.confirm;
    try {
      window.confirm=question=>question.startsWith("Replace the current edits?");
      get("workflow").value="business";
      get("workflow").dispatchEvent(new Event("change"));
    } finally { window.confirm=originalConfirm; }
    assert(get("workflow").value==="business","switched to sales");
    get("connectors").click();
    await wait(()=>get("jobs")?.value==="demo" && !get("enableJob").disabled,"inbox form");
    assert(get("trigger").value==="inbox","selected trigger");
    get("jobName").value="counter";
    get("enableJob").click();
    await wait(()=>get("deliveryFile") && !get("enableJob").disabled,"inbox created");
    const files=new DataTransfer();
    files.items.add(new File([["id,branch,sales,units","S1,Acornhoek,1250.50,2"].join(String.fromCharCode(10))],
                              "day1.csv",{type:"text/csv"}));
    get("deliveryFile").files=files.files;
    get("deliveryFile").dispatchEvent(new Event("change"));
    await wait(()=>get("jobDetail").textContent.includes("1250.50"), "CSV through connector");
    assert(get("jobDetail").textContent.includes("file.day1.csv"),"delivery receipt");
    get("webhook").click();
    await wait(()=>get("jobDetail").textContent.includes("/v1/inboxes/counter"),"webhook details");
    get("close").click();
    get("guide").click();
    get("guideQuestion").value="How can I search my own documents?";
    get("guideSubmit").click();
    await wait(()=>get("guideOpen"),"document suggestion");
    assert(get("workflow").value==="business","no automatic change");
    get("guideOpen").click();
    assert(get("workflow").value==="documents","document template");
    await runCheck();
    assert(get("panel").textContent.includes("Fridays") &&
           get("panel").textContent.includes("shop-handbook"),"document citation");
    assert(document.body.scrollWidth <= innerWidth, "page width");
  } catch (e) { message = String(e).slice(0,150); }
  await fetch("/test-result", {method:"POST", headers:{"Authorization":"Bearer "+sessionStorage.getItem("salt")},
                                        body:JSON.stringify(message)});
})();
"""


class TestHandler(Handler):
    def do_GET(self):
        if self.path == "/browser-test.js" and self.headers.get("Host") == self.server.host:
            return self.send(200, SCRIPT, "text/javascript")
        super().do_GET()

    def send(self, code, body, mime="application/json"):
        if self.path == "/builder" and code == 200:
            body = body.replace(b"</body>", b'<script defer src="/browser-test.js"></script></body>')
        super().send(code, body, mime)

    def do_POST(self):
        if self.path == "/test-result" and self.headers.get("Authorization") == "Bearer "+self.server.token:
            self.server.result = json.loads(self.rfile.read(min(1024, int(self.headers["Content-Length"]))))
            self.send(200, {})
            self.server.finished.set()
            return
        super().do_POST()


def check():
    browser = (shutil.which("chrome") or shutil.which("msedge") or
               next((str(file) for base in ("ProgramFiles", "ProgramFiles(x86)")
                     for app in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                     if (file := Path(os.environ.get(base, ""))/app).is_file()), None))
    if not browser:
        raise RuntimeError("Install Chrome or Edge for the optional browser test.")
    with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), TestHandler) as server:
        server.model = Studio(folder, Path(folder)/"jobs.db")
        server.host = f"127.0.0.1:{server.server_port}"
        server.token = secrets.token_urlsafe(32)
        server.finished = threading.Event()
        server.builder = Builder(server.model.files)
        server.automate = Automate(folder)
        worker = threading.Thread(target=server.automate.worker, args=(server.finished,), daemon=True)
        worker.start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        profile = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        proc = subprocess.Popen([browser, "--headless=new", "--no-first-run", "--disable-gpu",
                                 "--disable-background-networking", "--window-size=1366,768",
                                 "--user-data-dir="+profile.name, f"http://{server.host}/builder#{server.token}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            assert server.finished.wait(35), "Studio browser test timed out"
            assert server.result == "passed", server.result
            assert (Path(folder)/"test-copy.pipeline.json").is_file()
            print("::notice::Studio browser passed sales, machine, edit, drop, undo, save, results, scheduling, pause, resume, CSV inbox, webhook details, guide and document citation")
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            server.finished.set()
            worker.join()
            server.shutdown()
            profile.cleanup()


if __name__ == "__main__":
    check()
