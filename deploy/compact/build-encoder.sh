#!/bin/sh
set -eu
model_dir=$1
tag=$2
base=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp "$model_dir/tokenizer.json" "$model_dir/model_quantized.onnx" "$tmp/"
cp "$base/../../tools/retrieval/bge.py" "$base/../../tools/retrieval/requirements.txt" "$base/query_server.py" "$tmp/"
docker build -t "$tag" -f "$base/Dockerfile.encoder" "$tmp"
