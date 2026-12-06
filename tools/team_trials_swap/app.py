import atexit
import json
import os
import subprocess
import sys
import threading
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from tools.team_trials_swap.core import preview_import, run_experiment


ROOT = Path(__file__).resolve().parents[2]
APP_DIR = Path(__file__).resolve().parent
MAX_REQUEST_BYTES = 256 * 1024 * 1024
JOBS = {}
JOBS_LOCK = threading.Lock()
ENGINE_LOCK = threading.Lock()


class EngineWorker:
    def __init__(self):
        self.process = None
        self.stderr_lines = deque(maxlen=40)
        self.stderr_thread = None

    def _binary_path(self):
        executable = "race_engine_rs_v2.exe" if os.name == "nt" else "race_engine_rs_v2"
        return ROOT / "target" / "release" / executable

    def _start(self):
        binary = self._binary_path()
        if not binary.exists():
            command = [
                "cargo", "build", "--release", "--locked", "--bin", "race_engine_rs_v2",
            ]
            built = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if built.returncode != 0:
                details = (built.stderr or built.stdout)[-4000:]
                raise RuntimeError(f"Could not build the race engine:\n{details}")
        if not binary.exists():
            raise RuntimeError(f"Build completed but engine executable was not created: {binary}")
        self.stderr_lines.clear()
        self.process = subprocess.Popen(
            [str(binary)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self.stderr_thread.start()

    def _drain_stderr(self):
        process = self.process
        if process is None or process.stderr is None:
            return
        for line in process.stderr:
            self.stderr_lines.append(line.rstrip())

    def simulate(self, request):
        with ENGINE_LOCK:
            if self.process is None or self.process.poll() is not None:
                self._start()
            process = self.process
            try:
                process.stdin.write(json.dumps(request, separators=(",", ":")) + "\n")
                process.stdin.flush()
                response = process.stdout.readline()
            except (BrokenPipeError, OSError) as error:
                details = "\n".join(self.stderr_lines)
                self.process = None
                raise RuntimeError(f"Race engine worker stopped: {error}\n{details}") from error
            if not response:
                return_code = process.poll()
                details = "\n".join(self.stderr_lines)
                self.process = None
                raise RuntimeError(
                    f"Race engine worker exited without a result (exit code {return_code}).\n{details}"
                )
            try:
                result = json.loads(response)
            except json.JSONDecodeError as error:
                raise RuntimeError(f"Race engine returned invalid JSON: {response[:500]}") from error
            if isinstance(result, dict) and result.get("error"):
                raise RuntimeError(f"Race engine rejected a simulation: {result['error']}")
            return result

    def close(self):
        process = self.process
        self.process = None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


ENGINE = EngineWorker()
atexit.register(ENGINE.close)


def _update_job(job_id, **values):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.update(values)


def _run_job(job_id, payload):
    _update_job(job_id, status="running", message="Starting the race engine")

    def set_progress(completed, total):
        _update_job(
            job_id,
            progress={"completed": completed, "total": total},
            message=f"Simulating race {completed} of {total}",
        )

    try:
        result = run_experiment(payload, ENGINE.simulate, set_progress)
    except Exception as error:
        _update_job(job_id, status="error", error=str(error), message="Run failed")
        return
    _update_job(job_id, status="complete", result=result, message="Run complete")


class RequestHandler(BaseHTTPRequestHandler):
    def _json(self, status, value):
        encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self):
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "0")
        except ValueError as error:
            raise ValueError("Invalid Content-Length") from error
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("Request body must be between 1 byte and 256 MiB")
        try:
            return json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("Request body must be valid UTF-8 JSON") from error

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._static("index.html", "text/html; charset=utf-8")
        if path == "/app.js":
            return self._static("app.js", "text/javascript; charset=utf-8")
        if path == "/character_data.json":
            return self._static("character_data.json", "application/json; charset=utf-8")
        if path == "/styles.css":
            return self._static("styles.css", "text/css; charset=utf-8")
        if path == "/api/health":
            return self._json(200, {"ok": True})
        if path.startswith("/api/jobs/"):
            job_id = path.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                if job is None:
                    return self._json(404, {"error": "Job not found"})
                return self._json(200, dict(job))
        return self._json(404, {"error": "Not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/preview":
                return self._json(200, preview_import(payload.get("files", [])))
            if path == "/api/run":
                with JOBS_LOCK:
                    if any(job["status"] in ("queued", "running") for job in JOBS.values()):
                        return self._json(409, {"error": "A test is already running"})
                    job_id = uuid.uuid4().hex
                    JOBS[job_id] = {
                        "id": job_id,
                        "status": "queued",
                        "progress": {"completed": 0, "total": 0},
                        "message": "Queued",
                    }
                thread = threading.Thread(target=_run_job, args=(job_id, payload), daemon=True)
                thread.start()
                return self._json(202, {"jobId": job_id})
            return self._json(404, {"error": "Not found"})
        except ValueError as error:
            return self._json(400, {"error": str(error)})
        except Exception as error:
            return self._json(500, {"error": str(error)})

    def _static(self, filename, content_type):
        path = APP_DIR / filename
        try:
            contents = path.read_bytes()
        except OSError as error:
            return self._json(500, {"error": f"Unable to read {filename}: {error}"})
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(contents)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(contents)

    def log_message(self, format_string, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), format_string % args))


def main():
    port = int(os.environ.get("TEAM_TRIALS_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), RequestHandler)
    print(f"Team Trials Swap Tester: http://127.0.0.1:{port}")
    print("Only this computer can connect. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        ENGINE.close()


if __name__ == "__main__":
    main()
