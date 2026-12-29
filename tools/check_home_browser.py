"""Check installed Home and the builder handoff with a temporary test harness."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import threading

from salt_runtime.studio import Studio, serve
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_builder_browser import TestHandler

PROBE = b"""
(async()=>{
  const el=id=>document.getElementById(id);
  const check=(ok,message)=>{if(!ok)throw Error(message)};
  const wait=async(test,label)=>{
    for(let i=0;i<200;i++){
      if(test())return;
      await new Promise(resolve=>setTimeout(resolve,40));
    }
    throw Error(label);
  };
  const click=key=>document.querySelector('[data-key="'+key+'"]').click();
  const set=(key,v)=>{el(key).value=v;el(key).dispatchEvent(new Event('input'));};
  const run=async(text)=>{
    el("run").click();
    await wait(()=>!el("run").disabled && !el("result").hidden,"waiting for "+text);
    check(el("headline").textContent.includes(text),text+" got "+el("headline").textContent);
    check(document.documentElement.scrollWidth<=innerWidth,"overflow on "+text);
  };
  let message="passed";
  try {
    if(location.pathname==="/home") {
      await wait(()=>!el("workspace").hidden,"loading home");
      check(!location.hash,"token removed");
      await run("2,100.50");
      set("amount0","900");
      check(el("result").hidden,"edited input must invalidate results");
      await run("tied");
      el("restore").click();check(el("amount0").value==="1200.50","reset default");
      click("machine");await run("One local alert");
      set("signal","false");await run("No alert");
      click("connect");await run("notice delivered");
      click("resume");await run("2 labels");
      el("directory").open=true;set("filter","rag.index");
      check(el("matches").children.length===1,"service search");
      el("guide").click();set("question","What is SALT?");
      el("askForm").requestSubmit();await wait(()=>!el("source").hidden,"guide source");
      el("close").click();
      click("documents");await run("Fridays");
      set("query","What is the pension rate?");await run("No supported answer");
      set("passage","The shop opens on Monday.");set("query","When does the shop open?");
      await run("Monday");
      el("develop").open=true;
      let downloaded="";
      HTMLAnchorElement.prototype.click=function(){downloaded=this.download;};
      el("starter").click();await wait(()=>downloaded==="salt-documents.zip","download");
      check(!el("starter").disabled,"download unlocked");
      el("builder").click();
      return;
    }
    await wait(()=>!el("app").hidden,"open workflow builder");
    check(el("workflow").value==="documents","document template handoff");
    el("test").click();
    await wait(()=>el("panel").textContent.includes("Monday"),"edited document handoff");
    check(!sessionStorage.getItem("salt-home-task"),"one-use handoff");
  }catch(error){message=String(error).slice(0,180);}
  await fetch("/test-result",{method:"POST",headers:{Authorization:"Bearer "+sessionStorage.getItem("salt")},
    body:JSON.stringify(message)});
})();
"""


class Probe(TestHandler):
    def do_GET(self):
        if self.path == "/browser-test.js" and self.headers.get("Host") == self.server.host:
            return self.send(200, PROBE, "text/javascript")
        super().do_GET()

    def send(self, code, body, mime="application/json"):
        if self.path == "/home" and code == 200 and mime == "text/html":
            body = body.replace(b"</body>", b'<script defer src="/browser-test.js"></script></body>')
        super().send(code, body, mime)


def check(width):
    chrome = (shutil.which("chrome") or shutil.which("msedge") or
              next((str(path) for base in ("ProgramFiles", "ProgramFiles(x86)")
                    for exe in ("Google/Chrome/Application/chrome.exe",
                                "Microsoft/Edge/Application/msedge.exe")
                    if (path := Path(os.environ.get(base, ""))/exe).is_file()), None))
    if not chrome:
        raise RuntimeError("Chrome or Edge needed for browser test")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with serve(Studio(tmp, Path(tmp)/"jobs.db")) as server:
            server.RequestHandlerClass = Probe
            server.finished = threading.Event()
            threading.Thread(target=server.serve_forever, daemon=True).start()
            process = subprocess.Popen([chrome, "--headless=new", "--no-first-run",
                "--disable-background-networking", "--disable-gpu", f"--window-size={width},810",
                "--user-data-dir="+str(Path(tmp)/"profile"), f"http://{server.host}/home#{server.token}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                if not server.finished.wait(35):
                    raise RuntimeError(f"Home timed out at {width}")
                if server.result != "passed":
                    raise RuntimeError(f"Home at {width} failed {server.result}")
                print(f"::notice::Home passed at {width} with five demos, guide, starter and builder handoff")
            finally:
                process.terminate()
                process.wait(timeout=8)
                server.shutdown()


if __name__ == "__main__":
    for size in (1366, 390):
        check(size)
