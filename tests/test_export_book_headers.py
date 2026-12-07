"""A exportacao de livro relata a partida de cabecalho incoerente (R-901).

`validate_pgn_headers` existe desde a Fase 2 e so a exportacao de **uma** partida a
chamava -- e ali ela bloqueia. A exportacao de livro nao a chamava: num projeto real,
532 partidas levavam ao PGN um FEN que o python-chess recusa (vez `em`, pecas `x`,
linhas de 7 colunas), e o `Result` fora do conjunto do padrao passava inteiro em
silencio. Agora o laudo do livro nomeia essas partidas, no mesmo canal onde ja
nomeia "a partida que o python-chess nao rele", e o PGN continua sendo escrito.
"""

from __future__ import annotations

import _isolation  # noqa: F401

from pgn_live_editor.services.export_service import ExportGame, build_book_pgn, build_pgn, export_audit_text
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


def test_the_audit_report_counts_each_unapproved_state_apart():
    _pgn, report = build_pgn(*analyze(CLEAN))

    text = export_audit_text(report, pending_diagrams=2, rejected_diagrams=1, ignored_diagrams=3, policy="confirmado")

    assert "Pendências de diagramas: 2" in text
    assert "Diagramas rejeitados: 1" in text
    assert "Diagramas ignorados: 3" in text
