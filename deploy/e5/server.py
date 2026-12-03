"""Private CPU endpoint for the Hub's pinned multilingual E5 ONNX model.

Mount model.onnx and tokenizer.json under /model. Install onnxruntime==1.23.2,
tokenizers==0.22.2 and numpy==2.2.6 in the image. Run a single Uvicorn worker
on the private Docker network with no published port.
"""

import os
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from tokenizers import Tokenizer
from typing_extensions import Annotated

MODEL = "intfloat/multilingual-e5-small"
FIELDS = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
Text = Annotated[str, StringConstraints(min_length=1, max_length=16_384)]
capacity = Lock()


class Request(BaseModel):
    model: Literal["intfloat/multilingual-e5-small"]
    encoding_format: Literal["float"] = "float"
    input: Text | Annotated[list[Text], Field(min_length=1, max_length=32)]


@lru_cache(maxsize=1)
def load():
    folder = Path(os.environ.get("E5_MODEL_DIR", "/model"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    model = ort.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    return model, tokenizer


def embed(text: str) -> list[float]:
    model, tokenizer = load()
    tokens = tokenizer.encode(text)
    inputs = {
        key.name: np.array([getattr(tokens, FIELDS[key.name])], dtype=np.int64)
        for key in model.get_inputs()
    }
    hidden = model.run(["last_hidden_state"], inputs)[0][0]
    vector = np.average(hidden, axis=0, weights=tokens.attention_mask)
    norm = float(np.linalg.norm(vector))
    if vector.shape != (384,) or not np.isfinite(vector).all() or not np.isfinite(norm) or norm == 0:
        raise RuntimeError("Invalid E5 embedding")
    return (vector / norm).tolist()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    embed("query: readiness")
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL, "dimensions": 384}


@app.post("/v1/embeddings")
def embeddings(request: Request):
    texts = [request.input] if isinstance(request.input, str) else request.input
    if not capacity.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Embedding worker busy")
    try:
        data = [
            {"object": "embedding", "index": index, "embedding": embed(text)}
            for index, text in enumerate(texts)
        ]
        return {"object": "list", "model": MODEL, "data": data}
    finally:
        capacity.release()
