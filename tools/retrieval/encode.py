"""Read a trusted private export, encode only unseen passages, emit no raw text in the result."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from bge import Encoder, VERSION, np

SPLIT = "chunk1200-step1000-window360-stride300-v1"


def encode_passage(model, text):
    # Overlap Chinese windows to retain the end of long teaching chunks.
    parts = []
    for start in range(0, len(text), 300):
        parts.append(model.encode(text[start:start+360], query=False))
        if start + 360 >= len(text):
            break
    mean = np.mean(parts, axis=0)
    return (mean / np.linalg.norm(mean)).tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    model = None
    count = encoded = 0
    with sqlite3.connect(args.cache) as db, args.manifest.open(encoding="utf8") as source, args.output.open("x", encoding="utf8") as out:
        db.execute("CREATE TABLE IF NOT EXISTS vectors (fingerprint TEXT PRIMARY KEY, embedding TEXT)")
        for line in source:
            record = json.loads(line)
            text = record.pop("text")
            digest = sha256("\n".join((VERSION, SPLIT, text)).encode()).hexdigest()
            if (set(record) != {"version", "split", "id", "fingerprint"} or record["version"] != VERSION
                    or record["split"] != SPLIT or record["fingerprint"] != digest):
                raise ValueError("Unexpected manifest format or content")
            row = db.execute("SELECT embedding FROM vectors WHERE fingerprint = ?", [digest]).fetchone()
            if row is None:
                model = model or Encoder(args.model_dir)
                vector = encode_passage(model, text)
                db.execute("INSERT INTO vectors VALUES (?, ?)", [digest, json.dumps(vector, allow_nan=False)])
                encoded += 1
            else:
                vector = json.loads(row[0])
            out.write(json.dumps(dict(record, embedding=vector), allow_nan=False) + "\n")
            count += 1
    print(json.dumps({"chunks": count, "encoded": encoded, "cache_hits": count-encoded}))


if __name__ == "__main__":
    main()
