import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest
from huggingface_hub.errors import LocalEntryNotFoundError

from sahut.config import Settings
from sahut.embedding import Embedder, _file, pool
from sahut.models import ChatMessage, RetrievedChunk
from sahut.retrieval import Index, build_index


def test_mask_and_norm() -> None:
    hidden = np.array([[[3, 0], [0, 4], [100, 200]]], dtype=np.float32)
    result = pool(hidden, np.array([[1, 1, 0]], dtype=np.int64))
    np.testing.assert_allclose(result, [[0.6, 0.8]])


@pytest.mark.parametrize("query", [False, True])
def test_encoder_inputs(query: bool) -> None:
    encoder = object.__new__(Embedder)
    tokenizer = Mock()
    tokenizer.encode_batch.return_value = [
        SimpleNamespace(ids=[1, 2], attention_mask=[1, 0], type_ids=[0, 0])
    ]
    tokenizer.encode.return_value.ids = [1, 2, 3]
    encoder.tokenizer = tokenizer
    session = Mock()
    session.run.return_value = [np.array([[[1, 0], [1, 1]]], dtype=np.float32)]
    encoder.session = session
    encoder.inputs = dict.fromkeys(
        ["input_ids", "attention_mask", "token_type_ids"], "tensor(int64)"
    )
    assert encoder.count("teks") == 3
    vectors = encoder.encode(["teks"], query=query)
    assert tokenizer.encode_batch.call_args.args[0] == [
        ("query: " if query else "passage: ") + "teks"
    ]
    assert tokenizer.encode_batch.call_args.kwargs["truncation"].max_length == 512
    inputs = session.run.call_args.args[1]
    assert inputs.keys() == encoder.inputs.keys() and all(
        a.dtype == np.int64 for a in inputs.values()
    )
    np.testing.assert_array_equal(vectors, [[1, 0]])


@pytest.mark.usefixtures("inline_workers")
def test_max_score_and_history(chunk: RetrievedChunk) -> None:
    encoder = Mock()
    encoder.encode.side_effect = [
        np.eye(3),
        np.array([[0.4, 0.9, 0.2], [1.0, 0.4, 0.3]]),
        np.array([[0.4, 0.9, 0.2]]),
    ]
    index = Index(
        [chunk.model_copy(update={"heading": str(i)}) for i in range(3)], encoder
    )
    history = [
        ChatMessage(sender="customer", body="lama"),
        ChatMessage(sender="customer", body="rok"),
        ChatMessage(sender="ai", body="harga"),
        ChatMessage(sender="admin", body="admin"),
    ]
    hits = asyncio.run(index.search("warna", history, 2))
    assert [(c.heading, c.score) for c in hits] == [("0", 1.0), ("1", 0.9)]
    encoder.encode.assert_called_with(["warna", "rok warna"], query=True)
    assert index.search_sync("warna", history[-2:], 1)[0].heading == "1"
    encoder.encode.assert_called_with(["warna"], query=True)


def test_failed_document_no_partial_index(settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "faq.md").write_text("# FAQ\n## Tanya\nJawab")
    (tmp_path / "katalog.csv").write_text("salah")
    with patch("sahut.retrieval.Embedder") as fake:
        fake.return_value.count.side_effect = len
        with pytest.raises(ValueError, match="Baris 1"):
            build_index(settings, tmp_path)
        fake.return_value.encode.assert_not_called()


def test_local_cache_first(settings: Settings) -> None:
    with patch(
        "sahut.embedding.hf_hub_download",
        side_effect=["cached", LocalEntryNotFoundError("tidak ada"), "downloaded"],
    ) as fetch:
        assert _file(settings, "tokenizer.json") == Path("cached")
        assert _file(settings, "model.onnx") == Path("downloaded")
        assert [call.kwargs["local_files_only"] for call in fetch.call_args_list] == [
            True,
            True,
            False,
        ]
        assert all(
            call.kwargs["revision"] == settings.embedding_revision
            for call in fetch.call_args_list
        )
