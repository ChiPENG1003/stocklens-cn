"""Run the StockLens UI and API together on a native Python server."""

from http import HTTPStatus
import json
import mimetypes
import os
from pathlib import Path
from threading import RLock
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from .workbench import Workbench, WorkbenchError

ROOT = Path(__file__).resolve().parents[1]
MAX_REQUEST_BYTES = 64 * 1024
SOURCE_FILES = frozenset({"app.js", "runtime.js", "styles.css"})


def create_application(root=ROOT, snapshot_file=None):
    data_file = Path(snapshot_file) if snapshot_file is not None else root / "data" / "snapshot.json"
    workbench = None
    loaded_version = None
    failed_refresh = False
    lock = RLock()

    def get_workbench(refresh=False):
        nonlocal workbench, loaded_version, failed_refresh
        with lock:
            if workbench is None or refresh or failed_refresh:
                try:
                    stat = data_file.stat()
                    version = (stat.st_mtime_ns, stat.st_size)
                    if workbench is None or version != loaded_version:
                        snapshot = json.loads(data_file.read_text(encoding="utf-8"))
                        if workbench is None:
                            workbench = Workbench(snapshot)
                        else:
                            workbench.replace_snapshot(snapshot)
                        loaded_version = version
                except (OSError, ValueError) as error:
                    failed_refresh = True
                    raise WorkbenchError("数据快照读取或校验失败。") from error
                failed_refresh = False
            return workbench

    def application(environ, start_response):
        def reply(status, body, mime="application/json; charset=utf-8", extra=()):
            start_response(f"{status.value} {status.phrase}", [
                ("Content-Type", mime), ("Content-Length", str(len(body))),
                ("X-Content-Type-Options", "nosniff"), *extra,
            ])
            return [b"" if environ["REQUEST_METHOD"] == "HEAD" else body]

        def json_reply(status, payload):
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            return reply(status, body, extra=(("Cache-Control", "no-store"),))

        path = environ["PATH_INFO"]
        method = environ["REQUEST_METHOD"]
        if path == "/api/workbench":
            if method != "POST":
                return json_reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "仅支持 POST 请求。"})
            try:
                size = int(environ.get("CONTENT_LENGTH") or "0")
                if size < 0:
                    raise ValueError
                if size > MAX_REQUEST_BYTES:
                    return json_reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "请求内容过长。"})
                request = json.loads(environ["wsgi.input"].read(size))
                operation = request["method"]
                if not isinstance(operation, str):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return json_reply(HTTPStatus.BAD_REQUEST, {"error": "请求格式无效。"})
            try:
                active = get_workbench(refresh=operation in {"refresh", "checkMonitor"})
                action = "initialize" if operation == "refresh" else operation
                return json_reply(HTTPStatus.OK, {"data": active.dispatch(action, request.get("payload"))})
            except WorkbenchError as error:
                status = HTTPStatus.SERVICE_UNAVAILABLE if "数据快照" in str(error) else HTTPStatus.BAD_REQUEST
                return json_reply(status, {"error": str(error)})
        if method not in {"GET", "HEAD"}:
            return json_reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "只支持读取网页资源。"})
        if path in {"/", "/index.html"}:
            file = root / "index.html"
        elif path.startswith("/src/") and path.removeprefix("/src/") in SOURCE_FILES:
            file = root / path.lstrip("/")
        else:
            return json_reply(HTTPStatus.NOT_FOUND, {"error": "资源不存在。"})
        try:
            contents = file.read_bytes()
        except OSError:
            return json_reply(HTTPStatus.NOT_FOUND, {"error": "资源不存在。"})
        if file.name == "index.html":
            contents = contents.replace(
                b"<head>", b'<head>\n  <meta name="stocklens-runtime" content="api">', 1
            )
        mime = {
            ".js": "text/javascript", ".css": "text/css", ".html": "text/html",
        }.get(file.suffix, mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        return reply(HTTPStatus.OK, contents, f"{mime}; charset=utf-8", (("Cache-Control", "no-cache"),))

    return application


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


application = create_application(snapshot_file=os.environ.get("STOCKLENS_SNAPSHOT") or None)


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "4173"))
    with make_server(host, port, application, server_class=ThreadingWSGIServer) as server:
        print(f"Local: http://{host}:{server.server_port}/", flush=True)
        server.serve_forever()
