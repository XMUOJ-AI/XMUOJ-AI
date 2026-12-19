"""One private CPU process, one request and one inference at a time. No document ingestion."""
import json
import signal
from http.server import BaseHTTPRequestHandler, HTTPServer

from bge import Encoder, MODEL, VERSION


class Queries(HTTPServer):
    request_queue_size = 16

    def handle_error(self, request, client_address):
        # Do not log request bodies or client details on broken connections.
        request.close()


class Handler(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        pass

    def reply(self, body):
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path != "/health":
            return self.send_error(404)
        self.reply({"model": MODEL, "version": VERSION})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/v1/embeddings" or not 0 < size <= 16384:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.get("model") != MODEL or body.get("version") != VERSION:
                raise ValueError()
            query = body["input"]
            if not isinstance(query, str) or not query.strip() or len(query) > 500:
                raise ValueError()
            self.reply({"embedding": encoder.encode(query, query=True), "version": VERSION})
        except (KeyError, ValueError, TypeError, RecursionError):
            self.send_error(400)


def stop(signum, frame):
    # As PID 1 a Python process cannot rely on the default termination action.
    # Set a flag only. HTTPServer.shutdown() would deadlock in the serving thread.
    global stopping
    stopping = True


if __name__ == "__main__":
    stopping = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    encoder = Encoder(".")
    encoder.encode("就绪", query=True)
    with Queries(("0.0.0.0", 8080), Handler) as server:
        server.timeout = .25
        while not stopping:
            server.handle_request()
