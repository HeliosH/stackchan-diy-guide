#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
name=sherpa-onnx-paraformer-zh-small-2024-03-09
mkdir -p models .cache
check_model() {
    echo "3ef6c19369b912f7caf3cef8e545c5ccd1a33d9d7ec792a46668dc41c4b229ec  models/model.int8.onnx
4b2d964e18b9cf139b473003b6698fb2ed9a2a5ec55b93daa677b28f578897aa  models/tokens.txt" | shasum -a 256 -c -
}
if ! check_model >/dev/null 2>&1; then
    url="https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2"
    curl -fL --retry 3 -C - -o .cache/asr.tar.bz2 "$url"
    echo "da92b3db5218c5be53aad53e57d1b6e63e7fc98a0e054fbdd6dbe18e9c6b1450  .cache/asr.tar.bz2" | shasum -a 256 -c -
    tar -xjf .cache/asr.tar.bz2 -C models --strip-components=1 "$name/model.int8.onnx" "$name/tokens.txt"
    check_model
fi
if [[ ${1:-} == --wake ]]; then
    name=sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01
    check_wake() {
        echo "b2f7c89690dc8ce4c6ed6afeab7cd800c36ad1421fb6b6302b4a4b194cf7f35f  .cache/wake.tar.bz2" | shasum -a 256 -c -
    }
    if ! check_wake >/dev/null 2>&1; then
        curl -fL --retry 3 -o .cache/wake.tar.bz2 "https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/$name.tar.bz2"
        check_wake
    fi
    mkdir -p models/kws
    LC_ALL=C tar -xjf .cache/wake.tar.bz2 -C models/kws --strip-components=1 \
        "$name/tokens.txt" "$name/"{encoder,decoder,joiner}-epoch-12-avg-2-chunk-16-left-64.onnx
    .venv/bin/python bridge.py --wake --self-test
else
    .venv/bin/python bridge.py --self-test
fi
