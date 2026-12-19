"""Test-only OpenAI-compatible embedding endpoint for the isolated Docker network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from hashlib import sha256

from evaluate import FILES, Tokenizer, np, ort, unit

for name, digest in FILES.items():
    if sha256(Path(name).read_bytes()).hexdigest() != digest:
        raise RuntimeError("Unexpected model artifact " + name)
options = ort.SessionOptions()
options.intra_op_num_threads = options.inter_op_num_threads = 1
session = ort.InferenceSession("model_quantized.onnx", options, providers=["CPUExecutionProvider"])
tokenizer = Tokenizer.from_file("tokenizer.json")
tokenizer.enable_truncation(max_length=512)


def encode(text):
    ids = np.asarray([tokenizer.encode(text).ids], dtype=np.int64)
    inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
    return unit(session.run(["last_hidden_state"], inputs)[0][0, 0]).tolist()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if self.path != "/v1/embeddings" or not 0 < size <= 1024 * 1024:
            return self.send_error(400)
        try:
            request = json.loads(self.rfile.read(size))
            texts = request["input"]
            if (request["model"] != "bge-small-zh-v1.5" or not isinstance(texts, list) or not 1 <= len(texts) <= 32
                    or any(not isinstance(x, str) or not x or len(x) > 8000 for x in texts)):
                raise ValueError()
        except (KeyError, ValueError, TypeError):
            return self.send_error(400)
        body = json.dumps({"data": [{"index": i, "embedding": encode(x)} for i, x in enumerate(texts)]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
