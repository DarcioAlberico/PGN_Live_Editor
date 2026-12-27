"""Conversao de texto de livro impresso, tabela de NAG e arvore de variantes.

Os casos vem quase todos de uma pagina real -- *The Najdorf Bg5 Revisited*,
Lukasz Jarmula, Thinkers Publishing 2021 -- e o gabarito de estrutura e o
PGN que o proprio livro distribui. Nao e teste sintetico: cada regra aqui
existe porque uma pagina de verdade a exigiu.
"""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path

import _isolation  # noqa: F401
import chess.pgn

from pgn_live_editor.core.book_import import (
    BookImportOptions,
    convert_book_text,
    join_wrapped_lines,
    label_lineage,
)
from pgn_live_editor.core.diagram_text import diagram_block
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.header_patterns import page_mark
from pgn_live_editor.core.issues import CITATION_COLLECTED
from pgn_live_editor.core.move_tree import render_game_movetext
from pgn_live_editor.core.nag_table import (
    NAG_BY_CODE,
    NAG_BY_GLYPH,
    NAG_TABLE,
    map_book_symbols,
)
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.outline import build_outline, flatten_outline, render_outline_text
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.core.tree_walk import Line


def parse(text: str, locale: str = "en"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


def movetext(text: str, locale: str = "en") -> str:
    return render_game_movetext(parse(text, locale), canonical_nags=True)


class NagTableTests(unittest.TestCase):
    def test_the_table_has_no_duplicate_codes_or_glyphs(self):
        codes = [nag.code for nag in NAG_TABLE]
        glyphs = [nag.glyph for nag in NAG_TABLE]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(glyphs), len(set(glyphs)))

    def test_every_code_resolves_back_to_its_entry(self):
        for nag in NAG_TABLE:
            self.assertIs(nag, NAG_BY_CODE[nag.code])
            self.assertIs(nag, NAG_BY_GLYPH[nag.glyph])
            if nag.black_code:
                self.assertIs(nag, NAG_BY_CODE[nag.black_code])

    def test_the_symbol_font_of_the_book_maps_to_canonical_glyphs(self):
        text, count = map_book_symbols("1.e4² c5³ 2.Nf3µ d6± 3.d4+– cxd4–+ 4.Nxd4© Nf6‚ 5.Nc3ƒ a6„ 6.Bg5™")
        self.assertEqual("1.e4⩲ c5⩱ 2.Nf3∓ d6± 3.d4+- cxd4-+ 4.Nxd4© Nf6→ 5.Nc3↑ a6⇆ 6.Bg5□", text)
        # `±` e `©` ja sao os glifos canonicos: passam intactos e nao contam.
        self.assertEqual(9, count)

    def test_the_prefix_only_symbol_leaves_footnote_marks_alone(self):
        """`¹` antes do lance e "melhor e"; depois do lance e nota de rodape."""
        self.assertEqual(("⌓18.Rd1", 1), map_book_symbols("¹18.Rd1"))
        self.assertEqual(("Nf3¹", 0), map_book_symbols("Nf3¹"))

    def test_plus_minus_is_decisive_and_plus_slash_minus_is_not(self):
        """`±` e "claramente melhor"; `+-` e "ganha". Sao NAG diferentes."""
        self.assertEqual("1. e4 $18 e5 $19 2. Nf3 $16 Nc6 $17 *", movetext("1.e4+- e5-+ 2.Nf3± Nc6∓ *"))

    def test_side_dependent_symbols_pick_the_number_of_the_right_player(self):
        # Compensacao e de quem jogou; zugzwang e de quem esta na vez.
        self.assertIn("2. Nf3 $44 d6 $45", movetext("1.e4 c5 2.Nf3© d6© *"))
        self.assertIn("1. e4 $23 e5 $22", movetext("1.e4⨀ e5⨀ *"))


class DoubleBangPageTests(unittest.TestCase):
    """`!!` e um simbolo so (`$3`), nao dois `!` (`$1 $1`).

    O glifo de dois caracteres e o caso que obriga a alternancia de NAG do
    conversor a ir do mais longo ao mais curto -- com `!` na frente, `!!` casa
    duas vezes. Este teste **nao** segura essa ordem, e nenhum teste pode:
    `patterns.alternation` ordena sozinha, entao o conversor nao tem como
    receber a ordem errada. Quem quisesse prova-la teria de trocar a propria
    `alternation`, que e implementacao e nao comportamento.

    O que o teste segura e o resultado, que e o que o usuario ve: `!!` chega ao
    PGN como um `$3`. Tirar `!!` da tabela de NAG faz a pagina sair `$1 $1` -- o
    desfecho de que a ordem protege -- e tirar os glifos do padrao do conversor
    faz o `!!` cair dentro do comentario de prosa. Nenhuma pagina do corpus traz
    `!!`, e por isso este caminho nao tinha cobertura nenhuma.
    """

    #: Fegatello (Brancas sacrificam o cavalo em f7). `!!` colado no lance e
    #: `!!` solto depois dele: as duas formas que o livro imprime.
    PAGE = "\n".join(
        [
            "1.e4 e5 2.Nf3 Nc6 3.Bc4 Nf6 4.Ng5 d5 5.exd5 Nxd5",
            "6.Nxf7!! The Fegatello Attack: White gives the knight for the king.",
            "6...Kxf7 7.Qf3+ Ke6 8.Nc3 !! the old masters awarded to this quiet move.",
            "8...Ncb4 9.Qe4",
        ]
    )

    def test_the_page_is_read_whole_and_both_double_bangs_become_one_nag(self):
        rendered = movetext(convert_book_text(self.PAGE).text)

        self.assertEqual(
            "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 "
            "6. Nxf7 $3 {The Fegatello Attack: White gives the knight for the king.} "
            "6... Kxf7 7. Qf3+ Ke6 8. Nc3 $3 {the old masters awarded to this quiet move.} "
            "8... Ncb4 9. Qe4 *",
            rendered,
        )
        self.assertNotIn("$1 $1", rendered)

    def test_no_move_of_the_page_is_lost(self):
        ast = parse(convert_book_text(self.PAGE).text)

        self.assertEqual([], [issue for issue in ast.issues if issue.severity == "error"])
        self.assertEqual(
            "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7 Kxf7 Qf3+ Ke6 Nc3 Ncb4 Qe4".split(),
            [move.display_san for move in ast.moves],
        )


class NoveltySuffixTests(unittest.TestCase):
    """SPEC 2.2: sufixo de livro colado no lance, sem quebrar o lance."""

    def test_the_novelty_mark_becomes_a_nag(self):
        self.assertIn("2. Nf3 $146 d6", movetext("1.e4 c5 2.Nf3N d6 *"))

    def test_it_survives_a_capture_a_check_and_a_castle(self):
        for line, expected in (
            ("1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4N Nf6 *", "4. Nxd4 $146"),
            ("1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Bb5+N Nc6 *", "4. Bb5+ $146"),
            ("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-ON Be7 *", "5. O-O $146"),
        ):
            with self.subTest(esperado=expected):
                self.assertIn(expected, movetext(line))

    def test_a_knight_is_still_a_knight(self):
        """A espiada-atras e a regra inteira: sem ela, todo `Nc6` viraria
        novidade e a partida perderia um lance a cada dois."""
        rendered = movetext("1.e4 e5 2.Nf3 Nc6 3.Bb5 Nf6 4.O-O Nxe4 *")
        self.assertNotIn("$146", rendered)
        self.assertIn("4. O-O Nxe4", rendered)

    def test_a_standalone_n_is_not_a_novelty(self):
        """`N` solto pode ser qualquer coisa -- inclusive prosa. Sem lance
        colado nele, o programa não adivinha."""
        self.assertNotIn("$146", movetext("1.e4 c5 2.Nf3 N d6 *"))

    def test_it_combines_with_the_ordinary_annotations(self):
        self.assertIn("3. Bb5 $146 $1", movetext("1.e4 e5 2.Nf3 Nc6 3.Bb5N! a6 *"))

    def test_the_palette_offers_it_in_the_numeric_form(self):
        """Um `N` inserido solto no meio da notacao seria lido como cavalo."""
        novelty = NAG_BY_CODE["$146"]
        self.assertFalse(novelty.safe_glyph)
        self.assertEqual("$146", novelty.insert_text)

    def test_the_book_converter_keeps_the_glued_mark_in_the_notation(self):
        """Era o defeito: so o editor conhecia o sufixo, e o conversor mandava a linha para a prosa.

        O `N` sobrava depois do lance, o atomo nao fechava e o trecho inteiro
        caia no grupo da palavra -- `13.Nxd7N Nxd7` saia num comentario so,
        levando consigo o lance seguinte, que nao tem marca nenhuma.
        """
        converted = convert_book_text(
            "1.d4 d5 2.c4 e6 3.Nc3 c6 4.e3 Nf6 5.Nf3 Bd6 6.Bd3 O-O 7.O-O Ne4 8.Qc2 Nd7 9.Rd1N c5",
            BookImportOptions(locale="en"),
        ).text

        self.assertNotIn("{", converted)
        self.assertIn("9. Rd1 $146 c5", movetext(converted))

    def test_a_standalone_n_is_prose_for_the_converter_too(self):
        """A espiada-atras do sufixo e a mesma do editor: depois de espaco, `N` nao e NAG.

        Solto entre dois lances, ele vai para a prosa e os lances ficam: se o
        sufixo valesse sem a espiada-atras, o `N` grudaria no `c5` anterior e a
        pagina ganharia uma novidade que o livro nao escreveu.
        """
        converted = convert_book_text("1.e4 c5 N 2.Nf3 d6", BookImportOptions(locale="en")).text

        self.assertEqual("1.e4 c5 {N} 2.Nf3 d6", converted)
        self.assertNotIn("$146", movetext(converted))


class PromotionWithoutTheEqualSignTests(unittest.TestCase):
    """`74.Kf3 e1N⩲` -- o *100 Finais* promove sem o `=` que o PGN exige.

    A casa de chegada e a regra inteira: peao nenhum alcanca a primeira ou a
    oitava fila sem promover, entao ali um `N` colado e a peca promovida. Com
    letra de peca na frente (`Re8N`) ou em qualquer outra fila (`e4N`) ele
    continua sendo a marca de novidade de `NoveltySuffixTests`.
    """

    def test_the_page_of_the_book_keeps_the_promotion_in_the_notation(self):
        """Era o defeito: `e1N⩲` virava comentario, faltava o lance das pretas,
        a vez ficava trocada e os 57 lances seguintes chegavam ilegais."""
        converted = convert_book_text("74.Kf3 e1N⩲ 75.Kf2 Nd3+ 76.Kf3 Nc5", BookImportOptions(locale="en")).text

        self.assertEqual("74.Kf3 e1N⩲ 75.Kf2 Nd3+ 76.Kf3 Nc5", converted)

    def test_the_capture_and_the_suffixes_come_with_it(self):
        for line in ("8.e8Q", "8.exd8N", "8.e1Q+", "8...e1N#", "8.e1N⩲"):
            with self.subTest(line=line):
                self.assertEqual(line, convert_book_text(line, BookImportOptions(locale="en")).text)

    def test_the_novelty_mark_does_not_come_along(self):
        """Nenhuma destas tres e promocao: num caso a fila esta errada, nos outros ha peca na frente.

        As tres sao notacao (marca de novidade, `NoveltySuffixTests`), e o que
        se fixa aqui e que a regra da promocao nao as reivindica -- e a ordem
        das alternativas de `san_alt` que o garante.
        """
        for line in ("2.Nf3N", "3.e4N", "25.Re8N"):
            with self.subTest(line=line):
                self.assertEqual(line, convert_book_text(line, BookImportOptions(locale="en")).text)

    def test_the_promotion_wins_over_the_novelty_mark_in_the_last_rank(self):
        """A mesma letra colada, duas leituras: em `e8N` ela e a peca, em `Re8N` e a marca.

        O `nags` do atomo aceita o `N` desde que esta fase o ensinou ao
        conversor, e com isso a forma geral passaria a casar `e8` e a deixar o
        `N` virar `$146`. A promocao vem antes dela justamente por isto.
        """
        self.assertIn("5. bxa8=N", movetext("1.e4 d5 2.exd5 c6 3.dxc6 Nf6 4.cxb7 Nbd7 5.bxa8N Qc7 *"))
        self.assertIn("5. Re1 $146", movetext("1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.O-O Nf6 5.Re1N d6 *"))

    def test_the_editor_promotes_to_the_piece_the_page_named(self):
        """O tabuleiro do painel sai de `parent_board`: e nele que se ve que
        `e8N` promoveu a cavalo, e nao a dama por descuido."""
        ast = parse("1.e4 e5 2.d4 exd4 3.e5 d5 4.e6 Nf6 5.e7 Kd7 6.e8N Nxe8 *")
        board = ast.moves[-1].parent_board()

        self.assertEqual([], [issue for issue in ast.issues if issue.code == "UNRECOGNIZED_MOVE"])
        self.assertEqual(chess.Piece(chess.KNIGHT, chess.WHITE), board.piece_at(chess.E8))

    def test_both_colours_promote_with_a_capture(self):
        ast = parse("1.h4 a5 2.h5 a4 3.h6 a3 4.hxg7 axb2 5.gxh8Q bxa1Q *")

        self.assertEqual(
            ["h4", "a5", "h5", "a4", "h6", "a3", "hxg7", "axb2", "gxh8=Q", "bxa1=Q"],
            [move.display_san for move in ast.moves],
        )
        self.assertEqual([], [issue for issue in ast.issues if issue.code == "UNRECOGNIZED_MOVE"])

    def test_the_movetext_promotes_with_the_equal_sign_of_the_standard(self):
        """A pagina escreve `f8Q` e o PGN exportado tem de dizer `f8=Q`.

        O python-chess le as duas formas, mas so a do `=` e a do padrao, e
        quem abrir o arquivo noutro programa nao tem de adivinhar. O texto do
        livro continua intacto: e `raw_text` quem o guarda.
        """
        ast = parse("1.h4 a5 2.h5 a4 3.h6 a3 4.hxg7 axb2 5.gxh8Q *")

        self.assertIn("5. gxh8=Q", render_game_movetext(ast, canonical_nags=True))
        self.assertEqual("gxh8Q", ast.moves[-1].raw_text)

    def test_the_promoted_piece_comes_in_the_language_of_the_page_without_the_equal_sign(self):
        """`bxa8C` -- promocao espanhola sem o `=`, a forma que ficou sem leitura na Fase 50.

        Com o `=` ela ja se resolvia (`bxa8=C` -> `bxa8=N`); sem ele, o token
        inteiro era um lance nao reconhecido.
        """
        ast = parse("1.e4 d5 2.exd5 c6 3.dxc6 Nf6 4.cxb7 Nbd7 5.bxa8C *", locale="es")

        self.assertEqual([], [issue for issue in ast.issues if issue.code == "UNRECOGNIZED_MOVE"])
        self.assertEqual("bxa8=N", ast.moves[-1].display_san)


class BookSymbolsSurviveNormalizationTests(unittest.TestCase):
    def test_the_evaluation_glyphs_are_not_eaten_by_nfkc(self):
        """O NFKC transforma `²` em `2`. Se a conversao viesse depois dele,
        `Rad8³` chegaria ao tabuleiro como `Rad83` -- lance nenhum."""
        ast = parse("1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6³ *")
        self.assertEqual([], [issue for issue in ast.issues if issue.severity == "error"])
        self.assertEqual(["⩱"], ast.moves[-1].nags)

    def test_the_symbols_do_not_break_the_move_before_them(self):
        for glyph in ("²", "³", "µ", "±", "+–", "–+", "©", "‚", "ƒ", "„"):
            with self.subTest(glifo=glyph):
                ast = parse(f"1.e4 c5 2.Nf3{glyph} *")
                self.assertEqual([], [issue for issue in ast.issues if issue.severity == "error"])
                self.assertEqual(3, len(ast.moves))


class WrappedLineTests(unittest.TestCase):
    def test_a_short_line_ends_the_paragraph_and_a_full_one_does_not(self):
        wide = "x" * 96
        lines = [f"{wide} continua", "aqui termina.", "7...Be7", "7...h6"]
        self.assertEqual(
            [f"{wide} continua aqui termina.", "7...Be7", "7...h6"],
            join_wrapped_lines(lines),
        )

    def test_joining_does_not_snowball(self):
        """Duas linhas cheias juntas dao o dobro da largura; sem cuidado, a
        partir dai tudo "bate na margem" e o documento vira um paragrafo so.

        As tres primeiras sao um paragrafo (as duas cheias continuam, a curta
        fecha); `8.0-0-0` fica de fora, que e o ponto."""
        wide = "y" * 96
        joined = join_wrapped_lines([wide, wide, "fim curto.", "8.0-0-0"])
        self.assertEqual(2, len(joined))
        self.assertEqual("8.0-0-0", joined[-1])
        self.assertTrue(joined[0].endswith("fim curto."))

    def test_a_label_always_opens_a_paragraph(self):
        wide = "z" * 96
        self.assertEqual([wide, "B) 9.Be2!"], join_wrapped_lines([wide, "B) 9.Be2!"]))

    def test_an_open_bracket_holds_the_paragraph_together(self):
        """A linha cabe na margem e acaba em `=`: os dois sinais de fim de
        paragrafo. Mas o `]` esta na linha de baixo, e isso manda mais."""
        lines = ["15.Bxf6 [15.Bb7 Rb8=".ljust(70), "repeats the position.] 15...Rxc6".ljust(70)]
        joined = join_wrapped_lines(lines)
        self.assertEqual(1, len(joined))
        self.assertIn("repeats the position.] 15...Rxc6", joined[0])

    def test_an_open_parenthesis_holds_the_paragraph_together(self):
        """Mesma razao do colchete, para a pagina que **escreve** parenteses.

        A linha nao bate na margem e acaba em `=`: os dois sinais de fim de
        paragrafo. Mas o `)` esta na linha de baixo, e partir a variante em dois
        paragrafos deixa as duas metades sem fechamento -- e ai nenhuma delas e
        variante, e os lances dela caem calados na linha principal.
        """
        lines = ["w" * 96, "", "15.Bxf6 (15.Bb7 Rb8=", "repeats the position.) 15...Rxc6"]
        joined = join_wrapped_lines(lines)
        self.assertEqual(2, len(joined))
        self.assertEqual("15.Bxf6 (15.Bb7 Rb8= repeats the position.) 15...Rxc6", joined[-1])

    def test_hand_typed_text_is_never_joined(self):
        """Sem coluna impressa não há margem a consultar: adivinhar seria pior."""
        self.assertEqual(["1.e4 c5", "2.Nf3 d6"], join_wrapped_lines(["1.e4 c5", "2.Nf3 d6"]))

    def test_a_line_that_goes_back_to_an_earlier_move_opens_a_paragraph(self):
        """A margem nao sabe que a linha de baixo **recomeca** a analise.

        O livro imprime o lance da partida em linha propria, e a linha de cima
        bate na margem: colados, a ancora cai no fim de um paragrafo que ja
        correu ate o lance 21, e o analisador nao pode joga-la ali.
        """
        full = "18.Bxd8 cxd4 19.Bg5 Bc5 20.Qe2 f6 21.Bf4 Nf7 with chances to both sides.".ljust(78)
        joined = join_wrapped_lines([full, "15.Rad1! Black resigned because he will lose a piece."])
        self.assertEqual(2, len(joined))
        self.assertEqual("15.Rad1! Black resigned because he will lose a piece.", joined[-1])

    def test_an_open_sentence_above_outranks_the_move_number(self):
        """ "We will explore the" seguido de `1.d4 e6 2.Nf3 f5 move order` e uma frase so.

        A coluna a partiu em duas, e o lance dentro dela esta citado, nao jogado:
        o numero que volta atras nao manda nada aqui.
        """
        full = "After 12.Rd1 Qe7 13.e4 White was better. We will explore the".ljust(78)
        joined = join_wrapped_lines([full, "1.d4 e6 2.Nf3 f5 move order in the next chapter."])
        self.assertEqual(1, len(joined))

    def test_a_line_that_repeats_the_last_move_still_continues_the_paragraph(self):
        """Repetir nao e recomecar: e a enumeracao de prosa que cita o proprio lance.

        "...the main line, and B) 8.Bf4, the last of which is the most popular"
        quebra na coluna com o `8.Bf4` na cabeca da linha de baixo, no mesmo
        meio-lance em que o paragrafo acabou. Medido: das 20 juncoes assim nos
        quatro livros, nenhuma e recomeco.
        """
        full = "The options are A) 8.Qc2, which is the main line, and B)".ljust(78)
        joined = join_wrapped_lines([full, "8.Bf4, the last of which is the most popular by a wide margin."])
        self.assertEqual(1, len(joined))


class LabelTests(unittest.TestCase):
    def test_the_lineage_of_a_label(self):
        self.assertEqual(["A"], label_lineage("A"))
        self.assertEqual(["C", "C2"], label_lineage("C2"))
        self.assertEqual(["B", "B1", "B1.2"], label_lineage("B1.2"))

    def test_the_first_sibling_continues_and_the_others_become_variations(self):
        """A regra central: em PGN a variante e alternativa ao lance anterior,
        entao as irmas entram depois do **primeiro lance** de `A)`, nao no fim."""
        page = "\n".join(
            [
                "7...h6",
                "A) 8.Be3 Ng4 9.0-0-0",
                "B) 8.Bh4 Nxe4",
                "C) 8.Bxf6 Qxf6",
            ]
        )
        converted = convert_book_text(page).text
        self.assertEqual("7...h6 {A)} 8.Be3 ( {B)} 8.Bh4 Nxe4 ) ( {C)} 8.Bxf6 Qxf6 ) Ng4 9.0-0-0", converted)

    def test_a_sub_label_nests_inside_its_parent(self):
        page = "\n".join(
            [
                "9...Nc6",
                "C) 8.Bxf6 Qxf6",
                "C1) 10.Nb3 b5",
                "C2) 10.Nxc6 bxc6",
            ]
        )
        converted = convert_book_text(page).text
        self.assertEqual("9...Nc6 {C)} 8.Bxf6 Qxf6 {C1)} 10.Nb3 ( {C2)} 10.Nxc6 bxc6 ) b5", converted)

    def test_the_label_survives_as_a_comment_when_it_does_not_become_a_variation(self):
        """Desligar a regra 1 deixa os paragrafos como o livro os escreveu -- com rotulo.

        O rotulo e a unica coisa com que o leitor acha na arvore a linha que
        acabou de ler na pagina. Com a opcao desligada ele sumia: a regra 1
        decide se o paragrafo vira variante, nao se o livro o rotulou.
        """
        page = "\n".join(
            [
                "7...h6",
                "A) 8.Be3 Ng4 9.0-0-0",
                "B) 8.Bh4 Nxe4",
                "C) 8.Bxf6 Qxf6",
            ]
        )
        report = convert_book_text(page, BookImportOptions(labels_to_variations=False))

        self.assertEqual(
            "7...h6\n\n{A)} 8.Be3 Ng4 9.0-0-0\n\n{B)} 8.Bh4 Nxe4\n\n{C)} 8.Bxf6 Qxf6",
            report.text,
        )
        self.assertEqual(3, report.stats["labels"])

    def test_the_label_of_the_line_that_continues_reaches_the_pgn(self):
        """O grupo de **um no** so tambem leva o rotulo que o livro lhe deu.

        O livro de abertura imprime `F1)` numa pagina e `F2)` tres paginas
        depois, e o bloco de diagrama entre as duas abre trecho novo: cada
        titulo chega aqui como um grupo de um no, sem irma nenhuma. So a irma
        levava rotulo, e por isso 132 dos 133 grupos do *Playing the Stonewall
        Dutch* chegavam ao texto convertido sem rotulo -- quem lia `F2)` na
        pagina nao achava `F2` em lugar nenhum.
        """
        page = "\n".join(["1.d4 e6 2.c4 f5", "F2) 3.Nc3 Nf6"])
        converted = convert_book_text(page).text
        self.assertEqual("1.d4 e6 2.c4 f5 {F2)} 3.Nc3 Nf6", converted)

    def test_the_label_of_the_line_that_continues_is_not_read_as_a_tree_label(self):
        """O rotulo da linha que continua e texto no PGN, e nao rotulo de linha nenhuma.

        `tree_walk.book_label` le o comentario da cabeca de uma **variante**, e a
        linha que continua nunca e uma: em PGN ela **e** a linha-mae, e o rotulo
        cai no meio dela. A arvore nao tem objeto para "a linha-mae a partir do
        lance 9", que e o que o livro rotulou, e por isso a contagem por nivel
        segue dando `B` a primeira variante daqui.

        Este teste fixa o limite do que o rotulo na linha que continua entrega:
        o leitor o acha no texto do PGN, e nao na arvore que ele navega.
        """
        page = "\n".join(["1.d4 e6 2.c4", "2...f5 3.g3", "A1) 2...Nf6 3.Nf3"])
        converted = convert_book_text(page).text
        self.assertEqual("1.d4 e6 2.c4 {A1)} 2...Nf6 ( 2...f5 3.g3 ) 3.Nf3", converted)

        analysis = TolerantParser().parse(PGNTokenizer().tokenize(converted))
        branches = Line(moves=list(analysis.moves)).branches()

        self.assertEqual(["B"], [branch.label for branch in branches])


class BookIndexTests(unittest.TestCase):
    """A entrada do indice do livro nao e movetext (decisao do dono, 2026-12-09).

    O livro de abertura abre cada capitulo pelo sumario das variantes dele e
    repete o sumario no fim do volume. Cada entrada e um rotulo, os lances que
    levam aquela secao e o **numero da pagina** onde ela esta: `B) 3.Nf3 Game 1
    24`. Lidas como lances a jogar, as 260 entradas do *Playing the Stonewall
    Dutch* levavam 450 lances e 192 numeros de pagina para dentro das linhas, e
    empurravam a linha do proprio capitulo para dentro de uma variante.

    O numero de pagina no fim e o que separa a entrada do titulo de uma secao, e
    separa sem sobreposicao: as 260 linhas com rotulo dos quatro livros que
    acabam em numero solto estao todas nas vinte paginas de indice; as outras 151
    do *Stonewall*, e todas as dos outros tres livros, acabam em lance.
    """

    def test_the_index_entry_becomes_a_comment_and_the_chapter_line_stays_the_line(self):
        page = "\n".join(
            [
                "A) 5.Bf4!? Game 7 58",
                "B) 5.Nf3 c6 6.0-0 Bd6 60",
                "1.d4 e6 2.c4 f5 3.g3",
                "3...Nf6 4.Bg2 d5",
            ]
        )

        report = convert_book_text(page)

        self.assertEqual(
            "{A) 5.Bf4!? Game 7 58} {B) 5.Nf3 c6 6.0-0 Bd6 60} 1.d4 e6 2.c4 f5 3.g3 3...Nf6 4.Bg2 d5",
            report.text,
        )
        self.assertEqual(2, report.stats["index_entries"])
        # Entrada de indice nao e no da arvore: ela nao conta como rotulo, e
        # nenhuma variante nasce dela.
        self.assertEqual(0, report.stats["labels"])

    def test_the_external_reader_plays_the_chapter_line_and_not_the_index(self):
        """A conta que importa esta no leitor: a linha e a do capitulo, do primeiro lance ao ultimo."""
        page = "A) 5.Bf4!? Game 7 58\n1.d4 e6 2.c4 f5 3.g3\n3...Nf6 4.Bg2 d5"

        report = convert_book_text(page)

        game = chess.pgn.read_game(io.StringIO(f"{report.text} *"))
        self.assertEqual([], game.errors)
        self.assertEqual(
            ["d4", "e6", "c4", "f5", "g3", "Nf6", "Bg2", "d5"],
            [node.san() for node in game.mainline()],
        )

    def test_the_section_heading_is_still_a_label(self):
        """O contraexemplo do livro: o titulo da secao acaba em **lance**, nao em numero de pagina.

        `A) 7.c5 Be7 8.b4` e o titulo que o *Stonewall* imprime no corpo do
        capitulo, e o `4` do fim esta grudado no lance. Sao 151 linhas assim no
        livro, e todas continuam rotulo da arvore.
        """
        page = "7...Qe7\nA) 7.c5 Be7 8.b4\nB) 8.Bb2 0-0"

        report = convert_book_text(page)

        self.assertEqual("7...Qe7 {A)} 7.c5 ( {B)} 8.Bb2 0-0 ) Be7 8.b4", report.text)
        self.assertEqual(0, report.stats["index_entries"])
        self.assertEqual(2, report.stats["labels"])


class BookLabelReachesTheSummaryTests(unittest.TestCase):
    """O rotulo impresso tem de chegar ao sumario, da pagina crua (L-09, R-803).

    O contado por nivel do sumario nao o reproduz: ele conta as variantes do
    PGN, e o livro conta as alternativas que **ele** rotulou. Quem le `C2)` na
    pagina tem de achar `C2)` na arvore, que e a unica coisa para que o rotulo
    serve -- e a pagina do capitulo 1 e justo onde isso falhava, com `C2)`
    saindo como `C3.2)` porque a linha-mae era uma variante.

    A pagina e a do corpus, crua, e nao uma montada aqui: a contagem por nivel
    casa por acaso com a do livro quando o grupo de rotulos sai da linha
    principal, e so a pagina de verdade tem o grupo dentro de uma variante.
    """

    def labeled_lines(self, name: str) -> list[tuple[str, str]]:
        """`(rotulo, previa)` de cada linha rotulada da pagina crua do corpus."""
        import test_corpus

        page = next(entry for entry in test_corpus.entries() if entry.name == name)
        return [
            (line.label, line.preview)
            for analysis in page.analyze()
            for line in flatten_outline(build_outline(analysis.ast))
            if line.label
        ]

    def test_the_summary_calls_each_line_what_the_printed_page_calls_it(self):
        lines = self.labeled_lines("najdorf_bg5_7qd2")

        def label_of(first_move: str) -> str:
            return next(label for label, preview in lines if preview.startswith(first_move))

        self.assertEqual("B", label_of("8. Bh4"))
        self.assertEqual("C", label_of("8. Bxf6"))
        self.assertEqual("C2", label_of("10. Nxc6"))

    def test_a_label_in_the_middle_of_the_prose_is_not_a_label(self):
        """`C)` numa frase e assunto, nao cabeca de linha: so o `B)` do livro rotula."""
        page = "\n".join(
            [
                "7...h6",
                "A) 8.Be3 Ng4 9.0-0-0",
                "B) 8.Bh4 Nxe4 wins a pawn, as the line in C) above also shows.",
            ]
        )
        ast = parse(convert_book_text(page).text)

        self.assertEqual(["B"], [line.label for line in flatten_outline(build_outline(ast)) if line.label])


class NotationLocaleTests(unittest.TestCase):
    """`Cf6` só é lance onde `C` é letra de peça.

    A classe de letras do conversor era `[KQRBN]` escrita à mão, e nada no
    programa dizia isso ao usuário: a página em português saía inteira dentro de
    um comentário e o relatório dizia "Nenhuma decisão duvidosa.". O resto do
    programa (normalizador, resolvedor de candidatos, descritiva) já lia pt, es,
    de e fr; só o conversor não.
    """

    def test_a_portuguese_page_keeps_its_moves(self):
        """`C` cavalo, `B` bispo, `D` dama -- o bispo português é `B`, não o `A` de alfil."""
        page = "1.e4 c5 2.Cf3 d6 3.d4 cxd4 4.Cxd4 Cf6 5.Cc3 a6 6.Bg5 e6 7.Dd2"

        self.assertEqual(page, convert_book_text(page, BookImportOptions(locale="pt")).text)

    def test_the_portuguese_rook_and_king_keep_their_moves(self):
        """`T` torre e `R` rei: `R` também é a torre inglesa, e o conflito é do resolvedor, não daqui.

        Aqui só se pergunta se a letra existe. Sem `T` no conjunto, a página de
        final de torre (`tests/corpus/final_de_torre.txt`) perdia dez lances.
        """
        page = "1.Tc4 1. ...Ta1 2.Rc7 Tc1 3.Rb6 Tb1+ 4.Rc6 Tc1"

        self.assertEqual(page, convert_book_text(page, BookImportOptions(locale="pt")).text)

    def test_a_spanish_page_keeps_its_moves(self):
        page = "1.e4 c5 2.Cf3 d6 3.d4 cxd4 4.Cxd4 Cf6 5.Cc3 a6 6.Ag5 e6 7.Dd2"

        self.assertEqual(page, convert_book_text(page, BookImportOptions(locale="es")).text)

    def test_a_german_page_keeps_its_moves(self):
        page = "1.e4 c5 2.Sf3 d6 3.d4 cxd4 4.Sxd4 Sf6 5.Sc3 a6 6.Lg5 e6 7.Dd2"

        self.assertEqual(page, convert_book_text(page, BookImportOptions(locale="de")).text)

    def test_the_english_letters_are_read_in_every_locale(self):
        """Livro em português com notação inglesa é comum, e o SAN inglês é o que o PGN exporta."""
        page = "1.d4 Nf6 2.c4 e6 3.Nf3 d5"

        for locale in ("en", "pt", "es", "de", "fr"):
            with self.subTest(locale=locale):
                self.assertEqual(page, convert_book_text(page, BookImportOptions(locale=locale)).text)

    def test_a_letter_of_another_language_is_not_a_move(self):
        """`Sf6` é cavalo em alemão e palavra em português: a classe é por idioma, não a união de todas."""
        report = convert_book_text("1.d4 Sf6 2.c4", BookImportOptions(locale="pt"))

        self.assertEqual("1.d4 {Sf6} 2.c4", report.text)

    def test_an_unknown_locale_falls_back_to_the_english_letters(self):
        """Mesmo recuo de `candidates._piece_map`: idioma que a tabela não conhece lê só o SAN inglês."""
        page = "1.d4 Nf6 2.c4 e6"

        self.assertEqual(page, convert_book_text(page, BookImportOptions(locale="tlh")).text)

    def test_the_default_locale_is_english(self):
        """O corpus e a suíte chamam `convert_book_text(text)` sem opções: o padrão não pode mudar o que eles liam."""
        self.assertEqual("en", BookImportOptions().locale)


#: O trecho que distingue a nota de notação destruída das outras do relatório
#: (hífen remontado, rótulo sem nível acima, regressão lida como alternativa).
LOST_NOTATION_NOTE = "nenhum foi reconhecido"


def lost_notation_notes(report) -> list[str]:
    return [note for note in report.notes if LOST_NOTATION_NOTE in note]


def corpus_pages() -> list[tuple[str, str, str]]:
    """(nome, texto bruto, idioma) de cada página do corpus de regressão."""
    pages: list[tuple[str, str, str]] = []
    corpus = Path(__file__).resolve().parent / "corpus"
    for source in sorted(corpus.glob("*.txt")):
        if not source.with_suffix(".expected.pgn").is_file():
            continue
        options_file = source.with_suffix(".json")
        options = json.loads(options_file.read_text(encoding="utf-8")) if options_file.is_file() else {}
        pages.append((source.stem, source.read_text(encoding="utf-8"), options.get("locale", "pt")))
    return pages


class LostNotationNoteTests(unittest.TestCase):
    """Parágrafo com cara de lances que sai sem lance nenhum: o relatório diz qual foi.

    O silêncio é o que esconde o defeito. Na Fase 34 a página em português saía
    inteira dentro de um comentário — `1.d4 {Cf6 2.c4 e6 3.Cf3 d5}` — e o diálogo
    dizia "Nenhuma decisão duvidosa."; a mesma calada cobria a página descritiva.
    Nenhum alerta, nenhuma contagem: só a árvore vazia, e o usuário sem saber
    onde procurar.

    O sinal vem da tabela que o programa já tem, `notation_detect.SIGNALS`,
    descontado o que o próprio tokenizador do conversor lê como lance: o que
    sobra é notação que outro leitor do programa vê no parágrafo e este não.
    """

    def test_a_page_read_in_the_wrong_locale_is_not_lost_in_silence(self):
        """A caixa de notação diz inglês e a página é portuguesa: nada é lance, e agora o relatório diz."""
        page = "1.Cf3 Cf6 2.Cc3 Cc6 3.Ae2 Ae7"

        report = convert_book_text(page, BookImportOptions(locale="en"))

        self.assertEqual(f"{{{page}}}", report.text)
        self.assertEqual(1, len(lost_notation_notes(report)))

    def test_the_note_names_the_paragraph(self):
        """É a única maneira de achar o trecho: a página tem dezenas de parágrafos e um relatório tem linhas."""
        page = "A ABERTURA ESPANHOLA\n\n1.Cf3 Cf6 2.Cc3 Cc6 3.Ae2 Ae7 4.Td1 Dc7"

        notes = lost_notation_notes(convert_book_text(page, BookImportOptions(locale="en")))

        self.assertEqual(1, len(notes))
        self.assertIn("1.Cf3 Cf6 2.Cc3 Cc6", notes[0])

    def test_a_move_number_left_alone_is_not_a_move(self):
        """`1.` e `2.` chegam ao PGN como notação e não são lance nenhum.

        Contados como notação eles diriam que o parágrafo se salvou, e o parágrafo
        inteiro está no comentário ao lado deles.
        """
        report = convert_book_text("1. Cf3 Cf6 2. Cc3 Cc6", BookImportOptions(locale="en"))

        self.assertEqual("1. {Cf3 Cf6 2. Cc3 Cc6}", report.text)
        self.assertEqual(1, len(lost_notation_notes(report)))

    def test_a_page_that_converts_whole_says_nothing(self):
        """Nota em página que converteu é ruído, e ruído é o que faz o usuário parar de ler o relatório."""
        pages = {
            "en": "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Bg5 e6 7.Qd2",
            "pt": "1.e4 c5 2.Cf3 d6 3.d4 cxd4 4.Cxd4 Cf6 5.Cc3 a6 6.Bg5 e6 7.Dd2",
            "es": "1.e4 c5 2.Cf3 d6 3.d4 cxd4 4.Cxd4 Cf6 5.Cc3 a6 6.Ag5 e6 7.Dd2",
            "de": "1.e4 c5 2.Sf3 d6 3.d4 cxd4 4.Sxd4 Sf6 5.Sc3 a6 6.Lg5 e6 7.Dd2",
        }

        for locale, page in pages.items():
            with self.subTest(locale=locale):
                self.assertEqual([], lost_notation_notes(convert_book_text(page, BookImportOptions(locale=locale))))

    def test_prose_says_nothing(self):
        """Prosa não tem lance para perder, e um parágrafo de prosa é a metade do livro que o `{}` guarda."""
        prose = [
            "Cada lance conta nesta abertura, e Chega um momento em que a Dama entra.",
            "White has the freer play, but Black has the bishop pair and a solid structure.",
            "A ABERTURA ESPANHOLA",
            "PARTIDA N.o 13 Defesa Siciliana V. SMYSLOV - I. RUDAKOVSKY",
        ]

        for paragraph in prose:
            with self.subTest(paragraph=paragraph[:24]):
                self.assertEqual([], lost_notation_notes(convert_book_text(paragraph)))

    def test_a_line_cited_in_a_sentence_is_not_a_destroyed_paragraph(self):
        """A citação volta à prosa de propósito, e o sumário já a conta: a nota aqui seria o alarme errado."""
        sentences = [
            "White threatens both Nxe6 and Nd5 in this quiet position of the opening.",
            "Placing the queen on d2 in the 6.Bg5 Najdorf is much less demanding for Black.",
        ]

        for sentence in sentences:
            with self.subTest(sentence=sentence[:24]):
                self.assertEqual([], lost_notation_notes(convert_book_text(sentence)))

    def test_no_page_of_the_corpus_gets_the_note(self):
        """A contagem de falso positivo, rodada em vez de prometida: 20 páginas, zero notas.

        Nenhuma página do corpus perde os lances no idioma dela — as cinco
        descritivas deixaram de perder quando o conversor aprendeu a notação
        (§3.6) —, e nota em página que converteu é ruído. Ruído é o que faz o
        usuário parar de ler o relatório, e aí a nota de verdade também passa.

        O texto entra como o usuário o cola, sem `clean_pdf_text`: a remontagem de
        parágrafo muda quantas notas uma página receberia, nunca se ela recebe
        alguma (medido nas duas leituras).
        """
        noted = {
            name
            for name, raw_text, locale in corpus_pages()
            if lost_notation_notes(convert_book_text(raw_text, BookImportOptions(locale=locale)))
        }

        self.assertEqual(set(), noted)


class TypographicGlyphTests(unittest.TestCase):
    """Glifos que o editor resolve depois, mas que a estrutura precisa ver antes dela."""

    def test_a_typographic_ellipsis_is_a_black_move_number(self):
        """`7…h6` é como o extrator de PDF entrega `7...h6`."""
        self.assertEqual("7.Qd2 7...h6 8.Be3", convert_book_text("7.Qd2 7…h6 8.Be3").text)

    def test_a_loose_ellipsis_after_the_move_number_is_a_black_move(self):
        """`1. ...Ta1` é como os livros brasileiros imprimem o lance das pretas."""
        converted = convert_book_text("1.Tc4 1. ...Ta1 2.Rc7", BookImportOptions(locale="pt")).text

        self.assertEqual("1.Tc4 1. ...Ta1 2.Rc7", converted)

    def test_castling_with_a_typographic_minus_is_castling(self):
        """U+2212 no lugar do hífen: o livro imprime `O−O` e o roque não é lance nenhum."""
        self.assertEqual("5.O-O Be7 6.Re1", convert_book_text("5.O−O Be7 6.Re1").text)

    def test_a_figurine_is_a_piece_letter(self):
        self.assertEqual("1.d4 Nf6 2.c4 e6 3.Nf3", convert_book_text("1.d4 ♘f6 2.c4 e6 3.♘f3").text)

    def test_a_broken_hyphen_is_still_rebuilt_before_the_glyphs_erase_it(self):
        """`_STRUCTURAL_GLYPHS` **apaga** o hífen condicional; remontá-lo tem de vir antes.

        Trocada a ordem, o `double­edged` do livro perdia o hífen em vez de
        recuperá-lo -- e nada na saída diria qual das duas coisas aconteceu.
        """
        report = convert_book_text("8.Be3 a double­edged move 8...Ng4")

        self.assertEqual("8.Be3 {a double-edged move} 8...Ng4", report.text)
        self.assertEqual(["1 hífen(s) quebrado(s) pelo extrator de PDF remontado(s)."], report.notes)


class GameResultTests(unittest.TestCase):
    def test_the_result_does_not_close_a_sentence_around_the_last_moves(self):
        """`1/2-1/2` lido como palavra fazia dos dois últimos lances uma citação.

        Prosa de um lado, "palavra" do outro, e até dois lances assim voltam ao
        comentário (`_demote_citations`). Os dois últimos lances da partida
        desapareciam dentro da frase que a precedia.
        """
        page = "5.O-O Be7 As brancas ainda nao decidiram o plano... 6.Te1 b5 1/2-1/2"

        converted = convert_book_text(page, BookImportOptions(locale="pt")).text

        self.assertEqual("5.O-O Be7 {As brancas ainda nao decidiram o plano...} 6.Te1 b5 1/2-1/2", converted)

    def test_every_pgn_result_is_read_as_a_result(self):
        for result in ("1-0", "0-1", "1/2-1/2", "*"):
            with self.subTest(result=result):
                page = f"2.Nf3 a comment here 3.d4 cxd4 {result}"
                self.assertEqual(f"2.Nf3 {{a comment here}} 3.d4 cxd4 {result}", convert_book_text(page).text)


class BracketTests(unittest.TestCase):
    def test_a_bracket_becomes_a_variation(self):
        converted = convert_book_text("11.Nce2 Qb6 [11...Nxe4? 12.Qxb4!] 12.e5").text
        self.assertEqual("11.Nce2 Qb6 ( 11...Nxe4? 12.Qxb4! ) 12.e5", converted)

    def test_a_semicolon_inside_a_bracket_separates_sisters(self):
        converted = convert_book_text("15.Bh6 g6 [15...Nh5? 16.exd5; 15...Ne8? 16.Rxe8] 16.Bxf8").text
        self.assertEqual("15.Bh6 g6 ( 15...Nh5? 16.exd5 ) ( 15...Ne8? 16.Rxe8 ) 16.Bxf8", converted)

    def test_pgn_headers_and_drawing_commands_are_not_brackets(self):
        """`assertIn` passava com `{[Event "Teste"]}`: o texto estava la, o cabecalho nao."""
        source = '[Event "Teste"]\n1.e4 {[%cal Ge2e4]} c5'

        self.assertEqual('[Event "Teste"]\n1.e4 {[%cal Ge2e4]} c5', convert_book_text(source).text)

    def test_a_drawing_command_outside_a_comment_is_not_prose(self):
        """`[%cal Ge4]` cru no meio da frase: ele e comando, nao assunto dela."""
        self.assertEqual(
            "1.e4 [%cal Ge2e4] c5",
            convert_book_text("1.e4 [%cal Ge2e4] c5").text,
        )

    def test_the_count_is_of_the_brackets_that_became_variations(self):
        """O sumario conta variante, nao `[`."""
        self.assertEqual(1, convert_book_text("11.Nce2 Qb6 [11...Nxe4? 12.Qxb4!] 12.e5").stats["brackets"])
        self.assertEqual(
            2, convert_book_text("15.Bh6 g6 [15...Nh5? 16.exd5; 15...Ne8? 16.Rxe8] 16.Bxf8").stats["brackets"]
        )

    def test_a_bracket_without_a_move_inside_is_not_counted(self):
        """`[on b3]` nao tem lance dentro: `_settle_parens` o devolve a prosa.

        Contar o `[` prometia no sumario uma variante que o PGN exportado nao
        tem -- e o relatorio e o unico lugar onde quem cola a pagina confere o
        que o conversor fez.
        """
        report = convert_book_text("16.Nbd4 The knight [on b3] was badly placed. 16...Qb6")

        self.assertEqual("16.Nbd4 {The knight (on b3) was badly placed.} 16...Qb6", report.text)
        self.assertEqual(0, report.stats["brackets"])
        self.assertNotIn("colchetes", report.summary())


class PgnHeaderTests(unittest.TestCase):
    """Converter um documento que **ja** tem cabecalhos nao pode destrui-los.

    E o caso mais facil de cair: a exportacao do proprio editor, um `.pgn`
    qualquer e todo bloco de diagrama que o leitor de PDF escreve chegam aqui com
    linhas `[Tag "valor"]`. Elas iam para a remontagem de paragrafo como prosa e
    saiam como `{[Event "..."]}` -- cada um dos tres casos abaixo e um estrago
    diferente do mesmo token perdido.
    """

    def test_two_games_with_headers_stay_two_games(self):
        """Sem a linha de cabecalho, `game_splitter` nao ve a fronteira e as duas viram uma."""
        document = (
            '[Event "Hastings 1895"]\n[White "Steinitz"]\n[Result "1-0"]\n\n'
            "1. e4 e5 2. Nf3 Nc6 1-0\n\n"
            '[Event "Zurich 1953"]\n[White "Smyslov"]\n[Result "1/2-1/2"]\n\n'
            "1. d4 Nf6 2. c4 e6 1/2-1/2\n"
        )

        segments = split_games(convert_book_text(document).text)

        self.assertEqual(["Hastings 1895", "Zurich 1953"], [segment.headers["Event"] for segment in segments])
        self.assertEqual(["Steinitz", "Smyslov"], [segment.headers["White"] for segment in segments])
        self.assertEqual(["1. e4 e5 2. Nf3 Nc6 1-0", "1. d4 Nf6 2. c4 e6 1/2-1/2"], [s.body.strip() for s in segments])

    def test_an_exercise_keeps_the_position_its_fen_sets(self):
        """`[FEN]` perdido nao e so texto a menos: o lance seguinte reancora em outro lance legal.

        Na posicao do exercicio `Rc4` e a torre de c1 para c4. Sem o `[FEN]` a
        partida volta a comecar da posicao inicial, onde `Rc4` nao existe -- e o
        editor ficava com o peao, `c4`, sem dizer nada.
        """
        exercise = (
            '[Event "Exercicio 47"]\n[SetUp "1"]\n[FEN "1K6/1P6/8/8/8/8/r7/2R3k1 w - - 0 1"]\n\n1.Rc4 Ra1 2.Rb4 Rc1 *\n'
        )

        segment = split_games(convert_book_text(exercise).text)[0]

        self.assertEqual("1K6/1P6/8/8/8/8/r7/2R3k1 w - - 0 1", segment.headers["FEN"])
        self.assertEqual("1", segment.headers["SetUp"])
        self.assertEqual(["c1c4", "a2a1", "c4b4", "a1c1"], self._uci(segment.headers["FEN"], segment.body))

    def test_an_ocr_diagram_block_survives_the_conversion(self):
        """O bloco que o leitor de PDF escreveu passa byte a byte -- e por ele que a revisao o reencontra.

        `diagram_text.sync_reviewed_blocks` acha o bloco pelo par (`Site`,
        `DiagramOCR`) e pelo comentario da linha de cima. Qualquer um dos dois
        reescrito, e a decisao da fila de revisao nao chega mais ao texto.
        """
        block = diagram_block(
            {
                "diagram": "0",
                "fen": "1K6/1P6/8/8/8/8/r7/2R3k1 w - - 0 1",
                "pdf": "Livro.pdf",
                "page": 7,
                "confidence": 0.95,
                "problems": [],
            }
        )

        self.assertEqual(block.strip(), convert_book_text(block).text)

    @staticmethod
    def _uci(fen: str, movetext: str) -> list[str]:
        game = chess.pgn.read_game(io.StringIO(f'[SetUp "1"]\n[FEN "{fen}"]\n\n{movetext}'))
        assert game is not None
        return [move.uci() for move in game.mainline_moves()]


class ProseParenthesisTests(unittest.TestCase):
    """Parentese de prosa nao e parentese de variante.

    O caractere e o mesmo nos dois papeis, entao nenhuma regra local sobre o
    `(` sozinho acerta: quem decide e o **par**. Um `)` que nao fecha nada nao
    pode ser delimitador de variante -- e disso nao ha duvida nenhuma --, e um
    par que nao tem lance nenhum dentro nao delimita linha alguma.
    """

    def test_a_parenthesis_inside_a_sentence_stays_in_the_comment(self):
        """A frase e uma, e o parentese e dela. Antes a frase saia partida em
        tres comentarios, com `b3` virando lance de uma variante fantasma."""
        converted = convert_book_text("16.Nbd4 The knight (on b3) was badly placed. 16...Qb6").text
        self.assertEqual("16.Nbd4 {The knight (on b3) was badly placed.} 16...Qb6", converted)

    def test_a_label_cited_in_the_prose_leaves_no_loose_parenthesis(self):
        """`as the line in C) above also shows.`: o `)` nao fecha a variante do `B)`.

        E o caso que o livro escreve de verdade. O `)` solto fechava a irma no
        meio da frase e sobrava um segundo `)` no PGN -- arvore quebrada.
        """
        page = "\n".join(
            [
                "7...h6",
                "A) 8.Be3 Ng4 9.0-0-0",
                "B) 8.Bh4 Nxe4 wins a pawn, as the line in C) above also shows.",
            ]
        )
        converted = convert_book_text(page).text

        self.assertEqual(
            "7...h6 {A)} 8.Be3 ( {B)} 8.Bh4 Nxe4 {wins a pawn, as the line in C) above also shows.} ) Ng4 9.0-0-0",
            converted,
        )
        self.assertEqual([], [issue.code for issue in parse(converted).issues if issue.code == "UNBALANCED_PAREN"])

    def test_a_parenthesis_with_a_line_inside_is_still_a_variation(self):
        """A pagina que **escreve** parenteses nao perde nada: lance dentro, variante."""
        converted = convert_book_text("1.e4 c5 (1...e5 2.Nf3 is the other main line.) 2.Nf3 d6").text
        self.assertEqual("1.e4 c5 ( 1...e5 2.Nf3 {is the other main line.} ) 2.Nf3 d6", converted)

    def test_a_move_before_a_parenthesis_is_not_a_move_cited_in_a_sentence(self):
        """Abrir parentese nao e continuar a frase, entao o lance antes dele fica na linha.

        Devolver o parentese a prosa poe prosa dos dois lados de `8...Nxe4`, e
        a regra de citacao o levaria para dentro do comentario -- um lance fora
        da arvore em troca de um parentese no lugar.
        """
        converted = convert_book_text("8.Bh4 is met by 8...Nxe4 (a known resource) 9.Bxd8").text
        self.assertEqual("8.Bh4 {is met by} 8...Nxe4 {(a known resource)} 9.Bxd8", converted)

    def test_a_parenthesis_that_never_closes_does_not_open_a_variation(self):
        """Parentese aberto e nunca fechado era variante aberta ate o fim do PGN."""
        converted = convert_book_text("8.Bh4 the trap (see the diagram below. 8...Nxe4").text
        self.assertEqual("8.Bh4 {the trap (see the diagram below.} 8...Nxe4", converted)

    def test_a_variation_split_across_two_paragraphs_still_closes(self):
        """Parentese sozinho entre dois lances passa cru pelo paragrafo, e e o que salva esta pagina.

        A linha em branco separa os paragrafos e `_wrap_prose` ve um por vez:
        nenhuma das metades fecha, e `_settle_parens` da as duas por prosa. Mas
        um parentese sem prosa ao lado sai cru do paragrafo, e `_balance_parens`
        casa os dois na partida. Conter o parentese ja no paragrafo -- poe-lo num
        comentario, como manda a regra 3 -- cortaria a arvore quase ao meio: 81 nós
        viram 33 em `tests/corpus/smyslov_rudakovsky_1945.txt`, lida no idioma dela.
        """
        page = "\n".join(["1.e4 c5 2.Nf3 d6 (3.Bb5+ Bd7", "", "4.Bxd7+ Qxd7)", "", "3.d4 cxd4"])
        converted = convert_book_text(page).text

        self.assertIn("( 3.Bb5+ Bd7 4.Bxd7+ Qxd7 )", converted)
        self.assertEqual([], [issue for issue in parse(converted).issues if issue.severity == "error"])
        self.assertEqual([], [issue.code for issue in parse(converted).issues if "PAREN" in issue.code])

    def test_a_parenthesis_the_game_never_opened_goes_into_a_comment(self):
        """`)` sozinho entre dois lances saía cru e quebrava a árvore do editor.

        É o outro lado do teste acima. Dentro do parágrafo os dois casos são o
        mesmo: `_settle_parens` devolve o parêntese à prosa e, sem prosa ao
        lado, ele passa cru. Quem os separa é a partida -- lá o `)` da variante
        partida acha o `(` do parágrafo de cima, e este não acha nada.
        """
        converted = convert_book_text("1.e4 c5 2.Nf3 ) d6 3.d4 cxd4").text

        self.assertEqual("1.e4 c5 2.Nf3 {)} d6 3.d4 cxd4", converted)
        self.assertEqual([], [issue.code for issue in parse(converted).issues if "PAREN" in issue.code])
        self.assertEqual([], [issue for issue in parse(converted).issues if issue.severity == "error"])

    def test_the_loose_parenthesis_is_contained_without_rule_1_too(self):
        """Com `labels_to_variations=False` não há espinha, e o documento é o escopo."""
        options = BookImportOptions(labels_to_variations=False)
        converted = convert_book_text("1.e4 c5 2.Nf3 ) d6 3.d4 cxd4", options).text

        self.assertEqual("1.e4 c5 2.Nf3 {)} d6 3.d4 cxd4", converted)
        self.assertEqual([], [issue.code for issue in parse(converted).issues if "PAREN" in issue.code])

    def test_a_variation_the_game_never_closes_goes_into_a_comment(self):
        """`(` que a partida termina sem fechar vira `{(}`, e os lances ficam na linha.

        Fechar no fim da partida diria que tudo depois do `(` e variante; o livro
        nao disse isso, e o editor mostrava `UNCLOSED_VARIATION` como erro.
        """
        converted = convert_book_text("1.e4 c5 ( 2.Nf3 d6").text

        self.assertEqual("1.e4 c5 {(} 2.Nf3 d6", converted)
        self.assertEqual([], [issue for issue in parse(converted).issues if issue.severity == "error"])

    def test_the_unclosed_variation_is_contained_without_rule_1_too(self):
        options = BookImportOptions(labels_to_variations=False)
        converted = convert_book_text("1.e4 c5 ( 2.Nf3 d6", options).text

        self.assertEqual("1.e4 c5 {(} 2.Nf3 d6", converted)

    def test_a_closed_variation_keeps_its_parentheses(self):
        """So o parentese sem par muda: a variante fechada fica, o `)` e o `(` soltos viram comentario."""
        converted = convert_book_text("1.e4 c5 ( 1...e5 ) 2.Nf3 ) 2...d6 ( 3.d4").text

        self.assertEqual("1.e4 c5 ( 1...e5 ) 2.Nf3 {)} 2...d6 {(} 3.d4", converted)


class VariationWithoutAnAnchorTests(unittest.TestCase):
    """O par que o livro escreve antes do primeiro lance da partida nao e `)` sem par.

    O `(` nao tem lance a que ancorar a variante, e a leitura o ignora
    (`ORPHAN_VARIATION`). O `)` dele chegava com a pilha vazia e ganhava um
    segundo aviso, `UNBALANCED_PAREN` -- dois avisos para um par casado. Nos
    quatro livros da Fase 45 eram todos os 44: um `)` acusado por `(` ignorado
    (de la Villa 15, Hansen 0, Nimzovitsch 24, Stonewall 5).

    Fechar a conta na leitura, e nao tirar o parentese do texto: os dois
    caracteres sao do livro, e `)` cru e o que termina uma citacao colhida
    (`_citation_end`). Descartado na conversao, ele levava lances consigo --
    medido nos quatro livros: a linha principal do Nimzovitsch perdia 49 lances
    tirando o par, e 28 lances ilegais entravam na arvore do Stonewall tirando
    so o `)`.
    """

    def test_the_pair_the_book_wrote_before_the_first_move_is_not_a_loose_paren(self):
        """`{prosa} ( 1...Ra7 ) {prosa} 1...Rb2`: a prosa toda antes do `(` virou comentario."""
        converted = convert_book_text("The rook is passive here. (1...Ra7) and they play 1...Rb2 2.Rxa5 Ra2").text

        self.assertEqual(
            "{The rook is passive here.} ( 1...Ra7 ) {and they play} 1...Rb2 2.Rxa5 Ra2",
            converted,
        )
        issues = [issue.code for issue in parse(converted).issues]
        self.assertNotIn("UNBALANCED_PAREN", issues)
        self.assertIn("ORPHAN_VARIATION", issues)

    def test_the_moves_inside_it_still_reach_the_line(self):
        """Ignorado o `(`, o par ja nao delimitava nada: os lances de dentro ficam na linha."""
        converted = convert_book_text("A dubious gambit. (1.f4 e5) with reversed colours, we think.").text

        self.assertEqual(["f4", "e5"], [move.san for move in parse(converted).moves])

    def test_the_inner_variation_is_still_a_variation(self):
        """`1.e4` ancora o par de dentro: so o de fora e que nao tem lance antes."""
        converted = convert_book_text("A thought. ( 1.e4 ( 1.d4 d5 ) e5 ) and so on.").text

        self.assertEqual("{A thought.} ( 1.e4 ( 1.d4 d5 ) e5 ) {and so on.}", converted)
        ast = parse(converted)
        self.assertNotIn("UNBALANCED_PAREN", [issue.code for issue in ast.issues])
        self.assertEqual(["e4", "e5"], [move.san for move in ast.moves])
        self.assertEqual(["d4", "d5"], [move.san for move in ast.moves[0].variations[0]])

    def test_a_close_paren_with_no_open_at_all_is_still_reported(self):
        """A conta nao fica frouxa: `)` que nao fecha `(` nenhum continua acusado.

        Pela conversao ele nem chega cru ao leitor (`_balance_parens` o poe num
        comentario), e por isso o texto aqui e escrito a mao.
        """
        issues = [issue.code for issue in parse("1.e4 e5 ) 2.Nf3").issues]

        self.assertIn("UNBALANCED_PAREN", issues)


class ProseTests(unittest.TestCase):
    def test_prose_becomes_a_comment_instead_of_disappearing(self):
        converted = convert_book_text("8.Bh4? falls into an elementary trap: 8...Nxe4").text
        self.assertEqual("8.Bh4? {falls into an elementary trap:} 8...Nxe4", converted)

    def test_a_square_named_in_a_sentence_stays_prose(self):
        converted = convert_book_text("16.Nbd4 Admitting that the knight is badly placed on b3. 16...Qb6").text
        self.assertEqual("16.Nbd4 {Admitting that the knight is badly placed on b3.} 16...Qb6", converted)

    def test_a_line_cited_inside_a_sentence_stays_prose(self):
        """ "transposes to the 6.Be3 e6 variation" nao e uma linha a jogar."""
        converted = convert_book_text("9.f3 transposes to the 6.Be3 e6 variation, which suits Black.").text
        self.assertEqual("9.f3 {transposes to the 6.Be3 e6 variation, which suits Black.}", converted)

    def test_a_connector_before_a_real_line_does_not_demote_it(self):
        """`[After 16.Bg2?! e5!]` tem prosa dos dois lados e mesmo assim e linha."""
        converted = convert_book_text("16.Nbd4 [After 16.Bg2?! e5! White is worse.] 16...Qb6").text
        self.assertEqual("16.Nbd4 ( {After} 16.Bg2?! e5! {White is worse.} ) 16...Qb6", converted)

    def test_a_line_that_ends_in_moves_is_not_a_citation(self):
        converted = convert_book_text("8.Bh4 is met by the simple 8...Nxe4").text
        self.assertEqual("8.Bh4 {is met by the simple} 8...Nxe4", converted)

    def test_the_final_period_is_not_the_other_side_of_the_sentence(self):
        """O ponto que o livro poe depois do ultimo lance nao e a prosa que falta.

        "a borda conta como notacao": lance no fim do paragrafo nao e citacao,
        porque nao ha o outro lado da frase. O `.` colado no lance fazia esse
        papel, e a corrida inteira ia ao comentario -- no Hansen, pagina 15, com
        ela os dois meios-lances do ramo `a)`.
        """
        converted = convert_book_text("the cannot be captured 8...Nxe4 9.Rxd8#.").text
        self.assertEqual("{the cannot be captured} 8...Nxe4 9.Rxd8#", converted)

    def test_the_next_half_move_announced_in_the_prose_continues_the_line(self):
        """`16.Nbd4 ... and now 16...Qb6 seems easiest. 17.Qc2`: `16...Qb6` continua a linha.

        O nivel guardava um `ja comecou`, e com ele todo lance cercado de prosa
        numa linha comecada virava citacao -- inclusive o meio-lance **seguinte**
        ao ultimo jogado, que e como o *Stonewall* anuncia a novidade que
        recomenda ("and now 13...b6N= seems easiest"). Guardando o meio-lance em
        vez do `bool`, e a numeracao da pagina que decide.
        """
        page = "16.Nbd4 This was Hansen - Sargissian, 1999, and now 16...Qb6 seems easiest. 17.Qc2"

        converted = convert_book_text(page).text

        self.assertEqual(
            "16.Nbd4 {This was Hansen - Sargissian, 1999, and now} 16...Qb6 {seems easiest.} 17.Qc2", converted
        )

    def test_the_novelty_the_prose_recommends_reaches_the_movetext(self):
        """A mesma forma com a marca de novidade colada, que e como o livro a imprime.

        Das 95 grafias coladas do *Stonewall*, 14 ficavam em prosa; 8 delas eram
        esta forma. O `N` do token e o `$146` que a exportacao escreve, a decisao
        do dono de 2026-12-09.
        """
        page = "16.Nbd4 This was Hansen - Sargissian, 1999, and now 16...Qb6N= seems easiest. 17.Qc2"

        ast = parse(convert_book_text(page).text)

        self.assertEqual(["Nbd4", "Qb6", "Qc2"], [move.san for move in ast.moves])
        self.assertEqual(["N", "="], ast.moves[1].nags)

    def test_a_half_move_that_does_not_follow_the_last_one_is_still_a_citation(self):
        """`16.Nbd4 ... 18...Qb6 ... 17.Qc2`: numero que nao continua a linha segue citacao.

        E o contra-exemplo que mantem a regra estreita: a pagina cita um lance de
        outro ponto da partida, e `transposes to the 6.Be3 e6 variation` (acima)
        e a mesma coisa pelo numero para tras.
        """
        page = "16.Nbd4 The same plan works after 18...Qb6 in the other game. 16...Qb6 17.Qc2"

        converted = convert_book_text(page).text

        self.assertEqual("16.Nbd4 {The same plan works after 18...Qb6 in the other game.} 16...Qb6 17.Qc2", converted)


class LowercaseBranchTests(unittest.TestCase):
    """O ramo que o livro rotula com letra minuscula (`a)`, `b)`, `c)`) ganha ancora propria.

    `15.Rad1, and now: a) ... b) ... c) ...` -- o livro corta a analise de uma
    partida em ramos, e cada um e uma alternativa no meio-lance **seguinte** ao
    lance que os anuncia. Sem ancora, os tres entravam em sequencia na mesma
    linha, tres meios-lances do mesmo numero.

    A mesma tipografia serve a enumeracao de prosa, e o livro de texto a usa
    muito mais. Das 16 corridas de rotulo minusculo dos quatro livros da
    auditoria, 2 sao lista de ramos (paginas 15 e 25 do Hansen) e 14 nao -- 12
    no *Meu Sistema*, todas prosa. Quem separa as duas e o meio-lance que o ramo
    escreve na cabeca (veja `_branch_group`).
    """

    def test_the_lowercase_branches_become_variations_of_the_anchor_move(self):
        page = "\n".join(
            [
                "14...Nd4",
                "15.Rad1 and now:",
                "a) 15...Qxa4 16.Rxd8#",
                "b) 15...Nxf3+ 16.Bxf3 and Black can resign.",
                "c) 15...Bd5 16.Qxd7+ and White is a piece up",
            ]
        )

        report = convert_book_text(page)

        # A forma e a do rotulo maiusculo (R-803, `_render_group`): o primeiro
        # ramo continua a linha pelo seu primeiro lance, os irmaos entram entre
        # `( )` logo depois dele, e o resto do primeiro ramo segue. O `{a)}` do
        # primeiro ramo tambem vai ao texto, desde a Fase 53 (`f754860`).
        self.assertEqual(
            "14...Nd4 15.Rad1 {and now:} {a)} 15...Qxa4 "
            "( {b)} 15...Nxf3+ 16.Bxf3 {and Black can resign.} ) "
            "( {c)} 15...Bd5 16.Qxd7+ {and White is a piece up} ) 16.Rxd8#",
            report.text,
        )

    def test_a_prose_enumeration_is_not_a_branch_list(self):
        """Nenhum ramo comeca em lance: a enumeracao e prosa, e prosa nao vira variante.

        Sao as 12 corridas do *Meu Sistema* ("a) ganho material; b) ruptura do
        contato entre a torre e o peao"), que lidas como ramo viravam variante
        sem lance nenhum dentro.
        """
        page = "1.d4 d5\na) ganho material;\nb) ruptura do contato;\nc) ganho de tempo."

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual("1.d4 d5 {a) ganho material;} {b) ruptura do contato;} {c) ganho de tempo.}", report.text)
        self.assertEqual(0, report.stats["labels"])

    def test_a_single_branch_that_starts_on_a_move_is_not_a_branch_list(self):
        """Um ramo sozinho comecando em lance nao e lista: e a pagina 111 do *Stonewall*.

        Ali o livro escreve `a) 7.Bf4 Bxf4 ...` e `b) White could also start
        with 7.Nc3`, e so o primeiro comeca em lance. Dois ramos no mesmo
        meio-lance e o que faz a lista; um so nao diz onde a ancora esta.
        """
        page = "6.0-0 0-0\na) 7.Bf4 Bxf4 8.gxf4 and now the normal move is 8...c6\nb) White could also start with 7.Nc3"

        report = convert_book_text(page)

        self.assertEqual(0, report.stats["labels"])
        self.assertNotIn("( {b)}", report.text)

    def test_the_result_printed_under_the_last_branch_ends_the_game_outside_it(self):
        """O `1-0` da linha de baixo do ultimo ramo e o termino da partida, nao parte da variante.

        A regra e a de `add_paragraph` (Fase 31): em PGN o resultado vem depois
        de toda variante fechada. O grupo de rotulos nao a tinha, e o `1-0` da
        pagina 15 do Hansen saia dentro do `( )` do irmao -- a partida exportava
        `[Result "*"]` com o `1-0` escrito no movetext.
        """
        page = "14...Nd4\n15.Rad1 and now:\na) 15...Qxa4 16.Rxd8#\nb) 15...Nxf3+ 16.Bxf3 and Black resigns 1-0"

        report = convert_book_text(page)

        self.assertEqual(
            "14...Nd4 15.Rad1 {and now:} {a)} 15...Qxa4 ( {b)} 15...Nxf3+ 16.Bxf3 {and Black resigns} ) 16.Rxd8# 1-0",
            report.text,
        )


class LabelInASentenceTests(unittest.TestCase):
    """A frase que anuncia as secoes do capitulo nao joga os lances delas.

    O livro de abertura abre o capitulo anunciando o que vem: `Now we have a
    major branching point, with A) 8.a4, B) 8.Bb2 and C) 8.Ne5 all requiring
    attention.`. O lance de cada rotulo nomeia uma secao, e a linha dela vem
    depois, debaixo do titulo que o livro lhe da na cabeca da linha (`A) 8.a4`).
    Lidos como lances a jogar, os tres anuncios enchiam a linha de meios-lances
    do mesmo numero e o titulo logo abaixo repetia o primeiro: `8.a4 8.Bb2
    8.Ne5 8.a4`, o duplicado que o dono viu (paginas 107 e 224 do *Playing the
    Stonewall Dutch*).

    Sao 115 anuncios nos quatro livros da auditoria, 114 no *Stonewall* e 1 no
    *Meu Sistema*.
    """

    def test_the_sentence_that_announces_the_sections_does_not_play_their_moves(self):
        page = "\n".join(
            [
                "7...Qe7",
                "A major branching point, with A) 8.a4, B) 8.Bb2 and C) 8.Ne5.",
                "A) 8.a4",
                "B) 8.Bb2 0-0",
            ]
        )

        report = convert_book_text(page)

        self.assertEqual(
            "7...Qe7 {A major branching point, with A) 8.a4, B) 8.Bb2 and C) 8.Ne5.} {A)} 8.a4 ( {B)} 8.Bb2 0-0 )",
            report.text,
        )

    def test_the_external_reader_plays_the_announced_move_once(self):
        """A conta que importa esta no leitor: um `8.a4` so na linha, e nao quatro oitavos das brancas."""
        page = "7...Qe7\nA major branching point, with A) 8.a4 and B) 8.Bb2.\nA) 8.a4\n8...0-0"

        report = convert_book_text(page)

        position = '[SetUp "1"]\n[FEN "rnbqk2r/pp4pp/2pbpn2/3p1p2/2PP4/1P3NP1/P3PPBP/RNBQ1RK1 b kq - 0 7"]'
        game = chess.pgn.read_game(io.StringIO(f"{position}\n\n{report.text} *"))
        self.assertEqual([], game.errors)
        self.assertEqual(["Qe7", "a4", "O-O"], [node.san() for node in game.mainline()])

    def test_a_numbered_label_body_in_the_sentence_is_not_a_move_of_its_own(self):
        """O corpo numerado (`A2`) tem a forma de um lance solto, e encosta no lance do rotulo anterior.

        A virgula que separa os dois anuncios nao conta como vizinha
        (`_MOVE_SEPARATORS`), entao `A2` encostava em `8.a4` e ia a notacao.
        Com isso o `)` do proprio rotulo ficava sozinho entre notacao e saia
        `A2 {)}`, e `8.Bb2` entrava na linha -- a frase anuncia a secao, nao
        joga o lance dela. Sao 11 corpos assim nos quatro livros da auditoria,
        todos no *Stonewall* (paginas 56, 153, 172, 273, 493 e 511).
        """
        page = "7...Qe7\nA branching point, with A1) 8.a4, A2) 8.Bb2 and A3) 8.Ne5.\nA1) 8.a4"

        report = convert_book_text(page)

        self.assertEqual(
            "7...Qe7 {A branching point, with A1) 8.a4, A2) 8.Bb2 and A3) 8.Ne5.} {A1)} 8.a4",
            report.text,
        )

    def test_a_label_inside_a_parenthesis_the_book_opened_is_not_an_announcement(self):
        """O contraexemplo do *Meu Sistema*: com o `(` ao lado, o `1.f4` depois do `)` e lance de verdade."""
        converted = convert_book_text("(I) 1.f4 d5 2.Nf3 c5 3.d3 Nc6 4.Nc3").text
        self.assertEqual("{(I)} 1.f4 d5 2.Nf3 c5 3.d3 Nc6 4.Nc3", converted)

    def test_a_closing_parenthesis_glued_to_the_move_is_not_an_announcement(self):
        """O outro contraexemplo: o livro escreve `7.Rxg7+ Q(ou K)xg7` e a coluna quebrou no meio.

        O paragrafo de baixo comeca em `K)xg7 8.Rh1`, com o `(` na pagina
        anterior: ali o `)` nao tem par mesmo, e o que diz que ele nao e rotulo
        e o `xg7` colado nele -- `LABEL_RE` tambem exige espaco depois do `)`.
        """
        converted = convert_book_text("K)xg7 8.Rh1, ficando as brancas no").text
        self.assertEqual("{K)} xg7 8.Rh1 {ficando as brancas no}", converted)


class FurnitureTests(unittest.TestCase):
    def test_page_furniture_is_dropped(self):
        page = "\n".join(["Position after: 7.Qd2", "7...Be7", "Chapter 1", "10", "Show/Hide Solution", "8.0-0-0"])
        report = convert_book_text(page)
        self.assertNotIn("Position after", report.text)
        self.assertNotIn("Chapter 1", report.text)
        self.assertNotIn("Show/Hide", report.text)

    def test_the_diagram_caption_can_become_a_marker_instead(self):
        page = "7...Be7\nPosition after: 7...Be7\n8.0-0-0"
        report = convert_book_text(page, BookImportOptions(diagram_marks="comment"))
        self.assertIn("{[#]}", report.text)

    def test_each_exercise_becomes_its_own_game(self):
        page = "\n".join(["3", "Chapter 1", "571", "□ 1.?", "Show/Hide Solution", "1.Bh6!‚", "A cold shower."])
        report = convert_book_text(page)
        self.assertIn("=== Exercício 3 — Chapter 1 ===", report.text)
        self.assertIn("brancas jogam", report.text)
        self.assertEqual(1, report.stats["exercises"])


class SeparatorTests(unittest.TestCase):
    def test_a_labeled_line_right_after_a_separator_starts_the_next_game(self):
        """O separador que o trecho rotulado traz ja abriu a partida: nao encerra o grupo dele."""
        report = convert_book_text("1.e4 e5\n\n=== Outra ===\nA) 1.d4 d5 2.c4\nB) 1.c4")
        self.assertEqual("1.e4 e5\n\n=== Outra ===\n\n{A)} 1.d4 ( {B)} 1.c4 ) d5 2.c4", report.text)

    def test_a_separator_inside_a_label_group_still_closes_the_game(self):
        report = convert_book_text("=== Primeira ===\nA) 1.d4 d5\n=== Segunda ===\nA) 1.e4 e5\nB) 1.c4")
        self.assertEqual(
            "=== Primeira ===\n\n{A)} 1.d4 d5\n\n=== Segunda ===\n\n{A)} 1.e4 ( {B)} 1.c4 ) e5", report.text
        )

    def test_a_separator_right_before_a_header_block_survives(self):
        """A linha de cabecalho abre **outro** trecho (`_split_regions`), entao o
        separador antes dela e a ultima linha do trecho de cima e nao tem
        paragrafo nenhum depois de si. Pendurado so no proximo paragrafo, ele
        sumia calado -- e com ele o titulo da partida que o separador nomeia.
        E o que acontece em todo bloco de diagrama que o leitor de PDF escreve
        logo abaixo de um `=== Exercício 3 ===`."""
        report = convert_book_text('1.e4 e5\n=== Segunda ===\n[Event "Torneio"]\n\n1.d4 d5')
        self.assertEqual('1.e4 e5\n\n=== Segunda ===\n[Event "Torneio"]\n1.d4 d5', report.text)
        headers = [segment.headers for segment in split_games(report.text)]
        self.assertEqual([{}, {"Event": "Torneio"}], headers)

    def test_a_separator_that_reaches_the_margin_does_not_swallow_the_line_below(self):
        """O separador e uma linha inteira, nao prosa que a coluna quebrou.

        Um titulo comprido bate na margem direita, e so a margem decidia: a
        linha de baixo era colada nele, o `===` final deixava de terminar a
        linha, o separador virava prosa e as duas partidas saiam como uma."""
        separator = "=== Exercício 12: the Scheveningen with 6.Be3 e6 and 7.Qd2 ==="
        report = convert_book_text(f"1.e4 e5\n{separator}\n1.d4 d5 2.c4")
        self.assertEqual(f"1.e4 e5\n\n{separator}\n\n1.d4 d5 2.c4", report.text)
        self.assertEqual(2, len(split_games(report.text)))


class MoveNumberRegressionTests(unittest.TestCase):
    def test_a_repeated_move_number_opens_a_variation(self):
        """`8.0-0-0` e depois `8.f4!?` nao e o nono lance -- e outro oitavo."""
        report = convert_book_text("8.0-0-0\n8.f4!? b5 9.e5 dxe5")
        self.assertEqual("8.0-0-0 ( 8.f4!? b5 9.e5 dxe5 )", report.text)
        self.assertEqual(1, report.stats["regressions"])
        self.assertTrue(report.notes)

    def test_black_continues_after_white_at_the_same_number(self):
        report = convert_book_text("8.0-0-0\n8...b5 9.Bd3")
        self.assertEqual("8.0-0-0 8...b5 9.Bd3", report.text)
        self.assertEqual(0, report.stats["regressions"])

    def test_the_alternative_closes_where_the_book_resumes_the_line_it_left(self):
        """A variante que a regra 6 abre substitui **um** lance, e acaba onde o livro volta.

        `21...Ke7` continua `21.g4` e `21.Re1?` pela numeracao -- as duas estao
        no lance 21 das brancas. Lido sempre como continuacao da variante, o
        resto da pagina entrava nela: a partida 110 do *Meu Sistema* caia de 51
        lances na linha principal para 2 (Nimzovitsch, pagina 104).
        """
        page = "21.Re1?\nTeria sido correto 21.g4.\n21...Ke7 22.Bc3 Nd5"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual("21.Re1? ( {Teria sido correto} 21.g4 ) 21...Ke7 22.Bc3 Nd5", report.text)
        self.assertEqual(1, report.stats["regressions"])

    def test_an_external_reader_gets_the_whole_line_back(self):
        """A conta que importa esta no leitor: os lances depois da variante voltam a linha principal."""
        page = "21.Re1?\nTeria sido correto 21.g4.\n21...Ke7 22.Bc3 Nd5"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        position = '[FEN "8/5kpp/4pn2/8/8/8/1B3PPP/5RK1 w - - 0 21"]'
        game = chess.pgn.read_game(io.StringIO(f"{position}\n\n{report.text} *"))
        self.assertEqual([], game.errors)
        self.assertEqual(["Re1", "Ke7", "Bc3", "Nd5"], [node.san() for node in game.mainline()])
        self.assertEqual("g4", game.variations[1].san())

    def test_the_alternative_the_book_itself_continues_stays_open(self):
        """`22...h6` passa do ponto de retomada (`21...`), logo e da alternativa."""
        page = "21.Re1?\nTeria sido correto 21.g4 Ke7 22.g5.\n22...h6 23.h4"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual("21.Re1? ( {Teria sido correto} 21.g4 Ke7 22.g5 22...h6 23.h4 )", report.text)

    def test_a_line_that_starts_in_prose_stays_in_the_alternative(self):
        """A coluna estreita quebra a frase da alternativa, e a linha de baixo e dela.

        O livro escreve `Com 9.Qe2 também se defenderia` numa linha e `pois
        sobreviria a troca 9...fxe5 10.Nxe5` na seguinte -- a mesma frase, a
        mesma alternativa. Pelo numero, `9...fxe5` e o ponto em que a linha de
        fora retomaria; fechada ali, a variante perdia os quatro lances que o
        proprio livro deu a ela e a linha principal (`9...Be7`) virava variante
        (*Meu Sistema*, pagina 139).
        """
        page = "9.b4!\nCom 9.Qe2 também se defenderia,\npois sobreviria a troca 9...fxe5 10.Nxe5 Nxe5\n9...Be7 10.Bf4"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual(
            "9.b4! ( {Com} 9.Qe2 {também se defenderia, pois sobreviria a troca} "
            "9...fxe5 10.Nxe5 Nxe5 ) 9...Be7 10.Bf4",
            report.text,
        )

    def test_the_book_announcing_the_continuation_keeps_the_alternative_open(self):
        """Quem diz de qual linha e o lance seguinte e o livro, e ele diz com dois-pontos.

        `Black should have played 14...Nd4 and now:` e, na linha de baixo,
        `15.Qxd7+ Rxd7 16.Nxd4` -- a continuacao da alternativa. Pelo numero,
        `15.` e o ponto em que a linha de fora retomaria: fechada ali, a
        alternativa perdia os lances que o livro deu a ela (Hansen,
        *Catastrophes 9*, pagina 15).
        """
        page = "14...Ncxe5?\n14...Nd4 and now:\n15.Qxd7+ Rxd7 16.Nxd4\n15.Qd1 Bxe4"

        report = convert_book_text(page)

        self.assertEqual(
            "14...Ncxe5? ( 14...Nd4 {and now:} 15.Qxd7+ Rxd7 16.Nxd4 ) 15.Qd1 Bxe4",
            report.text,
        )

    def test_the_sentence_cut_at_the_column_edge_keeps_the_alternative_open(self):
        """O livro anuncia a continuacao sem dois-pontos: a frase simplesmente nao acabou.

        `Ao se jogar 18...cxd5 poderia seguir` e, na linha de baixo, `19.exd5
        Nf6 20.Bd3` -- uma frase so, cortada na borda da coluna, e os lances
        dela sao da alternativa. Pelo numero, `19.` e o ponto em que a linha de
        fora retomaria: fechada ali, a alternativa perdia os lances que o livro
        deu a ela, e eles iam para a linha principal, que ficava sem o `19.Rfd1`
        que o livro jogou (*Meu Sistema*, pagina 152).
        """
        page = "18...a6!!\nAo se jogar 18...cxd5 poderia seguir\n19.exd5 Nf6 20.Bd3\n19.Rfd1 Rc7"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual(
            "18...a6!! ( {Ao se jogar} 18...cxd5 {poderia seguir} 19.exd5 Nf6 20.Bd3 ) 19.Rfd1 Rc7",
            report.text,
        )

    def test_the_external_reader_keeps_the_book_move_on_the_line(self):
        """A conta que importa esta no leitor: `19.Rfd1` e da linha principal, `19.exd5` da variante."""
        page = "18...a6!!\nAo se jogar 18...cxd5 poderia seguir\n19.exd5 Nf6 20.Bd3\n19.Rfd1 Rc7"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        position = '[SetUp "1"]\n[FEN "2r1n2k/p5pp/2p1p3/3P4/4P3/8/1P2B1PP/R4RK1 b - - 0 18"]'
        game = chess.pgn.read_game(io.StringIO(f"{position}\n\n{report.text} *"))
        self.assertEqual([], game.errors)
        self.assertEqual(["a6", "Rfd1", "Rc7"], [node.san() for node in game.mainline()])
        self.assertEqual(
            ["cxd5", "exd5", "Nf6", "Bd3"],
            [game.variations[1].san(), *(node.san() for node in game.variations[1].mainline())],
        )

    def test_the_finished_sentence_still_closes_the_alternative(self):
        """O ponto final fecha a frase, e com ela a alternativa -- o contraexemplo do teste de cima.

        `Teria sido correto 21.g4.` e uma frase inteira, e o `21...Ke7` da linha
        de baixo e a resposta que o livro imprimiu na partida. Era o que a
        partida 110 do *Meu Sistema* perdia, e e por isso que a frase cortada
        nao pode valer por qualquer prosa no fim do trecho.
        """
        page = "21.Re1?\nTeria sido correto 21.g4.\n21...Ke7 22.Bc3 Nd5"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual("21.Re1? ( {Teria sido correto} 21.g4 ) 21...Ke7 22.Bc3 Nd5", report.text)

    def test_the_page_marker_between_pages_is_not_a_sentence_of_the_book(self):
        """O marcador que o leitor de PDF escreve na virada nao anuncia continuacao nenhuma.

        Ele cai entre o lance alternativo e a retomada (`{ PDF página 92 }`, 16
        das 237 decisoes dos quatro livros) e acaba em algarismo: nao e frase do
        livro, e a alternativa fecha onde fecharia sem ele.
        """
        page = "21.Re1?\nTeria sido correto 21.g4.\n{ PDF página 92 }\n21...Ke7 22.Bc3 Nd5"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertEqual(
            "21.Re1? ( {Teria sido correto} 21.g4 { PDF página 92 } ) 21...Ke7 22.Bc3 Nd5",
            report.text,
        )

    def test_a_label_group_closes_the_alternative_it_left_behind(self):
        """O grupo de rotulos tambem volta a linha: `A) 7...Bxf4` nao e continuacao de `7.Nc3 ... 8.e3`.

        O grupo nao fazia a pergunta: a variante ficava aberta debaixo dele e
        engolia o resto da pagina -- a partida 131 do *Playing the Stonewall
        Dutch* saia com um lance na linha principal.

        A pagina e a que o livro imprime: o lance da linha, a alternativa num
        paragrafo proprio, e o titulo da secao num meio-lance que a alternativa
        ja passou. Nos quatro livros 30 grupos fecham variante assim, todos no
        *Stonewall*. Sem a volta a linha, o grupo inteiro (e o `8.gxf4` depois
        dele) cai dentro de `( 7.Nc3 ... )`.
        """
        page = "7.Bf4\n7.Nc3 gives Black nothing better than 7...c6 8.e3\nA) 7...Bxf4 8.gxf4\nB) 7...Be7 8.Nc3"

        report = convert_book_text(page)

        self.assertEqual(
            "7.Bf4 ( 7.Nc3 {gives Black nothing better than} 7...c6 8.e3 ) {A)} 7...Bxf4 ( {B)} 7...Be7 8.Nc3 ) 8.gxf4",
            report.text,
        )
        self.assertEqual(0, report.stats["side_notes"])

    def test_a_label_group_continues_the_alternative_it_belongs_to(self):
        """E o grupo **nao** retoma a linha de fora, porque ele e a arvore do lance acima dele.

        `A)`, `B)`, `C)` sao as alternativas do lance que o livro imprimiu logo
        acima, e esse lance e justamente o da retomada. Lido como volta a linha
        principal, a pagina do *Najdorf Bg5* perdia a arvore de `7...h6` inteira
        (corpus `najdorf_bg5_7qd2`).
        """
        page = "7...Be7\n7...h6\nA) 8.Be3 Ng4 9.0-0-0\nB) 8.Bh4? Nxe4\n8.0-0-0"

        report = convert_book_text(page)

        self.assertEqual("7...Be7 ( 7...h6 {A)} 8.Be3 ( {B)} 8.Bh4? Nxe4 ) Ng4 9.0-0-0 ) 8.0-0-0", report.text)

    def test_the_side_note_above_the_label_becomes_the_variation_of_the_label(self):
        """O livro imprime a alternativa **antes** do titulo de que ela e alternativa.

        Na pagina 107 do *Playing the Stonewall Dutch* vem primeiro `5.Nh3 is an
        important option ...` e so depois o titulo da secao, `A) 5.Bf4!?`: os
        dois sao o quinto lance das brancas, e lidos em sequencia davam dois
        quintos lances numa linha. O rotulo `A)` e a linha que continua (R-803),
        entao quem vira variante e a nota de cima.
        """
        page = "5.Nh3 is an important option, covered in Chapter 6.\nA) 5.Bf4!?\n5...Be7 6.Nc3"

        report = convert_book_text(page)

        self.assertEqual(
            "{A)} 5.Bf4!? ( 5.Nh3 {is an important option, covered in Chapter 6.} ) 5...Be7 6.Nc3", report.text
        )
        self.assertEqual(1, report.stats["side_notes"])
        self.assertTrue(report.notes)

    def test_an_external_reader_gets_the_label_as_the_line_and_the_note_as_the_variation(self):
        """A conta que importa esta no leitor: `5.Bf4!?` e a linha, `5.Nh3` a alternativa dela."""
        page = "5.Nh3 is an important option, covered in Chapter 6.\nA) 5.Bf4!?\n5...Be7 6.Nc3"

        report = convert_book_text(page)

        position = '[SetUp "1"]\n[FEN "rnbqkb1r/ppp3pp/4pn2/3p1p2/2PP4/6P1/PP2PPBP/RNBQK1NR w KQkq - 0 5"]'
        game = chess.pgn.read_game(io.StringIO(f"{position}\n\n{report.text} *"))
        self.assertEqual([], game.errors)
        self.assertEqual(["Bf4", "Be7", "Nc3"], [node.san() for node in game.mainline()])
        self.assertEqual(["Nh3"], [game.variations[1].san()])

    def test_the_side_note_takes_the_whole_continuation_the_book_gave_it(self):
        """A nota lateral entra inteira, com a continuacao que o livro escreveu nela.

        Na pagina 359 do *Stonewall* a nota e uma partida citada que vai do
        lance 9 ao 10, e era ela que estava na linha principal: so esse caso
        tira 13 meios-lances de lugar errado (`10.Bf4 ... 16.b4`, Gurevich -
        Ulybin). Cortada na cabeca, a continuacao ficaria pendurada no lance do
        rotulo.
        """
        page = "9.Bf4 Bb7 10.Rac1 Nd7 left the pawn weak in Gurevich - Ulybin.\nA) 9.b3 Bb7 10.Bb2\nB) 9.cxd5"

        report = convert_book_text(page)

        self.assertEqual(
            "{A)} 9.b3 ( 9.Bf4 Bb7 10.Rac1 Nd7 {left the pawn weak in Gurevich - Ulybin.} ) ( {B)} 9.cxd5 ) Bb7 10.Bb2",
            report.text,
        )

    def test_a_paragraph_that_advances_the_line_is_not_a_side_note(self):
        """O paragrafo de cima so e nota lateral quando esta no **mesmo** meio-lance do rotulo.

        `4.Bg2 d5` seguido de `A) 5.Bf4!?` e a pagina comum, e nela o grupo
        continua a linha: 14 dos 139 grupos dos quatro livros. Virado variante,
        o livro perderia o lance que ele acabou de jogar.
        """
        report = convert_book_text("4.Bg2 d5\nA) 5.Bf4!? 5...Be7\nB) 5.Nf3 5...c6")

        self.assertEqual("4.Bg2 d5 {A)} 5.Bf4!? ( {B)} 5.Nf3 5...c6 ) 5...Be7", report.text)
        self.assertEqual(0, report.stats["side_notes"])

    def test_the_move_inside_a_paragraph_that_started_earlier_is_not_a_side_note(self):
        """Quem diz qual lance e a linha e a frase do livro, e ela fica no paragrafo que a abriu.

        `8...Be7 9.Nd2 is the big main line.` comeca no lance 8 das pretas: o
        `9.Nd2` esta no meio da frase, e a frase chama **ele** de linha
        principal. Tirar o paragrafo inteiro da linha contrariaria a pagina, e e
        por isso que a nota lateral e a corrida de paragrafos que **comecam** no
        meio-lance do rotulo. Dos 14 grupos dos quatro livros que tem o lance do
        rotulo na linha, 6 sao deste tipo e ficam como estao -- o segundo nono
        lance na linha e o que sobra em aberto.
        """
        report = convert_book_text("8...Be7 9.Nd2 is the big main line.\nA) 9.Nc3\nB) 9.Qc2")

        self.assertEqual("8...Be7 9.Nd2 {is the big main line.} {A)} 9.Nc3 ( {B)} 9.Qc2 )", report.text)
        self.assertEqual(0, report.stats["side_notes"])

    def test_a_paragraph_with_a_parenthesis_it_did_not_open_does_not_become_a_side_note(self):
        """A nota lateral tem de caber dentro de `( )`, e a metade de baixo da variante partida nao cabe.

        A coluna impressa parte a variante: o `(` fica na pagina de cima e o
        paragrafo de baixo comeca no `)`, que `_wrap_prose` deixa passar cru de
        proposito. Posto dentro da variante nova, aquele `)` a fecharia na
        cabeca -- `3.Bg5 ( ) 3.Bf4 Bd6`, variante vazia e os lances de volta na
        linha.
        """
        page = "2...Nf6\n) 3.Bf4 Bd6\nA1) 3.Bg5 3...Be7"

        report = convert_book_text(page)

        self.assertEqual("2...Nf6 {)} 3.Bf4 Bd6 {A1)} 3.Bg5 3...Be7", report.text)
        self.assertEqual(0, report.stats["side_notes"])

    def test_the_result_ends_the_game_outside_the_variation_the_numbering_opened(self):
        """O resultado e o **termino** da partida, e em PGN o termino vem depois
        de toda variante fechada. A regra 6 abre variante pela numeracao, e o
        `1-0` da ultima linha da pagina caia dentro dela: o parser nao le
        resultado de variante como resultado da partida, e o livro exportava
        `[Result "*"]` com o `1-0` escrito no texto."""
        report = convert_book_text("8.O-O-O Nbd7 9.f4 b5\n6...e6 7.f3 Be7 1-0")
        self.assertEqual("8.O-O-O Nbd7 9.f4 b5 ( 6...e6 7.f3 Be7 ) 1-0", report.text)
        self.assertEqual("1-0", parse(split_games(report.text)[0].body).result)

    def test_a_move_number_inside_a_comment_does_not_count(self):
        """Se contasse, "Placing the queen on d2 in the 6.Bg5 Najdorf" abriria
        uma variante no lance 6 -- e o paragrafo e prosa da primeira palavra."""
        report = convert_book_text("7.Qd2\nPlacing the queen on d2 in the 6.Bg5 Najdorf is less good here.")
        self.assertEqual(0, report.stats["regressions"])
        self.assertNotIn("(", report.text)


class ReferenceNumberTests(unittest.TestCase):
    """`Chapter 6.` e `Final 9.`: o numero e da referencia impressa, nao do lance.

    O livro remete ao capitulo, ao final ou a partida pelo numero, e o ponto que
    fecha a frase cola nele a forma de um numero de lance (`Chapter 6.`). Lido
    como lance, ele chega ao movetext **atras** do numero corrente, e o parser le
    numero para tras como citacao: a citacao vai dali ate a partida retomar, e o
    que ela colhe sai da linha -- 57 lances num trecho do *100 Finais* em que o
    tabuleiro ja estava dessincronizado, 29 no *Stonewall*.

    A guarda e a `NOT_A_MOVE_NUMBER_BEFORE` do normalizador, a mesma que
    `DiagramNumberTests` ja exercita pelo numero **sem** ponto: o conversor nunca a
    perguntava pelo numero solto **com** ponto, que e justamente a forma que a
    pagina imprime.
    """

    def test_the_number_after_a_chapter_word_stays_in_the_prose(self):
        page = "7.Qd2 Be7 This is the position from Chapter 6. 8.O-O-O Nbd7"

        report = convert_book_text(page)

        self.assertEqual("7.Qd2 Be7 {This is the position from Chapter 6.} 8.O-O-O Nbd7", report.text)
        self.assertEqual(0, report.stats["regressions"])

    def test_the_reference_number_does_not_open_a_citation_in_the_parser(self):
        """O dano se mede no parser: `Final 2.` atras do quarto lance era numero para tras, e numero para tras e citacao.

        A citacao vai do numero ate a partida retomar, e o que ela colhe sai da
        linha. Aqui a pagina retoma logo (`5.O-O`) e nenhum lance se perde; nos
        livros, com o tabuleiro dessincronizado, ela chegou a engolir 57.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 For the rest see Final 2. 5.O-O Be7 6.Re1 b5"

        ast = parse(convert_book_text(page).text)

        self.assertEqual([], [issue.code for issue in ast.issues if issue.code == CITATION_COLLECTED])
        self.assertEqual(12, len(ast.moves))

    def test_the_number_after_a_move_word_stays_in_the_prose(self):
        """`apos o lance 3.` remete a um lance ja jogado; a palavra "lance" nao traz lance nenhum atras dela.

        Sao 18 numeros assim nos quatro livros da auditoria -- "apos o lance
        9.", "no lance 33.", "won on move 88." --, e nenhum e numero de lance.
        """
        page = "7.Qd2 Be7 Alcancamos a posicao apos o lance 3. 8.O-O-O Nbd7"

        report = convert_book_text(page)

        self.assertEqual("7.Qd2 Be7 {Alcancamos a posicao apos o lance 3.} 8.O-O-O Nbd7", report.text)
        self.assertEqual(0, report.stats["regressions"])

    def test_the_number_after_the_english_move_word_does_not_open_a_citation(self):
        """A mesma palavra em ingles, do *Stonewall* ("won on move 88."), e o dano medido no parser.

        O numero que a prosa cita e para tras do lance corrente, e numero para
        tras o parser le como citacao -- dali ate a partida retomar.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 Black had won a pawn on move 2. 5.O-O Be7 6.Re1 b5"

        ast = parse(convert_book_text(page).text)

        self.assertEqual([], [issue.code for issue in ast.issues if issue.code == CITATION_COLLECTED])
        self.assertEqual(12, len(ast.moves))

    def test_a_sentence_that_ends_in_a_reference_word_keeps_the_next_move_number(self):
        """`final` fecha a frase e o lance comeca a proxima: o ponto esta entre os dois, nao entre lance e numero.

        E o contra-exemplo que mantem a guarda estreita. "para a teoria desse
        final. 1...Kd7 2.Bc6" e a pagina do *100 Finais*, e ali o `1...` e lance.
        """
        page = "Isto e importante para a teoria desse final. 1...Kd7 2.Bc6"

        report = convert_book_text(page)

        self.assertEqual("{Isto e importante para a teoria desse final.} 1...Kd7 2.Bc6", report.text)

    def test_the_move_the_sentence_names_at_the_head_of_a_paragraph_is_a_citation(self):
        """`O lance 3.Bc4 seria passivo.` abrindo paragrafo: o lance e assunto, e a linha nao o joga.

        As outras duas portas da regra de citacao nao alcancam esta pagina: a
        linha nao comecou neste nivel -- o livro quebrou o paragrafo antes dela
        -- e `O lance` sao duas palavras, menos que o conector de
        `_opened_by_prose`. Sao 37 lances assim chegando ao movetext nos quatro
        livros, 22 deles legais e portanto jogados sem alerta nenhum.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.d4\nO lance 3...Bc4 seria passivo.\n3...exd4 4.Nxd4"

        report = convert_book_text(page)

        self.assertIn("{O lance 3...Bc4 seria passivo.}", report.text)

    def test_the_named_move_is_not_played_in_the_parser(self):
        """O dano se mede no parser: citado como lance, o lance nomeado era legal e entrava calado.

        Legal na posicao, ele nao dava alerta nenhum: a partida seguia com o
        lance citado **e** com o lance seguinte do livro, um meio-lance adiante.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.d4\nO lance 3...Bc4 seria passivo.\n3...exd4 4.Nxd4"

        ast = parse(convert_book_text(page).text)

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Nxd4"], [move.san for move in ast.moves])

    def test_the_example_word_keeps_the_line_it_announces(self):
        """`Por exemplo 3.Bc4 Bc5` anuncia uma linha a jogar, e e o contra-exemplo que mantem a regra estreita.

        So o substantivo que nomeia **um lance** conta. O resto da tabela nomeia
        o que nao e lance (`diagrama 12`, `on page 140.`) e nem chega aqui, e sao
        6 casos de `exemplo` nos quatro livros, todos linha a jogar.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.d4\nPor exemplo 3...Bc4 seria passivo.\n3...exd4 4.Nxd4"

        report = convert_book_text(page)

        self.assertIn("{Por exemplo} 3...Bc4", report.text)

    def test_the_move_of_a_position_caption_is_a_citation(self):
        """`Posição após 4.Ba4` nomeia o lance que o diagrama ja mostra jogado: ele vai a legenda.

        A prosa de cima ja jogou `4.Ba4`. Como lance, o da legenda repetia o numero e abria uma
        variante falsa (`regressions_to_variations`), e a continuacao do livro ia junto para dentro
        dela. Fica so a cabeca: `4...Nf6` e o primeiro lance que o livro joga dali.
        """
        page = (
            "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\nAs pretas resistem,\nporém após 4.Ba4 sua situação\nfica difícil.\n"
            "Diagrama 2 – Posição após 4.Ba4\nA defesa natural: 4...Nf6\n5.O-O Be7"
        )

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertIn("{Diagrama 2 - Posição após 4.Ba4} {A defesa natural:} 4...Nf6 5.O-O Be7", report.text)
        self.assertNotIn("(", report.text)

    def test_the_line_goes_on_from_the_move_of_the_caption(self):
        """Na mesma linha da legenda, `4...Nf6!` e o primeiro lance da partida, nao outra citacao.

        Depois da legenda a frase de cima tem mais de tres palavras, e a regra geral leria o lance
        seguinte como assunto dela (`_opened_by_prose`). E a linha continuando do lance nomeado
        que diz que `4...Nf6` e o meio-lance seguinte.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\nDiagrama 2 – Posição após 4.Ba4 4...Nf6! E por ora o cavalo\nfica bem. 5.O-O Be7"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        # O `4.Ba4` so esta na legenda, e a linha precisa dele: sai do comentario (Fase 109).
        self.assertIn("{Diagrama 2 - Posição após} 4.Ba4 4...Nf6!", report.text)

    def test_the_english_position_caption_too(self):
        page = "1.d4 d5 2.c4 e6\nWhite now continues 3.Nc3 with pressure.\nPosition after 3.Nc3\nThe usual reply is 3...Nf6 4.Bg5"

        report = convert_book_text(page)

        self.assertIn("{Position after 3.Nc3} {The usual reply is} 3...Nf6 4.Bg5", report.text)
        self.assertNotIn("(", report.text)

    def test_a_position_caption_split_by_the_column(self):
        """A coluna estreita parte a legenda, e o lance dela abria a linha de baixo como lance."""
        head = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\nAs pretas resistem,\nporém após 4.Ba4 sua situação\nfica difícil.\n"
        for caption in ("Posição após\n4.Ba4", "Posição\napós 4.Ba4", "Posição \napós \n4.Ba4"):
            with self.subTest(caption=caption):
                report = convert_book_text(
                    f"{head}Diagrama 2 – {caption}\nA defesa natural: 4...Nf6\n5.O-O Be7",
                    BookImportOptions(locale="pt"),
                )

                self.assertIn("{Diagrama 2 - Posição após 4.Ba4} {A defesa natural:} 4...Nf6", report.text)

    def test_a_position_caption_with_depois_de(self):
        head = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\nAs pretas resistem,\nporém após 4.Ba4 sua situação\nfica difícil.\n"
        for caption in ("depois de 4.Ba4", "depois\nde 4.Ba4", "depois de\n4.Ba4"):
            with self.subTest(caption=caption):
                report = convert_book_text(
                    f"{head}Diagrama 2 – Posição {caption}\nA defesa natural: 4...Nf6\n5.O-O Be7",
                    BookImportOptions(locale="pt"),
                )

                self.assertIn("{Diagrama 2 - Posição depois de 4.Ba4} {A defesa natural:} 4...Nf6", report.text)

    def test_a_caption_move_without_number_stays_a_move(self):
        """Sem o numero nao ha como dizer de que lance a legenda fala, e a linha fica como esta."""
        report = convert_book_text("1.e4 e5 2.Nf3\nPosição após Nc6 3.Bb5 a6", BookImportOptions(locale="pt"))

        self.assertIn("{Posição após} Nc6 3.Bb5 a6", report.text)

    def test_a_blank_line_ends_the_position_caption(self):
        """Linha em branco e outro paragrafo: o lance dela e o que se joga, e nao o da legenda."""
        page = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\nDiagrama 2 – Posição após\n\n4.Ba4 Nf6 5.O-O Be7"

        report = convert_book_text(page, BookImportOptions(locale="pt"))

        self.assertIn("4.Ba4 Nf6 5.O-O Be7", report.text)

    def test_a_position_after_in_the_running_prose_keeps_its_line(self):
        """`a quiet position after 4.Bg5 Be7` na prosa corrida e a linha seguindo, nao legenda."""
        page = "1.d4 d5 2.c4 e6 3.Nc3 Nf6\nThis leads to a quiet position after 4.Bg5 Be7 5.e3 O-O 6.Nf3"

        report = convert_book_text(page)

        self.assertIn("{This leads to a quiet position after} 4.Bg5 Be7 5.e3", report.text)

    def test_the_diagram_game_starts_after_the_caption_move(self):
        """O dano se mede no parser: a partida do diagrama nao joga de novo o lance da legenda.

        A posicao e a de depois de `4.Ba4`, com a vez lida errada (`default`): o primeiro lance
        do livro, `4...Nf6`, vira a vez (Fase 44), e a linha inteira joga.
        """
        block = diagram_block(
            {
                "diagram": "0",
                "fen": "r1bqkbnr/1ppp1ppp/p1n5/4p3/B3P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1",
                "pdf": "Livro.pdf",
                "page": 7,
                "confidence": 0.99,
                "side_to_move": "w",
                "side_source": "default",
                "problems": [],
            }
        )
        # A linha de cima parou em `3...a6`: o `4.Ba4` da legenda e o meio-lance seguinte dela.
        page = (
            f"1.e4 e5 2.Nf3 Nc6 3.Bb5 a6\n{block}Diagrama 2 – Posição após 4.Ba4\nA defesa natural: 4...Nf6\n5.O-O Be7"
        )

        segments = split_games(convert_book_text(page, BookImportOptions(locale="pt")).text)
        segment = next(segment for segment in segments if "FEN" in segment.headers)
        ast = TolerantParser(locale="pt").parse(
            PGNTokenizer().tokenize(segment.body),
            start_fen=segment.headers["FEN"],
            start_side_guessed=True,
            start_fen_from_diagram=True,
        )

        self.assertEqual(["Nf6", "O-O", "Be7"], [move.san for move in ast.moves])
        self.assertTrue(all(move.is_valid for move in ast.moves))

    def test_the_line_the_sentence_names_keeps_its_moves(self):
        """`o lance 4.Bc4 e fraco devido a 4...Nf6 5.d3` cita uma **linha**, e o limite de corrida a protege.

        Tirar dela so a cabeca deixava `4...Nf6 5.d3` na linha de fora, onde
        nenhum dos dois e legal: a partida 90 do *Meu Sistema* perdia 5 lances
        assim. O numero repetido e o que abre variante para a corrida inteira.
        """
        page = "1.e4 e5 2.Nf3 Nc6 3.d4 exd4\nO lance 4.Bc4 e fraco devido a 4...Nf6 5.d3 d5\n4.Nxd4 Bc5"

        report = convert_book_text(page)

        self.assertIn("{O lance} 4.Bc4", report.text)
        self.assertIn("4...Nf6 5.d3 d5", report.text)


class OutlineTests(unittest.TestCase):
    def setUp(self):
        self.ast = parse(
            "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Bg5 e6 7.Qd2 ( 7.Be2 Be7 8.0-0 ) "
            "7...Be7 ( 7...h6 8.Be3 ( 8.Bh4 Nxe4 ) ( 8.Bxf6 Qxf6 9.0-0-0 Nc6 10.Nb3 ( 10.Nxc6 bxc6 ) 10...b5 ) "
            "8...Ng4 ) 8.0-0-0"
        )
        self.lines = flatten_outline(build_outline(self.ast))

    def test_the_labels_follow_the_convention_of_the_book(self):
        """O livro chama de `A)` a linha que continua, entao a primeira
        variante e `B)` -- deslocada de um, para casar com a pagina impressa."""
        self.assertEqual(
            ["", "B", "C", "C2", "C3", "C3.2"],
            [line.label for line in self.lines],
        )

    def test_two_branch_points_on_one_line_never_share_a_label(self):
        labels = [line.label for line in self.lines]
        self.assertEqual(len(labels), len(set(labels)))

    def test_the_depth_is_the_nesting_depth(self):
        self.assertEqual([0, 1, 1, 2, 2, 3], [line.depth for line in self.lines])

    def test_each_line_knows_where_it_branches_from(self):
        by_label = {line.label: line for line in self.lines}
        self.assertEqual("7. Qd2", by_label["C"].anchor)
        self.assertEqual("7... h6", by_label["C2"].anchor)

    def test_the_span_points_at_the_first_move_of_the_line(self):
        raw = (
            "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Bg5 e6 7.Qd2 ( 7.Be2 Be7 8.0-0 ) "
            "7...Be7 ( 7...h6 8.Be3 ( 8.Bh4 Nxe4 ) ( 8.Bxf6 Qxf6 9.0-0-0 Nc6 10.Nb3 ( 10.Nxc6 bxc6 ) 10...b5 ) "
            "8...Ng4 ) 8.0-0-0"
        )
        line = next(item for item in self.lines if item.label == "B")
        self.assertTrue(raw[line.start_index :].startswith("7.Be2"))

    def test_the_text_rendering_is_indented_by_depth(self):
        rendered = render_outline_text(build_outline(self.ast)).splitlines()
        self.assertTrue(rendered[0].startswith("Linha principal"))
        self.assertTrue(rendered[1].startswith("    B)"))
        self.assertTrue(rendered[-1].startswith("            C3.2)"))


class RealBookPageTests(unittest.TestCase):
    """A pagina inteira, conferida contra o PGN que o livro distribui."""

    PAGE = "\n".join(
        [
            "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Bg5 e6",
            "Position after: 6...e6",
            "7.Qd2",
            "7...Be7",
            "7...h6",
            "A) 8.Be3 Ng4 [8...b5 9.f3 transposes to the 6.Be3 e6 variation.] 9.0-0-0 Nxe3 10.Qxe3 Nc6",
            "B) 8.Bh4? falls into an elementary trap: 8...Nxe4!µ",
            "C) 8.Bxf6 Qxf6 9.0-0-0 Nc6",
            "9",
            "C1) 10.Nb3?! This has been the most popular move. 10...b5 11.f4 Qd8",
            "C2) 10.Nxc6 bxc6 11.f4 Qd8 12.Bc4 Be7=",
        ]
    )

    def test_the_page_produces_the_structure_the_book_publishes(self):
        converted = convert_book_text(self.PAGE).text
        produced = chess.pgn.read_game(io.StringIO(movetext(converted)))
        official = chess.pgn.read_game(
            io.StringIO(
                "1.e4 c5 2.Nf3 d6 3.d4 cxd4 4.Nxd4 Nf6 5.Nc3 a6 6.Bg5 e6 7.Qd2 7...Be7 "
                "( 7...h6 8.Be3 ( 8.Bh4 $2 8...Nxe4 $1 $17 ) "
                "( 8.Bxf6 Qxf6 9.0-0-0 Nc6 10.Nb3 $6 ( 10.Nxc6 bxc6 11.f4 Qd8 12.Bc4 Be7 $10 ) 10...b5 11.f4 Qd8 ) "
                "8...Ng4 ( 8...b5 9.f3 ) 9.0-0-0 Nxe3 10.Qxe3 Nc6 ) *"
            )
        )

        self.assertEqual(
            [move.uci() for move in official.mainline_moves()],
            [move.uci() for move in produced.mainline_moves()],
        )
        self.assertEqual(self._nodes(official), self._nodes(produced))
        self.assertEqual(self._walk(official), self._walk(produced))

    def test_the_commentary_of_the_page_reaches_the_pgn(self):
        rendered = movetext(convert_book_text(self.PAGE).text)
        self.assertIn("{falls into an elementary trap:}", rendered)
        self.assertIn("{This has been the most popular move.}", rendered)

    @staticmethod
    def _nodes(game) -> int:
        total, stack = 0, list(game.variations)
        while stack:
            node = stack.pop()
            total += 1
            stack.extend(node.variations)
        return total

    @staticmethod
    def _walk(game) -> list[tuple[str, tuple[int, ...]]]:
        found: list[tuple[str, tuple[int, ...]]] = []

        def visit(node):
            for child in node.variations:
                found.append((child.move.uci(), tuple(sorted(child.nags))))
                visit(child)

        visit(game)
        return sorted(found)


class LoneReplyTests(unittest.TestCase):
    """A resposta das pretas que a coluna estreita deixa sozinha na linha (`_rejoin_lone_replies`)."""

    def convert(self, page: str) -> str:
        return convert_book_text(page, BookImportOptions(locale="pt")).text

    def test_the_reply_alone_on_its_line_stays_a_move(self):
        text = self.convert("As brancas jogaram 10.Qh5+ g6\n11.Bxg6+\nhxg6\n12.Qxg6+\nKe7\nE ganharam.\n")

        self.assertIn("11.Bxg6+ hxg6 12.Qxg6+ Ke7", text)
        self.assertNotIn("{hxg6}", text)

    def test_the_line_reads_whole_in_the_parser(self):
        """O dano se mede no parser: sem a resposta, o lance seguinte das brancas cai."""
        text = self.convert("1.e4 e5 2.Nf3 Nc6\n3.Bb5\na6\n4.Ba4\nNf6\n5.O-O Be7\n")

        ast = TolerantParser(locale="pt").parse(PGNTokenizer().tokenize(text))

        self.assertEqual(10, len(ast.moves))
        self.assertTrue(all(move.is_valid for move in ast.moves))

    def test_a_lone_word_that_is_no_move_stays_prose(self):
        text = self.convert("11.Bxg6+\nbrancas\n12.Qxg6+ Ke7\n")

        self.assertIn("{brancas}", text)

    def test_a_lone_move_after_prose_stays_where_the_rule_of_neighbours_puts_it(self):
        """Sem o lance das brancas logo acima, a linha sozinha nao e resposta de ninguem."""
        text = self.convert("Os peões avançam rápido\nhxg6\nE o rei foge.\n")

        self.assertIn("{hxg6}", text)

    def test_only_a_lone_move_is_rejoined(self):
        """A linha de baixo que nao e so um lance -- aqui o titulo da partida seguinte -- fica onde esta."""
        text = self.convert("1.e4 e5 2.Nf3 Nc6 3.Bb5\n=== Partida 2 ===\n1.d4 d5\n")

        self.assertEqual(2, len(split_games(text)))

    def test_a_lone_move_after_a_black_move_is_not_rejoined(self):
        text = self.convert("11...Kh8\nRf1\nE o rei foge.\n")

        self.assertIn("{Rf1}", text)


class DaggerCheckTests(unittest.TestCase):
    """O xeque que a fonte do livro imprime como cruz (`_DAGGER_CHECK_RE`, em `_repair_glyphs`)."""

    def convert(self, page: str) -> str:
        return convert_book_text(page, BookImportOptions(locale="en")).text

    def test_two_checks_in_a_row_stay_moves(self):
        """Duas cruzes seguidas faziam da resposta e do lance do meio uma citacao entre chaves."""
        text = self.convert("The king runs: 7.Nd5† Kd6 8.Nc4† Kc6 and Black is lost.\n")

        self.assertIn("7.Nd5+ Kd6 8.Nc4+ Kc6", text)
        self.assertNotIn("†", text)

    def test_the_line_reads_whole_in_the_parser(self):
        text = self.convert("1.e4 e5 2.Nf3 Nc6 3.Bc4 Nd4 4.Nxe5 Qg5 5.Bxf7† Ke7 6.Nc3 Qxg2 7.Nd5† Kd6 8.Nc4† Kc6\n")

        ast = TolerantParser(locale="en").parse(PGNTokenizer().tokenize(text))

        self.assertEqual(16, len(ast.moves))
        self.assertTrue(all(move.is_valid for move in ast.moves))

    def test_castling_with_letters_or_zeros_takes_the_check(self):
        self.assertIn("4.O-O+ Nf6", self.convert("1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.O-O† Nf6\n"))
        self.assertIn("4.0-0+ Nf6", self.convert("1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.0-0† Nf6\n"))

    def test_the_promotion_takes_the_check(self):
        self.assertIn("2.b8=Q+ Kh7", self.convert("1.b7 Kg8 2.b8=Q† Kh7\n"))

    def test_the_footnote_mark_of_the_prose_stays(self):
        self.assertIn("{See the note† below.}", self.convert("See the note† below.\n"))


class GarbledMoveTests(unittest.TestCase):
    """O lance torto de peca (`Rte1`) e lance lido errado, e nao palavra de prosa.

    Ia para um comentario sem alerta nenhum: o lance sumia do PGN, e o alerta
    caia no lance seguinte, que passava a ocupar a vez dele (Fase 83, o agente
    de verdade). Na linha ele e o alerta que diz qual lance ler de novo.
    """

    def test_a_garbled_piece_move_stays_in_the_line(self):
        text = "5.O-O Be7 6.Rte1 b5 7.Bb3 d6"
        self.assertEqual(text, convert_book_text(text).text)

    def test_after_a_spaced_move_number_too(self):
        self.assertEqual("6. Rte1 b5", convert_book_text("6. Rte1 b5").text)

    def test_in_the_black_slot(self):
        text = "6.Re1 Bxx4 7.Rxe4 Qte2 8.d4"
        self.assertEqual(text, convert_book_text(text).text)

    def test_a_square_with_a_digit_too_many(self):
        text = "6.Re11 b5 7.e44 d6"
        self.assertEqual(text, convert_book_text(text).text)

    def test_the_alert_lands_on_the_garbled_move(self):
        game = parse(convert_book_text("5.O-O Be7 6.Rte1 b5 7.Bb3 d6").text)
        unread = [issue.raw_text for issue in game.issues if issue.code == "UNRECOGNIZED_MOVE"]
        self.assertIn("Rte1", unread)

    def test_alone_in_a_sentence_it_stays_prose(self):
        converted = convert_book_text("6.Re1 The Rte1 idea comes too late. 6...b5").text
        self.assertEqual("6.Re1 {The Rte1 idea comes too late.} 6...b5", converted)

    def test_a_label_or_a_section_number_is_not_a_move(self):
        converted = convert_book_text("8.a4 as in B12 above. 8...b5").text
        self.assertEqual("8.a4 {as in B12 above.} 8...b5", converted)

    def test_a_portuguese_word_stays_prose(self):
        converted = convert_book_text("8.a4 Cada lance conta. 8...b5", BookImportOptions(locale="pt")).text
        self.assertEqual("8.a4 {Cada lance conta.} 8...b5", converted)


class PageMarkWithTheBookNameTests(unittest.TestCase):
    """O nome do arquivo na marca nao e texto do livro: nao mede a coluna nem vira lance."""

    PAGE = (
        "The players have now reached a well known position in which White has to\n"
        "decide where the bishop belongs.\n"
        "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re1 b5 7.Bb3 d6 8.c3 O-O\n"
        "9.h3 Nb8 10.d4 Nbd7\n"
        "A short line.\n"
        "Another one.\n"
    )

    def test_the_name_does_not_change_the_conversion(self):
        plain = convert_book_text(f"{page_mark(7)}\n{self.PAGE}{page_mark(8)}\n11.c4 c6\n").text

        for name in ("x" * 120, "Volume 2 - 1. d4-d5 (2017)", "1.e4 c5 [Bg5]", "livro (a", "1) livro", "a] b"):
            with self.subTest(name=name):
                book = f"C:/livros/{name}.pdf"
                named = convert_book_text(f"{page_mark(7, book)}\n{self.PAGE}{page_mark(8, book)}\n11.c4 c6\n").text

                self.assertEqual(plain, named.replace(f"{name}.pdf - ", ""))

    def test_the_name_is_not_a_printed_line(self):
        full = "The players have now reached a well known position in which White has"
        for length in (10, 40, 150):
            with self.subTest(length=length):
                mark = page_mark(7, "x" * length + ".pdf")

                self.assertEqual([mark, f"{full} to decide."], join_wrapped_lines([mark, full, "to decide."]))


class ParagraphInOneLineTests(unittest.TestCase):
    """O parágrafo inteiro numa linha, com linha em branco entre eles: não é coluna em espaço duplo."""

    def test_the_move_below_a_long_paragraph_is_not_glued_to_it(self):
        long = "As brancas ocupam o centro e desenvolvem as peças " * 5
        # O parêntese que o livro não fechou é o que faria a linha de baixo continuar a de cima.
        paragraphs = ["1. e4 e5", f"{long}(Veja o capítulo 3.", "2. Nf3 Nc6", long + "com vantagem.", "3. Bb5 a6"]
        self.assertEqual(paragraphs, join_wrapped_lines("\n\n".join(paragraphs).split("\n")))

    def test_a_column_in_double_spacing_is_still_joined(self):
        column = ["As brancas ocupam o centro e desenvolvem as peças com muita pressa", "Rei e torre rocam cedo."]
        page = [column[0], "", column[1], "", column[0], "", column[1]]
        self.assertEqual([" ".join(column)] * 2, join_wrapped_lines(page))


if __name__ == "__main__":
    unittest.main()
