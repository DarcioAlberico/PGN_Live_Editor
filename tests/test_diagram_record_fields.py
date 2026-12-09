"""Como cada leitor abre o registro de diagrama que volta do OCR (R-903).

O registro e um dicionario plano que viaja em JSON: do subprocesso do OCR para o
editor, e do editor para o `.plez` e de volta. Ninguem garante o tipo de um campo
no caminho -- processo de outra versao, arquivo editado a mao, linha cortada no
JSONL. Cinco lugares abriam esse registro, cada um com uma resposta propria para
o mesmo campo fora de forma:

- `DiagramProvenance.from_record` (de onde veio cada parte do FEN);
- `DiagramRecognition.from_record` (o resultado inteiro, vindo do subprocesso);
- `full_pdf_document` (o envelope de pagina do reconhecimento integral);
- `diagram_review.record_key` / `record_review_reasons` (o registro do projeto);
- `diagram_text` (o texto que o editor escreve para o diagrama, e a ancora dele).

Este arquivo fixa a regra, que agora e uma so: **um campo que nao da para
converter vale o mesmo que um campo ausente** -- o padrao daquele campo, e nunca
uma excecao. E a mesma promessa que `services/schemas.py` faz para o resto do
`.plez`, aqui para um dicionario plano em vez de um dataclass.

O que continua levantando esta junto, marcado, para nao ser confundido com
tolerancia esquecida.
"""

from __future__ import annotations

import json

import _isolation  # noqa: F401 -- isola o ambiente antes de importar o programa
import pytest

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance, ReviewReason
from pgn_live_editor.core.diagram_review import record_key, record_review_reasons
from pgn_live_editor.core.diagram_text import diagram_block, place_in_text, sync_reviewed_blocks
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.ui.controllers.full_pdf import full_pdf_document

FEN = "8/8/8/8/8/8/4K3/7k w - - 0 1"

# O que pode chegar no lugar de um campo numerico. Nenhum destes e um numero
# utilizavel, e nenhum deles pode derrubar uma leitura. `nan` e `inf` entram na
# lista de proposito: um JSON padrao nem os representa, e passar um deles adiante
# cala as comparacoes que decidem a revisao (todo `<` com `nan` e falso).
NOT_A_NUMBER = [None, "abc", "", "3,5", [], [1], {"a": 1}, float("nan"), float("inf")]


def record(**fields: object) -> dict[str, object]:
    """Um registro bom, com os campos pedidos trocados."""
    base: dict[str, object] = {
        "source_id": "abc123",
        "pdf_path": "livro.pdf",
        "page": 8,
        "diagram": 3,
        "fen": FEN,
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
        "placement": FEN.split()[0],
        "side_to_move": "w",
        "min_confidence": 0.99,
        "mean_confidence": 0.995,
        "uncertain_squares": [],
        "rotation": 0,
        "orientation_ambiguous": False,
        "is_legal": True,
        "problems": [],
        "bbox_pdf": [10.0, 20.0, 30.0, 40.0],
        "detection_source": "embedded",
        "source_root": "raiz",
        "review": "accepted",
    }
    return base | fields


def page(**fields: object) -> dict[str, object]:
    """Uma pagina do reconhecimento integral, com os campos pedidos trocados."""
    base: dict[str, object] = {"page": 1, "text": "texto", "text_method": "layer", "diagrams": [record()]}
    return base | fields


# ----------------------------------------------------------------------
# A regra: campo fora de forma vale o mesmo que campo ausente
# ----------------------------------------------------------------------


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_confidence_out_of_shape_reads_as_an_absent_one(value: object):
    """`min_confidence` imprestavel vale 0, que e o que um registro sem o campo vale.

    Nao e detalhe: a confianca decide se o diagrama vai para a fila (R-505). Zero
    manda para a revisao, que e o lado seguro de um campo que ninguem entendeu.
    """
    absent = record()
    del absent["min_confidence"]

    assert DiagramRecognition.from_record(record(min_confidence=value)).min_confidence == 0.0
    assert DiagramRecognition.from_record(absent).min_confidence == 0.0
    assert record_review_reasons(record(min_confidence=value, review="pending")) == [ReviewReason.LOW_CONFIDENCE]


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_page_or_diagram_out_of_shape_reads_as_an_absent_one(value: object):
    """A identidade de uma leitura (documento, pagina, diagrama) nunca levanta.

    `record_key` roda em todo registro do projeto: na fila, ao gravar e ao casar a
    leitura nova com a guardada. Um campo estragado num registro tirava a fila do
    ar inteira, nao so aquele diagrama.
    """
    assert record_key(record(page=value)) == ("livro.pdf", 0, 3)
    assert record_key(record(diagram=value)) == ("livro.pdf", 8, 0)
    assert record_key(record(pdf_path=value)) == (str(value), 8, 3)


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_page_number_out_of_shape_does_not_lose_the_whole_recognition(value: object):
    """O envelope de pagina do PDF inteiro sai do subprocesso sem tipo garantido.

    `collect_pages` entrega o que o processo chegou a gravar, e so confere que cada
    linha e um dicionario -- o proprio codigo dela diz que "o numero de pagina so
    conta quando e um inteiro". Aqui esse numero chegava a `int()` cru: uma pagina
    torta derrubava a entrega de **todas** as outras, depois de ate uma hora de OCR.
    """
    text, records, summary = full_pdf_document([page(page=value)])

    assert "{ PDF página 0 }" in text
    assert len(records) == 1
    assert summary.startswith("PDF inteiro carregado: 1 página(s), 1 diagrama(s)")


@pytest.mark.parametrize("value", [None, 5, "abc", True, {"a": 1}])
def test_a_diagram_list_out_of_shape_reads_as_no_diagram(value: object):
    """Sem lista de diagramas a pagina continua entrando, com o texto dela."""
    text, records, summary = full_pdf_document([page(diagrams=value)])

    assert text == "{ PDF página 1 }\ntexto"
    assert records == []
    assert "0 diagrama(s)" in summary


def test_an_item_that_is_not_a_record_is_skipped_not_fatal():
    text, records, _summary = full_pdf_document([page(diagrams=[None, 7, "x", record()])])

    assert len(records) == 1
    assert '[FEN "' + FEN + '"]' in text


# ----------------------------------------------------------------------
# O texto escrito para o diagrama, e a ancora dele
# ----------------------------------------------------------------------


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_page_or_confidence_out_of_shape_still_writes_the_diagram_block(value: object):
    """O bloco escrito era o ultimo leitor cru do registro.

    `page` e `min_confidence` chegavam a `int()` e `float()` crus dentro do
    `diagram_text`. O `full_pdf_document` ja nao levantava, e o caminho do PDF
    inteiro passava a levantar uma linha depois, ao escrever o bloco do diagrama:
    de novo a entrega de todas as paginas perdida por causa de um registro.
    """
    torn = record(page=value, min_confidence=value)

    block = diagram_block(torn)

    assert "{ Diagrama OCR 3: confiança 0.0%" in block
    assert "origem: página 0 }" in block
    assert '[Site "livro.pdf - página 0"]' in block
    assert '[DiagramOCRConfidence "0.0000"]' in block


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_the_anchor_of_a_torn_record_still_finds_its_own_block(value: object):
    """A ancora (`Site`, `DiagramOCR`) liga a revisao ao bloco que o registro gerou.

    Sem ela o duplo clique gravaria o FEN na partida sob o cursor, e nenhuma
    revisao depois chegaria naquele diagrama. Um numero de pagina torto nao pode
    cortar a ligacao nem levantar no meio do clique.
    """
    torn = record(page=value, min_confidence=value, review="pending")
    block = diagram_block(torn)

    assert place_in_text(block, torn) is not None
    assert place_in_text("", torn) is None
    # O caminho inteiro: o comentario, o `FEN` e a marca do bloco seguem a revisao.
    assert sync_reviewed_blocks(block, [(torn, {**torn, "review": "accepted"})]).updated == 1


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_torn_diagram_does_not_lose_the_whole_recognition(value: object):
    """O PDF inteiro escreve o bloco de cada diagrama; um torto entra com os padroes dele."""
    text, records, summary = full_pdf_document([page(diagrams=[record(page=value, min_confidence=value), record()])])

    assert len(records) == 2
    assert '[Site "livro.pdf - página 0"]' in text
    assert '[Site "livro.pdf - página 8"]' in text
    assert summary.startswith("PDF inteiro carregado: 1 página(s), 2 diagrama(s)")


# ----------------------------------------------------------------------
# Proveniencia: os campos da R-504
# ----------------------------------------------------------------------


def test_a_record_without_the_provenance_fields_loads_with_their_defaults():
    """Registro gravado antes da R-504: o que falta cala, e nada levanta."""
    provenance = DiagramProvenance.from_record({"fen": FEN})

    assert provenance.side_source == ""
    assert provenance.side_conflicting is False
    assert (provenance.castling, provenance.castling_source) == ("-", "none")
    assert provenance.repaired_squares == ()
    assert provenance.square_confidence == {}
    assert (provenance.model_sha256, provenance.model_arch) == ("", "")
    assert provenance.orientation_margin is None
    assert provenance.detection_warnings == ()


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_margin_out_of_shape_is_no_margin_at_all(value: object):
    """`None` quer dizer "nao houve escolha a medir"; um campo imprestavel diz o mesmo.

    Zero seria pior do que nada: a politica da R-505 compara a margem com
    `ORIENTATION_MIN_MARGIN`, e um zero inventado marcaria orientacao duvidosa num
    diagrama sobre o qual nao se mediu nada.
    """
    assert DiagramProvenance.from_record(record(orientation_margin=value)).orientation_margin is None


@pytest.mark.parametrize(("value", "expected"), [(0.5, 0.5), (-0.12, -0.12), (3, 3.0), ("0.5", 0.5), ("-2", -2.0)])
def test_a_margin_written_as_text_is_still_a_margin(value: object, expected: float):
    """O numero em texto e o mesmo numero, como em todo outro campo numerico do registro.

    Era a divergencia entre os dois leitores: `min_confidence` aceitava `"0.95"` e a
    margem recusava, e recusar apagava a margem -- o diagrama saia aceito sem a
    regra de orientacao ter sido aplicada nele.
    """
    assert DiagramProvenance.from_record(record(orientation_margin=value)).orientation_margin == expected


@pytest.mark.parametrize("value", [None, "e1", 5, {"e1": 1}, ()])
def test_a_square_list_out_of_shape_reads_as_an_empty_one(value: object):
    provenance = DiagramProvenance.from_record(record(repaired_squares=value, detection_warnings=value))

    assert provenance.repaired_squares == ()
    assert provenance.detection_warnings == ()


def test_the_square_list_keeps_what_is_in_it_as_text():
    provenance = DiagramProvenance.from_record(record(repaired_squares=["e1", 7, None]))

    assert provenance.repaired_squares == ("e1", "7", "None")


@pytest.mark.parametrize("value", [None, "x", 5, [("e1", 0.5)]])
def test_a_confidence_map_out_of_shape_reads_as_an_empty_one(value: object):
    assert DiagramProvenance.from_record(record(square_confidence=value)).square_confidence == {}


def test_a_confidence_map_with_junk_inside_keeps_the_squares_and_zeroes_the_junk():
    """A casa continua listada: ela foi lida, e a confianca que nao se entendeu vale 0."""
    confidences = {"a8": 0.9871, "e1": "0.41", "h1": "abc", "d4": None, 1: 2}

    provenance = DiagramProvenance.from_record(record(square_confidence=confidences))

    assert provenance.square_confidence == {"a8": 0.9871, "e1": 0.41, "h1": 0.0, "d4": 0.0, "1": 2.0}


# ----------------------------------------------------------------------
# O resultado inteiro, vindo do subprocesso
# ----------------------------------------------------------------------


@pytest.mark.parametrize("value", NOT_A_NUMBER)
def test_a_rotation_out_of_shape_is_no_rotation_at_all(value: object):
    """Como a margem: zero e uma rotacao de verdade, e um campo imprestavel nao e nenhuma."""
    assert DiagramRecognition.from_record(record(rotation=value)).rotation is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ([10.0, 20.0, 30.0, 40.0], (10.0, 20.0, 30.0, 40.0)),
        ((1, 2, 3, 4), (1.0, 2.0, 3.0, 4.0)),
        ([1, 2, 3], None),
        ([1, 2, 3, 4, 5], None),
        ("abcd", None),
        ({"a": 1}, None),
        (["a", "b", "c", "d"], None),
        ([1, 2, 3, None], None),
        (5, None),
    ],
)
def test_a_rectangle_exists_only_with_four_sides_that_are_numbers(value: object, expected: object):
    """O duplo clique no PDF procura o diagrama sob o ponto por este retangulo.

    Quatro lados que nao sao numeros nao sao um retangulo: nao ha onde clicar, e a
    pagina abre sem o diagrama em vez de levantar no meio do clique.
    """
    assert DiagramRecognition.from_record(record(bbox_pdf=value)).bbox_pdf == expected


def test_an_uncertain_square_list_keeps_its_length():
    """Indice de casa e posicional: a lista vale pelo que diz, e o que nao se leu vale 0."""
    result = DiagramRecognition.from_record(record(uncertain_squares=[12, "13", 14.9, None, "x"]))

    assert result.uncertain_squares == (12, 13, 14, 0, 0)


def test_the_record_from_the_ocr_process_rebuilds_the_same_result():
    """A ida e volta pelo JSON nao muda nada: e por onde o subprocesso entrega."""
    original = DiagramRecognition.from_record(record())

    assert DiagramRecognition.from_record(json.loads(json.dumps(original.to_record(pdf_path="livro.pdf", page=8))))


@pytest.mark.parametrize("value", [None, "", "x", 0, 1, [1]])
def test_an_unknown_review_state_counts_as_pending(value: object):
    """O resumo conta o que o texto ao lado dele pede.

    Eram duas respostas para o mesmo registro: a tabela de estados do
    `diagram_text` manda um estado desconhecido (projeto de outra versao) voltar a
    pedir revisao, e o contador do resumo tinha a sua propria regra,
    `review == "pending"`. O resumo dizia "0 pendente(s)" e o texto escrito ao lado
    pedia revisao. Agora a pergunta e uma, `diagram_text.needs_review`.
    """
    text, records, summary = full_pdf_document([page(diagrams=[record(review=value)])])

    assert len(records) == 1
    assert '[DiagramOCRReview "1"]' in text
    assert "revisão necessária" in text
    assert "1 pendente(s) de revisão" in summary


@pytest.mark.parametrize(
    ("state", "pendentes"),
    [("pending", 1), ("accepted", 0), ("commented", 0), ("rejected", 0), ("ignored", 0)],
)
def test_a_decided_state_does_not_go_back_to_the_pending_count(state: str, pendentes: int):
    """Rejeitar e ignorar sao decisoes tomadas: nenhuma das duas pede olho humano de novo."""
    _text, _records, summary = full_pdf_document([page(diagrams=[record(review=state)])])

    assert (f"{pendentes} pendente(s) de revisão" in summary) if pendentes else ("pendente(s)" not in summary)


# ----------------------------------------------------------------------
# O que continua levantando, de proposito
# ----------------------------------------------------------------------


@pytest.mark.parametrize("value", ["xx", None, 7, ""])
def test_an_unknown_castling_source_is_refused(value: object):
    """Nao ha padrao seguro: tratar origem desconhecida como `none` diria que o roque do FEN
    foi lido do livro, e com isso a deducao que `castling_deduced` manda conferir sairia calada
    -- tanto da fila ("roque inferido") quanto do aviso da partida."""
    with pytest.raises(ValueError, match="Origem de roque desconhecida"):
        DiagramProvenance.from_record(record(castling_source=value))


def test_a_record_with_no_fen_still_refuses_to_load():
    """Sem FEN nao ha diagrama: `placement` e `side_to_move` saem dele, e um branco so
    adiaria a falha. Hoje sai um `KeyError` cru, e quem chama nao trata nenhum dos dois.

    Fica como esta de proposito: descartar o registro e politica de carga, e o lugar
    dela e o `.plez` (como `records_from_json` faz com os registros de reconhecimento),
    nao o leitor de campo. Ver o relatorio da R-903.
    """
    with pytest.raises(KeyError):
        DiagramProvenance.from_record({"side_source": "text"})
