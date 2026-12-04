"""Gera e confere o `.expected.pgn` de uma página do corpus.

Roda exatamente o caminho de `tests/test_corpus.py` -- `convert_book_text` ou
`clean_pdf_text`, `ParsePipeline`, `build_book_pgn` -- e mostra o que sai. É a
ferramenta que o README desta pasta manda usar, e a mesma que prova que uma
página morde: num checkout anterior à correção, `mordida` sai com código 1.

Rode da raiz do repositório:

    uv run python tests/corpus/pagina.py mostra  tests/corpus/nome.txt
    uv run python tests/corpus/pagina.py grava   tests/corpus/nome.txt
    uv run python tests/corpus/pagina.py mordida tests/corpus/nome.txt

`mostra` imprime o texto preparado, o PGN, a lista de lances, a contagem de nós
e os alertas -- é por aí que se confere **à mão** que o PGN está certo antes de
gravá-lo. `grava` escreve o `.expected.pgn` com o que o programa produz hoje.
`mordida` compara o produzido com o `.expected.pgn` e com as outras promessas do
runner (zero erros, prosa preservada, round-trip), e sai 1 na primeira diferença.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO))

from test_corpus import (  # noqa: E402
    CorpusEntry,
    build_book_pgn,
    build_games_for_export,
    count_nodes,
    read_games,
)


def shape(pgn_text: str) -> list[tuple[list[str], int]]:
    """A forma que o runner compara: lances da principal e total de nós."""
    return [([move.uci() for move in game.mainline_moves()], count_nodes(game)) for game in read_games(pgn_text)]


def mostra(entry: CorpusEntry, pgn: str, issues: list[tuple[str, str, str]], report) -> int:
    print("=== texto preparado ===")
    print(entry.prepared_text())
    print("=== PGN produzido ===")
    print(pgn)
    print("=== forma ===")
    for index, (moves, nodes) in enumerate(shape(pgn), start=1):
        print(f"partida {index}: {len(moves)} lances na principal, {nodes} nós")
        print("  " + " ".join(moves))
    print("=== alertas ===")
    for severity, code, raw in issues:
        print(f"  {severity:7} {code:28} {raw!r}")
    print("=== falhas de round-trip ===", report.failed_games)
    for phrase in entry.prose_must_survive:
        print(f"prosa {phrase!r}: {'OK' if phrase in pgn else 'PERDIDA'}")
    return 0


def mordida(entry: CorpusEntry, pgn: str, issues: list[tuple[str, str, str]], report) -> int:
    verdict = 0
    produced, expected = shape(pgn), shape(entry.expected_pgn)
    if produced != expected:
        print(f"MORDE: forma diferente do esperado\n  esperado: {expected}\n  produzido: {produced}")
        verdict = 1

    errors = [issue for issue in issues if issue[0] == "error"]
    if len(errors) > entry.allow_errors:
        print(f"MORDE: {len(errors)} alerta(s) de erro (tolerado {entry.allow_errors}): {errors}")
        verdict = 1

    lost = [phrase for phrase in entry.prose_must_survive if phrase not in pgn]
    if lost:
        print(f"MORDE: prosa perdida {lost}")
        verdict = 1

    if report.failed_games:
        print(f"MORDE: round-trip falhou {[problem.summary() for _index, problem in report.failed_games]}")
        verdict = 1

    if verdict == 0:
        print("não morde: idêntico ao esperado")
    return verdict


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in {"mostra", "grava", "mordida"}:
        print(__doc__)
        return 2

    mode, source = argv[1], Path(argv[2])
    expected_file = source.with_suffix(".expected.pgn")
    if not expected_file.is_file():
        # Página nova: o gabarito nasce vazio para o `mostra` poder rodar.
        expected_file.write_text("", encoding="utf-8")

    entry = CorpusEntry.load(source)
    analyses = entry.analyze()
    pgn, report = build_book_pgn(build_games_for_export(analyses))
    issues = [(issue.severity, issue.code, issue.raw_text) for analysis in analyses for issue in analysis.ast.issues]

    if mode == "grava":
        expected_file.write_text(pgn, encoding="utf-8")
        print(f"gravado {expected_file}")
        return 0
    return mostra(entry, pgn, issues, report) if mode == "mostra" else mordida(entry, pgn, issues, report)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
