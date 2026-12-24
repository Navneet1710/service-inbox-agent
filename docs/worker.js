// Only fixed public assets are fetched. File contents are passed as data, never as Python source.
const cdn = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
async function boot() {
  importScripts(cdn + "pyodide.js");
  const runtime = await loadPyodide({indexURL: cdn});
  await Promise.all([
    runtime.loadPackage("sqlite3"),
    ...["run.py", "policy.py", "model.py", "browser_agent.py"].map(async name => {
      const response = await fetch(name);
      if (!response.ok) throw Error("Missing agent module");
      runtime.FS.writeFile(name, await response.text());
    })
  ]);
  runtime.runPython("from browser_agent import evaluate");
  self.onmessage = ({data}) => {
    try {
      const evaluate = runtime.globals.get("evaluate");
      const result = JSON.parse(evaluate(data));
      evaluate.destroy();
      self.postMessage(result);
    } catch {
      self.postMessage({error: "Processing failed. Check the export format or try the Python command locally."});
    } finally {
      self.close();
    }
  };
  self.postMessage({ready: true});
}
boot().catch(() => self.postMessage({error: "Python could not load. Check your connection to jsDelivr and try again."}));
