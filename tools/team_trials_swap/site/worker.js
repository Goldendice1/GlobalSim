const PYODIDE_VERSION = "0.28.2";
const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const siteRoot = new URL("./", self.location.href);
const encoder = new TextEncoder();
const decoder = new TextDecoder();

let pyodide;
let engine;
let engineHandles = new Map();
let activeRequestId;
let pythonBridgeRegistered = false;
const registeredGeometry = new Set();

function send(requestId, type, values = {}) {
  self.postMessage({ requestId, type, ...values });
}

async function fetchText(path) {
  const response = await fetch(new URL(path, siteRoot));
  if (!response.ok) throw new Error(`Unable to load ${path} (${response.status})`);
  return response.text();
}

async function initializePython(requestId) {
  if (pyodide) return;
  send(requestId, "status", { message: "Loading browser Python runtime..." });
  importScripts(`${PYODIDE_URL}pyodide.js`);
  pyodide = await loadPyodide({ indexURL: PYODIDE_URL });
  pyodide.FS.mkdirTree("/tools/team_trials_swap");
  pyodide.FS.mkdirTree("/data");
  pyodide.FS.mkdirTree("/examples");

  const assets = [
    ["tools/team_trials_swap/__init__.py", "/tools/team_trials_swap/__init__.py"],
    ["tools/team_trials_swap/core.py", "/tools/team_trials_swap/core.py"],
    ["tools/team_trials_swap/race_instance_courses.json", "/tools/team_trials_swap/race_instance_courses.json"],
    ["data/course_data.json", "/data/course_data.json"],
    ["data/v70-skill-data.json", "/data/v70-skill-data.json"],
    ["data/skill_data.json", "/data/skill_data.json"],
    ["examples/v77-settings.json", "/examples/v77-settings.json"],
  ];
  for (const [url, path] of assets) {
    send(requestId, "status", { message: `Loading ${url}...` });
    const response = await fetch(new URL(url, siteRoot));
    if (!response.ok) throw new Error(`Unable to load ${url} (${response.status})`);
    pyodide.FS.writeFile(path, new Uint8Array(await response.arrayBuffer()));
  }
  pyodide.runPython("import sys; sys.path.insert(0, '/')");
}

async function initializeEngine(requestId) {
  if (engine) return;
  send(requestId, "status", { message: "Loading race simulator WebAssembly..." });
  const response = await fetch(new URL("team_trials_swap_wasm.wasm", siteRoot));
  if (!response.ok) throw new Error(`Unable to load simulator (${response.status})`);
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer(), {});
  engine = instance.exports;
}

function allocate(text) {
  const bytes = encoder.encode(text);
  const pointer = engine.tt_alloc(bytes.length);
  if (!pointer) throw new Error("Unable to allocate simulator input");
  new Uint8Array(engine.memory.buffer, pointer, bytes.length).set(bytes);
  return { pointer, length: bytes.length };
}

function release(buffer) {
  engine.tt_free(buffer.pointer, buffer.length);
}

function outputText() {
  const pointer = engine.tt_output_ptr();
  const length = engine.tt_output_len();
  return decoder.decode(new Uint8Array(engine.memory.buffer, pointer, length).slice());
}

function checkStatus(status) {
  if (status !== 0) throw new Error(outputText() || "WebAssembly simulation failed");
}

function registerGeometry(courseId, contents) {
  if (registeredGeometry.has(courseId)) return;
  const buffer = allocate(contents);
  try {
    checkStatus(engine.tt_register_geometry(courseId, buffer.pointer, buffer.length));
    registeredGeometry.add(courseId);
  } finally {
    release(buffer);
  }
}

function simulate(requestJson) {
  const request = JSON.parse(String(requestJson));
  const seed = request.seed;
  const keyRequest = { ...request, seed: 0 };
  delete keyRequest.skillData;
  const key = JSON.stringify(keyRequest);
  let handle = engineHandles.get(key);
  if (handle === undefined) {
    const buffer = allocate(JSON.stringify(request));
    try {
      handle = engine.tt_prepare(buffer.pointer, buffer.length);
      if (handle < 0) throw new Error(outputText() || "Unable to prepare simulator");
    } finally {
      release(buffer);
    }
    engineHandles.set(key, handle);
  }
  checkStatus(engine.tt_run(handle, seed));
  return outputText();
}

function registerPythonBridge(requestId) {
  activeRequestId = requestId;
  if (pythonBridgeRegistered) return;
  pyodide.registerJsModule("team_trials_engine", {
    simulate,
    progress(completed, total) {
      send(activeRequestId, "progress", {
        completed: Number(completed),
        total: Number(total),
      });
    },
  });
  pythonBridgeRegistered = true;
}

async function preview(requestId, files) {
  await initializePython(requestId);
  const filesJson = JSON.stringify(files);
  pyodide.globals.set("__trial_files_json", filesJson);
  const result = pyodide.runPython(`
import json
from tools.team_trials_swap.core import preview_import
__trial_files = json.loads(__trial_files_json)
json.dumps(preview_import(__trial_files), separators=(",", ":"))
`);
  send(requestId, "preview", { preview: JSON.parse(result) });
}

async function run(requestId, input) {
  await initializePython(requestId);
  await initializeEngine(requestId);
  registerPythonBridge(requestId);

  pyodide.globals.set("__selected_runner_key", input.selectedRunnerKey);
  const courseIdsJson = pyodide.runPython(`
import json
from tools.team_trials_swap.core import _roster_from_file, _select_target_file, _sort_files, course_for_instance
__ordered_files = _sort_files(__trial_files)
__roster = _roster_from_file(__ordered_files[0])
__selected = next((row for row in __roster if row["runnerKey"] == __selected_runner_key), None)
if __selected is None:
    raise ValueError("Selected runner is not in the most recent Team Trials roster")
__history = _select_target_file(__ordered_files, __selected)
if not __history:
    raise ValueError("No matching historical races were found for the selected runner")
__course_ids = set()
for item, _target in __history:
    for race in item["data"]["race_start_params_array"]:
        course_id = course_for_instance(race.get("race_instance_id"))
        if course_id is not None:
            __course_ids.add(course_id)
json.dumps(sorted(__course_ids))
`);
  const courseIds = JSON.parse(courseIdsJson);
  if (courseIds.some((courseId) => !Number.isInteger(courseId))) {
    throw new Error("A race in this runner's history has no known course mapping.");
  }

  for (const courseId of courseIds) {
    if (registeredGeometry.has(courseId)) continue;
    send(requestId, "status", { message: `Loading course geometry ${courseId}...` });
    registerGeometry(
      courseId,
      await fetchText(`data/course_geometry/${courseId}.json`),
    );
  }

  engine.tt_reset();
  engineHandles = new Map();
  pyodide.globals.set("__experiment_json", JSON.stringify({
    selectedRunnerKey: input.selectedRunnerKey,
    candidates: input.candidates,
    samples: input.samples,
    seedBase: input.seedBase,
  }));
  const result = pyodide.runPython(`
import json
from tools.team_trials_swap.core import run_experiment
from team_trials_engine import simulate as __wasm_simulate, progress as __report_progress
__experiment = json.loads(__experiment_json)
__experiment["files"] = __trial_files
def __simulate(request):
    return json.loads(__wasm_simulate(json.dumps(request, separators=(",", ":"))))
def __progress(completed, total):
    __report_progress(completed, total)
json.dumps(run_experiment(__experiment, __simulate, __progress), separators=(",", ":"))
`);
  send(requestId, "complete", { result: JSON.parse(result) });
}

self.onmessage = async (event) => {
  const { requestId, type, files, input } = event.data;
  try {
    if (type === "preview") {
      await preview(requestId, files);
    } else if (type === "run") {
      await run(requestId, input);
    } else {
      throw new Error(`Unknown worker request: ${type}`);
    }
  } catch (error) {
    send(requestId, "error", { error: error.message || String(error) });
  }
};
