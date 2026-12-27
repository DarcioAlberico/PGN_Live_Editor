"""Notação descritiva no conversor de livro (SPEC §3.6).

`P-K4`, `Kt-KB3`, `PxP ch`, `P4R`, `C3AR`, `TD1C`: a notação dos livros anteriores a
1980, que o resto do programa lê há muito (`core/descriptive.py` resolve cada token
pela posição legal) e que o conversor de estrutura jogava inteira dentro de um
comentário — 157 lances em cinco das vinte páginas do corpus.

Nada aqui traduz descritiva para SAN. O conversor **delimita** o token e deixa o
texto como o livro o escreveu; quem o resolve é o mesmo caminho de sempre
(normalizador, tokenizador, resolvedor de candidatos). Por isso o teste que vale é o
do fim: a página convertida, lida pelo pipeline de exportação, dá a mesma partida que
o `.expected.pgn` dela.

Os casos vêm das páginas reais do corpus: Pachman (*Táctica moderna en ajedrez*, es;
*Modern Chess Tactics*, en), Panov (*Ajedrez elemental*, es) e dois recortes de livro
inglês antigo.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
from test_corpus import (
    CorpusEntry,
    build_book_pgn,
    build_games_for_export,
    count_nodes,
    entries,
    read_games,
)

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.paste_cleanup import clean_pdf_text
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline, SegmentAnalysis


def converted(page: str, locale: str = "en") -> str:
    return convert_book_text(page, BookImportOptions(locale=locale)).text


def analyze_converted(entry: CorpusEntry) -> list[SegmentAnalysis]:
    """A página passada pelo conversor **no idioma dela**, e depois pelo caminho do corpus.

    É o que `Ctrl+Shift+L` faz com a página aberta no editor: `BookImportOptions.locale`
    vem da caixa de notação. O `clean_pdf_text` antes é o passo 2 do fluxo do README,
    para a página que o `.json` marca com `cleanup`.
    """
    raw = clean_pdf_text(entry.raw_text).text if entry.cleanup else entry.raw_text
    pipeline = ParsePipeline(ParseConfig.build(locale=entry.locale))
    return pipeline.analyze_all(converted(raw, entry.locale))


class CapitalCaptureTests(unittest.TestCase):
    """`PXP`, `BDXC`, `TXT`: o livro brasileiro compõe a captura com o `X` maiúsculo."""

    def test_the_capture_without_a_square_is_a_move(self):
        page = "1. P4R P4D 2. PXP DXP 3. C3BD D1D"

        self.assertEqual(page, converted(page, "pt"))

    def test_it_is_a_move_with_the_punctuation_of_the_book(self):
        self.assertEqual(
            "{Se} 12. ... BDXC 13. TXT+! PXT {com vantagem.}",
            converted("Se 12. ... BDXC; 13. TXT+!, PXT com vantagem.", "pt"),
        )

    def test_a_word_in_capitals_is_still_prose(self):
        for word in ("TEXTO", "MAXIMA", "BOXE", "ANEXO", "PXPLO"):
            with self.subTest(word):
                self.assertEqual(f"1. P4R {{{word}}} P4D 2. PXP", converted(f"1. P4R {word} P4D 2. PXP", "pt"))

    def test_the_capture_named_in_a_sentence_stays_in_it(self):
        page = "A expressão PXP aparece na frase e fica nela."

        self.assertEqual(f"{{{page}}}", converted(page, "pt"))


class LooseEnPassantTests(unittest.TestCase):
    """`15. PXP e.p. C4B`: o `e.p.` separado do lance não é a frase que o corta do seguinte."""

    def test_the_reply_after_the_mark_is_still_a_move(self):
        for mark in ("e.p.", "ep", "a.p.", "e.p.,"):
            with self.subTest(mark):
                self.assertEqual(
                    f"1. P4R P3TR 2. P5R P4D 3. PXP {{{mark}}} DXP {{E as pretas estão bem.}}",
                    converted(f"1. P4R P3TR 2. P5R P4D 3. PXP {mark} DXP E as pretas estão bem.", "pt"),
                )

    def test_a_word_between_the_moves_is_still_prose(self):
        self.assertIn("{com DXP e as pretas", converted("1. P4R P4D 2. PXP com DXP e as pretas estão bem.", "pt"))


class EnglishDescriptiveTests(unittest.TestCase):
    """`P-K4`, `Kt-KB3`, `PxP`: o livro inglês anterior a 1950, com o número de lance sem ponto."""

    def test_a_descriptive_page_keeps_its_moves(self):
        page = "1 P-K4 P-K4 2 Kt-KB3 Kt-QB3 3 B-B4 Kt-B3 4 Kt-KKt5 P-Q4 5 PxP"

        self.assertEqual(page, converted(page))

    def test_the_check_and_the_en_passant_suffix_stay_with_the_move(self):
        """`ch` e `e.p.` são minúsculos e vêm colados: fora do token, o lance se partia em dois."""
        for page in ("7 Q-B3ch K-K3 8 Kt-B3", "3 PxPe.p. KPxP 4 B-QKt5ch Kt-QB3"):
            with self.subTest(page=page):
                self.assertEqual(page, converted(page))

    def test_a_capture_with_spaces_becomes_one_move(self):
        """`P x P` é como o extrator de PDF entrega `PxP`, e `P` sozinho não é lance nenhum."""
        report = convert_book_text("6 P x P B x P 7 P-Q4", BookImportOptions(locale="en"))

        self.assertEqual("6 PxP BxP 7 P-Q4", report.text)
        self.assertIn("2 captura(s) com espaço", report.notes[0])

    def test_the_move_number_without_a_dot_needs_a_move_after_it(self):
        """`47` de "EXERCICIO 47 - Brancas jogam" não é número de lance; `1` de `1 P-K4` é."""
        self.assertEqual(
            "{EXERCICIO 47 - Brancas jogam e ganham.}", converted("EXERCICIO 47 - Brancas jogam e ganham.")
        )
        self.assertEqual(
            "{London 1783, Bishop's Opening} 1 P-K4 P-K4", converted("London 1783, Bishop's Opening 1 P-K4 P-K4")
        )


class UndottedRuleSixTests(unittest.TestCase):
    """A regra 6 — número repetido é alternativa — numa página escrita toda sem ponto.

    `_first_move_number`, `_last_move_number` e `_line_plies` contavam lance por `\\d+\\.`,
    então numa página que numera `1 P-K4 2 Kt-KB3` nenhum dos três via número nenhum: a
    repetição não era detectada e o parágrafo seguinte continuava a linha como se fosse o
    lance de depois. Nenhuma das vinte páginas do corpus é assim; o lado negativo da regra
    (número solto na prosa) é o que as vinte medem, byte a byte.
    """

    def test_a_repeated_undotted_move_number_opens_a_variation(self):
        """`3 B-QKt5` depois de `3 B-B4` não é o lance 4 — é outro terceiro."""
        page = "1 P-K4 P-K4 2 Kt-KB3 Kt-QB3 3 B-B4 Kt-B3\n3 B-QKt5 P-Q3 4 P-Q4"
        report = convert_book_text(page, BookImportOptions(locale="en"))

        self.assertEqual("1 P-K4 P-K4 2 Kt-KB3 Kt-QB3 3 B-B4 ( 3 B-QKt5 P-Q3 4 P-Q4 ) Kt-B3", report.text)
        self.assertEqual(1, report.stats["regressions"])

    def test_the_variation_comes_right_after_the_move_it_repeats(self):
        """O `(` entra depois do lance 5 das brancas, e os lances de depois dele voltam atrás do `)`.

        É `_split_after_ply` contando meio-lance por meio-lance sem um ponto na página: errado
        por um, a variante sairia dentro do lance anterior ou depois da linha inteira.
        """
        page = "4 Kt-B3 Kt-B3 5 P-Q4 PxP 6 KtxP B-K2\n5 KtxP KtxKt"
        report = convert_book_text(page, BookImportOptions(locale="en"))

        self.assertEqual("4 Kt-B3 Kt-B3 5 P-Q4 ( 5 KtxP KtxKt ) PxP 6 KtxP B-K2", report.text)


class DiagramNumberTests(unittest.TestCase):
    """`diagrama 12 P4R`: o número é do diagrama, não do lance.

    A guarda é a `NOT_A_MOVE_NUMBER_BEFORE` do normalizador, que faz esta leitura
    depois, no editor; o conversor a aplicava ao contrário e calado — o `12` saía
    grudado no lance descritivo, e o diagrama virava o lance 12 da partida. A tabela
    de palavras vem de lá: uma lista só no programa.
    """

    def test_the_number_after_a_diagram_word_is_not_a_move_number(self):
        for page in ("diagrama 12 P4R", "Veja o diagrama 12 P4R e pense.", "página 7 C3AR"):
            with self.subTest(page=page):
                self.assertEqual(f"{{{page}}}", converted(page, "pt"))

    def test_the_move_survives_the_guard_when_the_line_anchors_it(self):
        """A guarda nega o número, não o lance: solto, `P4R` volta a ser o que a vizinhança disser (regra 3)."""
        page = "Veja o diagrama 12 P4R P4AD 2. C3AR"

        self.assertEqual("{Veja o diagrama 12} P4R P4AD 2. C3AR", converted(page, "pt"))

    def test_the_dot_that_ends_a_sentence_does_not_hand_the_word_to_the_next_move(self):
        """`desse final. 2 P-K4` e a pagina do *100 Finais*: o ponto fechou a frase, e o `2` e do lance.

        Sem essa separacao a frase levava o lance inteiro com ela -- a guarda
        negava o numero, o numero negado deixava `P-K4 P-K4` solto, e a linha
        toda saia dentro do comentario.
        """
        page = "Isto decide esse final. 2 P-K4 P-K4"

        report = convert_book_text(page, BookImportOptions(locale="en"))

        self.assertEqual("{Isto decide esse final.} 2 P-K4 P-K4", report.text)

    def test_a_number_after_a_diagram_word_does_not_open_a_variation(self):
        """A regra 6 lê o mesmo número: sem a guarda, `diagrama 2` repetia o lance 2 e abria uma variante.

        Com a regra 3 desligada a prosa não vira comentário, e é o único caminho em que a
        espinha vê a palavra e o número lado a lado.
        """
        page = "1 P-K4 P-K4 2 Kt-KB3 Kt-QB3\ndiagrama 2 P4R"
        report = convert_book_text(page, BookImportOptions(locale="en", prose_to_comments=False))

        self.assertEqual(0, report.stats["regressions"])
        self.assertEqual("1 P-K4 P-K4 2 Kt-KB3 Kt-QB3 diagrama 2 P4R", report.text)


class IberianDescriptiveTests(unittest.TestCase):
    """`P4R`, `C3AR`, `TD1C`: o livro espanhol e o português, com a fileira antes da coluna."""

    def test_a_spanish_page_keeps_its_moves(self):
        page = "1. P4R P4AD 2. C3AR P3R"

        self.assertEqual(page, converted(page, "es"))

    def test_a_portuguese_page_keeps_its_moves(self):
        page = "1. P4R P4R 2. C3BR C3BD 3. B4BD"

        self.assertEqual(page, converted(page, "pt"))

    def test_the_punctuation_between_the_pair_is_not_a_sentence(self):
        """`1. C3C!, DxP; 2. T7AD, TD1C`: a vírgula separa o par, e lida como prosa fazia de cada lance uma citação."""
        self.assertEqual("1. C3C! DxP 2. T7AD TD1C", converted("1. C3C!, DxP; 2. T7AD, TD1C", "es"))

    def test_the_origin_in_parentheses_stays_inside_the_move(self):
        """`C(4D)5C` é um lance só: o `(` dentro dele não abre variante."""
        page = "6. C(4D)5C A5C"

        self.assertEqual(page, converted(page, "es"))

    def test_the_loose_ellipsis_is_a_black_move(self):
        """`2. ..., C3AR` é o lance 2 das pretas, e lido como das brancas a regra 6 aninhava a variante do livro dentro de outra."""
        page = "1. P4R P4AD 2. C3AR P3R\n\n(2. ..., C3AR 3. P5R, C4D)"

        self.assertEqual("1. P4R P4AD 2. C3AR P3R ( 2. ... C3AR 3. P5R C4D )", converted(page, "es"))


class NotDescriptiveTests(unittest.TestCase):
    """A outra metade da regra: o que **não** pode virar lance.

    A tabela da descritiva resolve o token em maiúsculas, e por isso `Dd2` lido como
    `D×D2` passaria por lance português. É a mesma exigência de
    `descriptive._written_like_descriptive` (L-01), e aqui ela está na forma do token:
    minúscula só onde a notação a usa.
    """

    def test_a_word_in_capitals_is_not_a_move(self):
        for page in (
            "THE TWO KNIGHTS DEFENCE 73",
            "PARTIDA N.o 13 Defesa Siciliana V. SMYSLOV - I. RUDAKOVSKY",
            "RESUMO DO CAPITULO",
        ):
            with self.subTest(page=page):
                self.assertEqual(f"{{{page}}}", converted(page, "pt"))

    def test_san_of_another_locale_does_not_become_a_descriptive_move(self):
        """`Dd2` e `Ae2` com a caixa em inglês continuam prosa: meia página salva ao acaso é pior que a nota."""
        report = convert_book_text("1.Dd2 Cf6 2.Ae2", BookImportOptions(locale="en"))

        self.assertEqual("{1.Dd2 Cf6 2.Ae2}", report.text)

    def test_a_label_cited_in_the_prose_keeps_its_parenthesis(self):
        """`C)` no meio da frase não é lance, e o `)` dele continua sendo o parêntese que a regra julga."""
        page = "wins a pawn, as the line in C) above also shows."

        self.assertEqual(f"{{{page}}}", converted(page))


class ConvertedCorpusTests(unittest.TestCase):
    """Todas as vinte páginas do corpus, com o conversor na frente, no idioma de cada uma.

    É a medida que importa: não "o token foi reconhecido", e sim *a partida chegou
    inteira do outro lado*. O runner do corpus (`tests/test_corpus.py`) passa só três
    páginas pelo conversor, as de livro de repertório; aqui passam as vinte, porque a
    conversão é o que o usuário dispara com `Ctrl+Shift+L` em qualquer página.

    Antes da notação descritiva, cinco páginas saíam daqui com zero lances:
    `descritiva_captura_com_xeque_en` (15 → 0), `descritiva_kt_e_xeque_en` (16 → 0),
    `pachman_philidor_1783_en` (94 → 0), `pachman_tactica_diag95_es` (19 → 0) e
    `panov_siciliana_es` (13 → 0).
    """

    def test_every_page_converted_at_its_locale_gives_the_same_game(self):
        for entry in entries():
            with self.subTest(pagina=entry.name):
                analyses = analyze_converted(entry)
                produced = read_games(build_book_pgn(build_games_for_export(analyses))[0])
                expected = read_games(entry.expected_pgn)

                self.assertEqual(len(expected), len(produced), f"{entry.name}: número de partidas")
                for index, (mine, reference) in enumerate(zip(produced, expected, strict=True)):
                    self.assertEqual(
                        [move.uci() for move in reference.mainline_moves()],
                        [move.uci() for move in mine.mainline_moves()],
                        f"{entry.name}, partida {index + 1}: a linha principal mudou",
                    )
                    self.assertEqual(
                        count_nodes(reference),
                        count_nodes(mine),
                        f"{entry.name}, partida {index + 1}: o total de lances com variantes mudou",
                    )

    def test_no_converted_page_leaves_an_unreadable_move(self):
        """A métrica da SPEC §6.3 do outro lado do conversor: alerta visível pode, sumiço não."""
        for entry in entries():
            with self.subTest(pagina=entry.name):
                errors = [
                    issue
                    for analysis in analyze_converted(entry)
                    for issue in analysis.ast.issues
                    if issue.severity == "error"
                ]

                self.assertLessEqual(
                    len(errors),
                    entry.allow_errors,
                    f"{entry.name}: {[(issue.code, issue.raw_text) for issue in errors]}",
                )


if __name__ == "__main__":
    unittest.main()
