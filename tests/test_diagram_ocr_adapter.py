import json
from pathlib import Path

import _isolation  # noqa: F401

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance, ReviewReason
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


def _provenance(fen: str, **fields) -> DiagramProvenance:
    record = {
        "fen": fen,
        "side_source": "legality",
        "side_conflicting": False,
        "castling": "-",
        "castling_source": "none",
        "repaired_squares": [],
        "square_confidence": {},
        "model_sha256": "a" * 64,
        "model_arch": "cnn-32-64-gap",
        "orientation_margin": 0.5,
        "detection_warnings": [],
    }
    return DiagramProvenance.from_record({**record, **fields})


def _recognition(provenance: DiagramProvenance, **fields) -> DiagramRecognition:
    values = {
        "index": 3,
        "provenance": provenance,
        "min_confidence": 0.99,
        "mean_confidence": 0.995,
        "uncertain_squares": (),
        "rotation": 0,
        "orientation_ambiguous": False,
        "is_legal": True,
        "problems": (),
        "bbox_pdf": (10.0, 20.0, 30.0, 40.0),
        "detection_source": "embedded",
        "source_root": "ChessVisionOFF_Puro",
    }
    return DiagramRecognition(**{**values, **fields})


def test_a_reading_below_the_confidence_floor_needs_review():
    """As tags PGN do diagrama saem de `diagram_text.diagram_header_block`, que e quem
    o editor usa; a leitura so decide se ela precisa de olho humano (R-505)."""
    result = _recognition(
        _provenance("8/8/8/8/8/8/4K3/4k3 b - - 0 1"),
        index=1,
        min_confidence=0.72,
        mean_confidence=0.94,
        uncertain_squares=(12,),
        rotation=180,
        is_legal=False,
        problems=("reis adjacentes",),
    )

    assert result.needs_review
    assert result.review_reasons == [ReviewReason.LOW_CONFIDENCE, ReviewReason.IMPOSSIBLE]


def test_a_side_nothing_declared_never_comes_out_accepted():
    """O-02: o caso real do minor_piece_endgames_PART_2, pagina indice 9 -- lido com 0,99 e
    as duas vezes legais, so o lado e chute, e ele ia para o projeto como aceito."""
    result = _recognition(_provenance("8/8/5N2/8/7p/8/8/5K1k w - - 0 1", side_source="default"))

    record = result.to_record(pdf_path="livro.pdf", page=10)

    assert result.review_reasons == [ReviewReason.SIDE_UNKNOWN]
    assert record["review"] == "pending"


def test_recognition_record_contains_source_and_review_state():
    result = _recognition(_provenance("8/8/8/8/8/8/4K3/7k w - - 0 1"))
    record = result.to_record(pdf_path="livro.pdf", page=8)
    assert record["page"] == 8
    assert record["diagram"] == 3
    assert record["bbox_pdf"] == [10.0, 20.0, 30.0, 40.0]
    assert record["review"] == "accepted"


def test_the_project_record_carries_the_whole_provenance():
    """R-504: o `.plez` guarda de onde veio cada parte do FEN, margem com sinal e avisos."""
    provenance = _provenance(
        "r3k2r/8/8/8/8/8/8/R3K2R b - - 0 23",
        side_source="caption-move",
        side_conflicting=True,
        castling="KQkq",
        castling_source="inferred",
        repaired_squares=["e1"],
        square_confidence={"a8": 0.9871, "e1": 0.4123},
        orientation_margin=-0.12,
        detection_warnings=["Imagens embutidas da página ilegíveis (falhou); detecção só por contorno."],
    )

    record = _recognition(provenance).to_record(pdf_path="livro.pdf", page=8)

    # O registro entrou com o roque deduzido fora do FEN, como o O-04 o gravava, e sai com
    # ele dentro: `provenance.record_fen` remonta o campo do proprio registro, que e como o
    # projeto e o `.jsonl` que o dono ja tem ganham o direito sem uma segunda passada de OCR.
    assert (record["fen"], record["side_to_move"], record["placement"]) == (
        "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 23",
        "b",
        "r3k2r/8/8/8/8/8/8/R3K2R",
    )
    assert (record["side_source"], record["side_conflicting"]) == ("caption-move", True)
    assert (record["castling"], record["castling_source"]) == ("KQkq", "inferred")
    assert record["repaired_squares"] == ["e1"]
    assert record["square_confidence"] == {"a8": 0.9871, "e1": 0.4123}
    assert (record["model_sha256"], record["model_arch"]) == ("a" * 64, "cnn-32-64-gap")
    assert record["orientation_margin"] == -0.12
    assert record["detection_warnings"] == ["Imagens embutidas da página ilegíveis (falhou); detecção só por contorno."]


def test_the_record_from_the_ocr_process_rebuilds_the_same_result():
    """O OCR roda noutro processo e volta em JSON: o FEN e a proveniencia nao mudam no caminho."""
    result = _recognition(
        _provenance("4k3/8/8/8/8/8/8/4K2R w - - 0 7", castling="K", castling_source="inferred", orientation_margin=-0.3)
    )

    record = json.loads(json.dumps(result.to_record(pdf_path="livro.pdf", page=2)))

    assert DiagramRecognition.from_record(record) == result


def test_a_record_saved_before_the_provenance_still_loads():
    legacy = {
        "pdf_path": "livro.pdf",
        "page": 4,
        "diagram": 1,
        "fen": "8/8/8/8/8/8/4K3/7k b - - 0 1",
        "placement": "8/8/8/8/8/8/4K3/7k",
        "side_to_move": "b",
        "min_confidence": 0.95,
        "review": "accepted",
    }

    result = DiagramRecognition.from_record(legacy)

    assert (result.fen, result.side_to_move) == ("8/8/8/8/8/8/4K3/7k b - - 0 1", "b")
    assert (result.provenance.side_source, result.provenance.castling_source) == ("", "none")
    assert result.provenance.model_sha256 == ""
    # Sem margem gravada nao ha orientacao a julgar: o registro antigo nao vira pendencia por isso.
    assert result.provenance.orientation_margin is None
    assert result.review_reasons == []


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


def test_a_refused_model_that_cannot_be_read_says_so_instead_of_going_quiet(tmp_path: Path, monkeypatch, caplog):
    """Recusa sem saida: a dica do sha256 era descartada calada quando o arquivo nao abria.

    A recusa diz "este modelo nao esta confirmado" e a dica diz como confirma-lo.
    Sem a dica a pessoa recebe so a recusa, e o arquivo ilegivel -- apagado,
    renomeado, em disco que caiu, sem permissao -- e justamente a causa que ela
    nao tem como adivinhar. Dizer qual arquivo e por que ele nao abriu e a saida.
    """
    import logging

    import pytest

    from pgn_live_editor.services import diagram_ocr

    missing = tmp_path / "modelo_que_nao_existe.pt"
    monkeypatch.setenv(diagram_ocr.MODEL_PATH_ENV, str(missing))
    monkeypatch.delenv(diagram_ocr.MODEL_SHA256_ENV, raising=False)
    monkeypatch.setattr(diagram_ocr, "_load_native_api", lambda: _fake_native_api([]))

    with caplog.at_level(logging.WARNING, logger="pgn_live_editor.services.diagram_ocr"):
        with pytest.raises(diagram_ocr.DiagramOcrUnavailable) as raised:
            diagram_ocr.DiagramOcrAdapter().recognize_pdf_page(tmp_path / "livro.pdf", 0)

    # O "por que" e o do sistema, nao um inventado aqui: locale nenhum muda o teste.
    with pytest.raises(OSError) as refused_read:
        missing.read_bytes()
    message = str(raised.value)
    assert "não pôde ser lido" in message
    assert str(missing) in message
    assert str(refused_read.value) in message
    logged = [entry for entry in caplog.records if entry.levelno >= logging.WARNING]
    assert [entry for entry in logged if str(missing) in entry.getMessage()]
