"""A exportacao de livro relata a partida de cabecalho incoerente (R-901).

`validate_pgn_headers` existe desde a Fase 2 e so a exportacao de **uma** partida a
chamava -- e ali ela bloqueia. A exportacao de livro nao a chamava: num projeto real,
532 partidas levavam ao PGN um FEN que o python-chess recusa (vez `em`, pecas `x`,
linhas de 7 colunas), e o `Result` fora do conjunto do padrao passava inteiro em
silencio. Agora o laudo do livro nomeia essas partidas, no mesmo canal onde ja
nomeia "a partida que o python-chess nao rele", e o PGN continua sendo escrito.
"""

from __future__ import annotations

import json

import _isolation  # noqa: F401

from pgn_live_editor.services.export_service import (
    ExportGame,
    build_book_pgn,
    build_pgn,
    build_structural_json,
    export_audit_text,
    validate_pgn_headers,
)
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: Vez escrita `em` em vez de `w`: um dos tres estragos do OCR no projeto real.
TURN_EM = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR em - - 0 1"
#: Fileira com sete colunas.
SEVEN_COLUMNS = "rnbqkbr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w - - 0 1"

CLEAN = "1.e4 e5 2.Nf3 Nc6"


def analyze(text: str):
    analysis = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)[0]
    return analysis.ast, analysis.start_fen


def game(text: str, number: int = 0) -> ExportGame:
    """A partida como a exportacao do livro a recebe: o numero do painel vem com ela."""
    return ExportGame(number, *analyze(text))


def diagram(fen: str, review: str = "1") -> str:
    """O bloco que o OCR de diagramas escreve: uma partida de cabecalho so, sem lances.

    `review` "1" e o diagrama pendente, que leva o FEN lido ao arquivo.
    """
    return (
        '[Event "PDF Diagram OCR"]\n[Site "livro.pdf - página 10"]\n[Result "*"]\n'
        f'[SetUp "1"]\n[FEN "{fen}"]\n[DiagramOCR "0"]\n[DiagramOCRReview "{review}"]\n'
    )


def test_a_clean_book_reports_no_header_problem():
    _pgn, report = build_book_pgn([game(CLEAN), game(CLEAN, 1)])

    assert report.ok, report.summary()
    assert report.header_problems == []
    assert report.doubtful == []


def test_a_move_read_without_certainty_is_named_without_failing_the_book():
    """O livro diz `Bc4`, e a partida leva `Bb5`: o laudo o nomeia, e o arquivo sai igual (Fase 97)."""
    deduced = "1.e4 e5 2.Nf3 Nc6 3.Bc4 a6 4.Bxc6 dxc6"

    pgn_text, report = build_book_pgn([game(CLEAN), game(deduced, 1)])

    assert report.ok, report.summary()
    assert report.doubtful == [(1, ["Bc4 -> Bb5"])]
    assert report.doubtful_moves == 1
    assert "1 lance(s) lido(s) sem certeza em 1 partida(s)" in report.summary()
    assert "- partida 2: Bc4 -> Bb5" in report.summary()
    assert "3. Bb5 a6" in pgn_text


def test_the_move_read_without_certainty_in_a_variation_counts_too():
    """A mesma deducao na partida e numa variante: dois lances, numa partida so."""
    deduced = "1.e4 e5 (1...c5 2.Nf3 Nc6 3.Bc4 a6 4.Bxc6 dxc6) 2.Nf3 Nc6 3.Bc4 a6 4.Bxc6 dxc6"

    _pgn, report = build_book_pgn([game(deduced)])

    assert report.doubtful == [(0, ["Bc4 -> Bb5", "Bc4 -> Bb5"])]
    assert report.doubtful_moves == 2
    assert "2 lance(s) lido(s) sem certeza em 1 partida(s)" in report.summary()


def test_the_structural_json_marks_every_move_read_without_certainty():
    """So o `needs_review` ia marcado; o deduzido pela continuacao saia como lido com certeza (Fase 99)."""
    deduced = "1.e4 e5 (1...c5 2.Nf3 Nc6 3.Bc4 a6 4.Bxc6 dxc6) 2.Nf3 Nc6 3.Bc4 a6 4.Bxc6 dxc6"

    moves = json.loads(build_structural_json([game(deduced)]))["games"][0]["moves"]

    def walk(line):
        for move in line:
            yield move
            for variation in move.get("variations", []):
                yield from walk(variation)

    marked = [(move["raw"], move["san"]) for move in walk(moves) if move.get("uncertain_reading")]
    assert marked == [("Bc4", "Bb5"), ("Bc4", "Bb5")]
    assert "uncertain_reading" not in moves[0]


def test_the_game_whose_fen_python_chess_refuses_is_named():
    # Diagramas **pendentes**: o rejeitado nao chega ao arquivo (quarentena, Fase 27), e o
    # que se afere aqui e o cabecalho relatado numa partida que vai ao arquivo.
    games = [game(CLEAN), game(diagram(TURN_EM), 1), game(diagram(SEVEN_COLUMNS), 2)]

    pgn_text, report = build_book_pgn(games)

    assert [index for index, _problems in report.header_problems] == [1, 2]
    assert "FEN inválida" in report.header_problems[0][1][0]
    summary = report.summary()
    assert "partida 2" in summary
    assert "partida 3" in summary
    # Relatar nao e impedir: as tres partidas continuam no arquivo.
    assert pgn_text.count("[Event ") == 3


def test_a_header_problem_the_reader_never_notices_is_reported():
    """`Result` fora do padrao: o round-trip aprova a partida, o cabecalho nao."""
    ast, start_fen = analyze('[Result "1:0"]\n\n1.e4 e5\n')
    _pgn, roundtrip = build_pgn(ast, start_fen)
    assert roundtrip.ok, roundtrip.summary()

    _book_pgn, report = build_book_pgn([ExportGame(0, ast, start_fen)])

    assert report.failed_games == []
    assert not report.ok
    assert report.header_problems == [(0, ['Result inválido: "1:0"'])]
    assert "cabeçalho" in report.summary()


#: Posicao inicial declarada sem o `[SetUp "1"]` que o padrao PGN pede ao lado dela --
#: o que a pessoa digita a mao, ou o que um PGN de fora traz.
FEN_WITHOUT_SETUP = '[White "A"]\n[Black "B"]\n[FEN "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1"]\n\n1.e6 Kd8\n'


def test_a_start_position_without_setup_is_exported_with_it_and_alerts_no_one():
    """`[FEN]` sem `[SetUp "1"]` nao e problema de cabecalho: o escritor deriva a tag.

    Nao ha, e nao precisa haver, alerta para este caso. A analise parte do `[FEN]`
    (`fen_tools.start_fen_of` nao olha o `SetUp`), o escritor poe `SetUp "1"` ao lado de
    toda `[FEN]` que vai ao arquivo (`move_tree._pgn_headers`), e `validate_pgn_headers`
    aceita o `SetUp` ausente de proposito. Um alerta aqui nao teria o que a pessoa
    consertar. E por isso que o codigo `MISSING_SETUP`, que descrevia este caso, saiu de
    `core/issues.py` sem nunca ter sido emitido nem lido.
    """
    exported = game(FEN_WITHOUT_SETUP)
    headers = dict(exported.ast.headers)
    assert "SetUp" not in headers

    assert validate_pgn_headers(headers, exported.start_fen) == []

    pgn_text, report = build_pgn(exported.ast, exported.start_fen)

    assert report.ok, report.summary()
    assert '[SetUp "1"]' in pgn_text
    assert '[FEN "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1"]' in pgn_text
    # E o laudo do livro tambem nao tem nada a dizer sobre ela.
    _book_pgn, book_report = build_book_pgn([exported])
    assert book_report.ok, book_report.summary()


def test_the_audit_report_counts_each_unapproved_state_apart():
    _pgn, report = build_pgn(*analyze(CLEAN))

    text = export_audit_text(report, pending_diagrams=2, rejected_diagrams=1, ignored_diagrams=3, policy="confirmado")

    assert "Pendências de diagramas: 2" in text
    assert "Diagramas rejeitados: 1" in text
    assert "Diagramas ignorados: 3" in text
