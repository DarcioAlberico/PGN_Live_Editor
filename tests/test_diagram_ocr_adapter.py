from pathlib import Path

import _isolation  # noqa: F401

from pgn_live_editor.services.diagram_ocr import (
    NATIVE_SOURCE_ROOT,
    DiagramOcrAdapter,
    DiagramRecognition,
    configured_source_root,
)


def test_default_source_root_is_inside_this_project():
    assert configured_source_root() == NATIVE_SOURCE_ROOT


def test_source_root_can_be_explicitly_overridden(tmp_path: Path):
    assert configured_source_root(tmp_path) == tmp_path


def test_recognition_creates_pgn_headers_and_flags_review():
    result = DiagramRecognition(
        index=1,
        placement="8/8/8/8/8/8/4K3/4k3",
        side_to_move="b",
        fen="8/8/8/8/8/8/4K3/4k3 b - - 0 1",
        min_confidence=0.72,
        mean_confidence=0.94,
        uncertain_squares=(12,),
        rotation=180,
        orientation_ambiguous=False,
        is_legal=False,
        problems=("reis adjacentes",),
        bbox_pdf=(1.0, 2.0, 3.0, 4.0),
        detection_source="embedded-image",
        source_root="ChessVisionOFF_Puro",
    )
    assert result.needs_review
    assert result.pgn_headers() == {
        "SetUp": "1",
        "FEN": result.fen,
        "DiagramOCR": "1",
        "DiagramOCRConfidence": "0.7200",
        "DiagramOCRReview": "1",
    }


def test_recognition_record_contains_source_and_review_state():
    result = DiagramRecognition(
        index=3,
        placement="8/8/8/8/8/8/4K3/7k",
        side_to_move="w",
        fen="8/8/8/8/8/8/4K3/7k w - - 0 1",
        min_confidence=0.99,
        mean_confidence=0.995,
        uncertain_squares=(),
        rotation=0,
        orientation_ambiguous=False,
        is_legal=True,
        problems=(),
        bbox_pdf=(10.0, 20.0, 30.0, 40.0),
        detection_source="embedded-image",
        source_root="ChessVisionOFF_Puro",
    )
    record = result.to_record(pdf_path="livro.pdf", page=8)
    assert record["page"] == 8
    assert record["diagram"] == 3
    assert record["bbox_pdf"] == [10.0, 20.0, 30.0, 40.0]
    assert record["review"] == "accepted"


def test_adapter_uses_native_package_without_external_root():
    available, message = DiagramOcrAdapter().available()
    assert isinstance(available, bool)
    if not available:
        assert "OCR nativo" in message


class _CheckpointRefused(ValueError):
    """Mesmo nome da excecao de `chess_diagram_ocr.checkpoint`, sem o torch."""


_CheckpointRefused.__name__ = "CheckpointRefused"


def _fake_native_api(created: list[dict]):
    class Service:
        def __init__(self, **kwargs):
            created.append(kwargs)

        def recognize_page(self, *_args, **_kwargs):
            raise _CheckpointRefused("modelo nao confirmado")

    class Options:
        def __init__(self, **_kwargs):
            pass

    return Service, Options


def test_an_external_model_carries_the_sha256_the_user_confirmed(tmp_path: Path, monkeypatch):
    from pgn_live_editor.services import diagram_ocr

    model = tmp_path / "meu_modelo.pt"
    model.write_bytes(b"pesos")
    created: list[dict] = []
    monkeypatch.setenv(diagram_ocr.MODEL_PATH_ENV, str(model))
    monkeypatch.setenv(diagram_ocr.MODEL_SHA256_ENV, "abc123")
    monkeypatch.setattr(diagram_ocr, "_load_native_api", lambda: _fake_native_api(created))

    diagram_ocr.DiagramOcrAdapter()._api()

    assert created == [{"model_path": model, "confirmed_sha256": "abc123"}]


def test_a_refused_model_says_how_to_confirm_it(tmp_path: Path, monkeypatch):
    import hashlib

    import pytest

    from pgn_live_editor.services import diagram_ocr

    model = tmp_path / "meu_modelo.pt"
    model.write_bytes(b"pesos")
    monkeypatch.setenv(diagram_ocr.MODEL_PATH_ENV, str(model))
    monkeypatch.delenv(diagram_ocr.MODEL_SHA256_ENV, raising=False)
    monkeypatch.setattr(diagram_ocr, "_load_native_api", lambda: _fake_native_api([]))

    with pytest.raises(diagram_ocr.DiagramOcrUnavailable) as raised:
        diagram_ocr.DiagramOcrAdapter().recognize_pdf_page(tmp_path / "livro.pdf", 0)

    digest = hashlib.sha256(b"pesos").hexdigest()
    assert f"{diagram_ocr.MODEL_SHA256_ENV}={digest}" in str(raised.value)
