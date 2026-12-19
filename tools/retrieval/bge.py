"""Pinned offline document encoder and online query encoder, without model downloads."""
from hashlib import file_digest
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

FILES = {"model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
         "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"}
PREFIX = "为这个句子生成表示以用于检索相关文章："
MODEL = "bge-small-zh-v1.5"
VERSION = "bge-zh-v1.5-int8-15b717c3-48cea5d4-cls512"


class Encoder:
    def __init__(self, directory):
        directory = Path(directory)
        for name, digest in FILES.items():
            with (directory / name).open("rb") as handle:
                if file_digest(handle, "sha256").hexdigest() != digest:
                    raise ValueError("Unexpected model artifact: " + name)
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.session = ort.InferenceSession(str(directory / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)

    def encode(self, text, *, query):
        ids = np.asarray([self.tokenizer.encode((PREFIX if query else "") + text).ids], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        vector = self.session.run(["last_hidden_state"], inputs)[0][0, 0]
        if vector.shape != (512,) or not np.isfinite(vector).all() or np.linalg.norm(vector) < 1e-8:
            raise ValueError("Invalid model output")
        return (vector / np.linalg.norm(vector)).tolist()
