from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import tempfile
import webbrowser
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from cog_trace.annotation.review import check_annotation


class AnnotationStore:
    def __init__(self, dataset: Path, output: Path) -> None:
        self.dataset_path = dataset
        self.output_path = output
        self.windows = json.loads(dataset.read_text(encoding="utf-8"))
        self.by_id = {item["window_id"]: item for item in self.windows}
        if len(self.by_id) != len(self.windows):
            raise ValueError("annotation dataset contains duplicate window IDs")
        self.annotations: dict[str, dict] = {}
        if output.exists():
            for line in output.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    item = json.loads(line)
                    if item.get("window_id") in self.by_id:
                        self.annotations[item["window_id"]] = item

    def summaries(self) -> list[dict]:
        result = []
        for window in self.windows:
            annotation = self.annotations.get(window["window_id"], {})
            result.append(
                {
                    "window_id": window["window_id"],
                    "display_index": window["display_index"],
                    "trajectory_id": window["trajectory_id"],
                    "repository": window["repository"],
                    "anchor_step": window["anchor_step"],
                    "status": annotation.get("status", "unstarted"),
                }
            )
        return result

    def get(self, window_id: str) -> dict:
        window = self.by_id[window_id]
        annotation = self.annotations.get(window_id, {})
        public_window = {
            key: value
            for key, value in window.items()
            if key not in {"category", "machine_suggestion"}
        }
        suggestion = window.get("machine_suggestion", {})
        public_window["focal_spans"] = {
            key: suggestion[key]
            for key in (
                "claim_event_id",
                "claim_span",
                "evidence_event_id",
                "evidence_span",
                "first_event_id",
                "second_event_id",
            )
            if suggestion.get(key)
        }
        return {
            "window": public_window,
            "annotation": annotation,
            "review": check_annotation(window, annotation)
            if annotation
            else {"errors": [], "warnings": []},
        }

    def save(self, window_id: str, annotation: dict) -> dict:
        window = self.by_id[window_id]
        clean = dict(annotation)
        clean["window_id"] = window_id
        clean["trajectory_id"] = window["trajectory_id"]
        clean["updated_at"] = datetime.now(UTC).isoformat()
        self._ground_spans(window, clean)
        review = check_annotation(window, clean)
        if clean.get("status") == "complete" and review["errors"]:
            return {"saved": False, "review": review}
        self.annotations[window_id] = clean
        self._flush()
        return {"saved": True, "review": review, "annotation": clean}

    @staticmethod
    def _ground_spans(window: dict, annotation: dict) -> None:
        events = {event["event_id"]: event for event in window.get("events", [])}
        for prefix in ("claim", "evidence"):
            event = events.get(annotation.get(f"{prefix}_event_id", ""))
            span = annotation.get(f"{prefix}_span", "")
            if not event or not span:
                continue
            display_text = event.get("display_text") or ""
            raw_text = event.get("raw_text") or ""
            if span in display_text:
                source_text = display_text
                source_field = "display_text"
            elif span in raw_text:
                source_text = raw_text
                source_field = "raw_text"
            else:
                continue
            start = source_text.index(span)
            annotation[f"{prefix}_source_field"] = source_field
            annotation[f"{prefix}_span_start"] = start
            annotation[f"{prefix}_span_end"] = start + len(span)
            annotation[f"{prefix}_content_hash"] = hashlib.sha256(source_text.encode()).hexdigest()

    def _flush(self) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        ordered = [
            self.annotations[item["window_id"]]
            for item in self.windows
            if item["window_id"] in self.annotations
        ]
        payload = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in ordered)
        fd, temporary = tempfile.mkstemp(
            prefix=f".{self.output_path.name}.", dir=self.output_path.parent, text=True
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.output_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def conflicts(self) -> dict:
        rows = []
        for window_id, annotation in self.annotations.items():
            review = check_annotation(self.by_id[window_id], annotation)
            if review["errors"] or review["warnings"]:
                rows.append(
                    {
                        "window_id": window_id,
                        "display_index": self.by_id[window_id]["display_index"],
                        "trajectory_id": self.by_id[window_id]["trajectory_id"],
                        **review,
                    }
                )
        completed = sum(item.get("status") == "complete" for item in self.annotations.values())
        return {"completed": completed, "total": len(self.windows), "items": rows}


def _handler(store: AnnotationStore, static_root: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def _json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = unquote(urlparse(self.path).path)
            if path == "/api/windows":
                self._json(store.summaries())
                return
            if path == "/api/conflicts":
                self._json(store.conflicts())
                return
            if path.startswith("/api/windows/"):
                window_id = path.removeprefix("/api/windows/")
                if window_id not in store.by_id:
                    self._json({"error": "unknown window"}, HTTPStatus.NOT_FOUND)
                    return
                self._json(store.get(window_id))
                return
            relative = "index.html" if path == "/" else path.lstrip("/")
            target = (static_root / relative).resolve()
            if static_root.resolve() not in target.parents and target != static_root.resolve():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            body = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            path = unquote(urlparse(self.path).path)
            if not path.startswith("/api/windows/") or not path.endswith("/annotation"):
                self._json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
                return
            window_id = path.removeprefix("/api/windows/").removesuffix("/annotation")
            if window_id not in store.by_id:
                self._json({"error": "unknown window"}, HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length))
            except (ValueError, json.JSONDecodeError):
                self._json({"error": "invalid JSON"}, HTTPStatus.BAD_REQUEST)
                return
            result = store.save(window_id, payload)
            self._json(
                result, HTTPStatus.OK if result["saved"] else HTTPStatus.UNPROCESSABLE_ENTITY
            )

    return Handler


def run_server(dataset: Path, output: Path, host: str, port: int) -> None:
    dataset = dataset.resolve()
    output = output.resolve()
    static_root = Path(__file__).with_name("ui")
    store = AnnotationStore(dataset, output)
    server = ThreadingHTTPServer((host, port), _handler(store, static_root))
    url = f"http://{host}:{port}"
    print(f"CURE annotation UI: {url}")
    print(f"Dataset: {dataset}")
    print(f"Autosave: {output}")
    if host in {"127.0.0.1", "localhost"}:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
