from pathlib import Path

import numpy as np
from huggingface_hub import hf_hub_download
from huggingface_hub.errors import LocalEntryNotFoundError
from numpy.typing import NDArray
from tokenizers import Padding, Tokenizer, Truncation

from .config import Settings

type Vectors = NDArray[np.float32]


def _file(settings: Settings, filename: str) -> Path:
    def fetch(local: bool) -> Path:
        return Path(
            hf_hub_download(
                settings.embedding_model,
                "onnx/" + filename,
                revision=settings.embedding_revision,
                local_files_only=local,
            )
        )

    try:
        return fetch(True)
    except LocalEntryNotFoundError:
        return fetch(False)


def pool(hidden: Vectors, mask: NDArray[np.int64]) -> Vectors:
    weights = mask[:, :, None].astype(np.float32)
    mean = (hidden * weights).sum(axis=1) / weights.sum(axis=1).clip(min=1)
    return np.asarray(
        mean / np.linalg.norm(mean, axis=1, keepdims=True).clip(min=1e-12),
        dtype=np.float32,
    )


class Embedder:
    def __init__(self, settings: Settings) -> None:
        import onnxruntime as ort

        ort.disable_telemetry_events()
        self.tokenizer = Tokenizer.from_file(
            _file(settings, "tokenizer.json")
        ).compile()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        # Arena menahan memori puncak setelah dokumen besar selesai diproses.
        options.enable_cpu_mem_arena = False
        self.session = ort.InferenceSession(
            str(_file(settings, "model.onnx")),
            options,
            providers=["CPUExecutionProvider"],
        )
        self.inputs = {node.name: node.type for node in self.session.get_inputs()}
        if not {"input_ids", "attention_mask"} <= self.inputs.keys() <= {
            "input_ids",
            "attention_mask",
            "token_type_ids",
        } or set(self.inputs.values()) != {"tensor(int64)"}:
            raise ValueError("Nama atau tipe input model embedding tidak sesuai.")

    def count(self, text: str) -> int:
        return len(self.tokenizer.encode(text, truncation=None, padding=None).ids)

    def encode(self, texts: list[str], *, query: bool) -> Vectors:
        prefix = "query: " if query else "passage: "
        batches: list[Vectors] = []
        for start in range(0, len(texts), 16):
            encodings = self.tokenizer.encode_batch(
                [prefix + t for t in texts[start : start + 16]],
                padding=Padding(pad_id=1, pad_token="<pad>"),
                truncation=Truncation(max_length=512),
            )
            mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
            inputs = {
                "input_ids": np.array([e.ids for e in encodings], dtype=np.int64),
                "attention_mask": mask,
            }
            if "token_type_ids" in self.inputs:
                inputs["token_type_ids"] = np.array(
                    [e.type_ids for e in encodings], dtype=np.int64
                )
            hidden = self.session.run(None, inputs)[0]
            batches.append(pool(hidden, mask))
        return np.vstack(batches)
