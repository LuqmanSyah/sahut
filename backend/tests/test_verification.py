import pytest

from sahut.models import ChatMessage, LlmOutput, RetrievedChunk
from sahut.verification import verify


def output(answer: str, *ids: str) -> LlmOutput:
    return LlmOutput(
        intent="general_question",
        answer_status="answered",
        answer=answer,
        source_ids=list(ids),
    )


@pytest.mark.parametrize(
    ("source", "answer"),
    [
        ("Rp99.000", "99 ribu"),
        ("Rp300.000", "tiga ratus ribu"),
        ("Rp189.000", "seratus delapan puluh sembilan ribu"),
        ("2–4 hari", "dua sampai empat hari"),
        ("99rb", "Rp99.000"),
        ("99.000", "99rb"),
        ("0,3 juta", "Rp300.000"),
        ("7 hari", "tujuh hari"),
        ("10%", "sepuluh persen"),
        ("14.00", "14:00"),
        ("2–4 hari", "2-4 hari"),
        ("2 sampai 4", "2–4"),
        ("25,5 cm", "25,50 cm"),
        ("Rp1.250.000", "1,25 juta"),
        ("combed 24s", "24s"),
        ("Ukuran 1", "satu ukuran"),
        ("25 persen", "dua puluh lima persen"),
        ("Info https://toko.test/a", "Baca https://toko.test/a."),
        ("www.toko.test dan toko.test", "toko.test"),
        ("halo@toko.test", "halo@toko.test"),
    ],
)
def test_supported(chunk: RetrievedChunk, source: str, answer: str) -> None:
    chunk.content = source
    assert verify(output(answer, "S1"), [chunk], "", []) is None


@pytest.mark.parametrize(
    "answer",
    [
        "Rp7",
        "7%",
        "0,3 juta",
        "1000",
        "99 ribu",
        "sepuluh persen",
        "1.000",
        "14.30",
        "24s",
        "delapan hari",
        "15,5 cm",
        "https://palsu.test",
        "www.palsu.test",
        "palsu.test",
        "admin@toko.test",
    ],
)
def test_uncited(chunk: RetrievedChunk, answer: str) -> None:
    other = chunk.model_copy(update={"content": answer})
    assert (
        verify(
            output(answer, "S1"),
            [chunk, other],
            "7% Rp7 1000 99 ribu 10 persen 0,3 juta palsu.test",
            [],
        )
        is not None
    )
    assert verify(output(answer, "S1", "S2"), [chunk, other], "", []) is None


def test_ids_and_customer_history(chunk: RetrievedChunk) -> None:
    for ids in [(), ("S1", "S9"), ("S0",), ("S7",)]:
        assert verify(output("ok", *ids), [chunk] * 7, "", [])
    history = [
        ChatMessage(sender="customer", body="85 cm"),
        ChatMessage(sender="ai", body="60 cm"),
        ChatMessage(sender="admin", body="90 cm"),
    ]
    assert verify(output("85 sampai 88 cm", "S1"), [chunk], "88 cm", history) is None
    for number in ("60", "90"):
        assert verify(output(number, "S1"), [chunk], "", history)


def test_time_is_atomic(chunk: RetrievedChunk) -> None:
    chunk.content = "14.00"
    assert verify(output("14.30", "S1"), [chunk], "", [])
    assert verify(output("0 hari", "S1"), [chunk], "", [])
