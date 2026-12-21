"""Diagrama em fonte de xadrez colado como texto (core/font_diagram.py).

Os textos aqui sao montados pelo proprio teste a partir de um tabuleiro do
python-chess, no formato que o livro digital copia: `!\"\"\"\"\"\"\"\"#`, oito linhas
`$...%`, `/(((((((()` e a linha "Analisar no Lichess".
"""

from __future__ import annotations

import io
import re
import unittest

import _isolation  # noqa: F401
import chess
import chess.pgn

from pgn_live_editor.core.font_diagram import (
    deduced_castling,
    find_font_diagrams,
    mask_font_diagrams,
    start_fen_from_placement,
)
from pgn_live_editor.core.issues import (
    DANGLING_NAG,
    DIAGRAM_CASTLING_DEDUCED,
    DIAGRAM_COLORS_SWAPPED,
    DIAGRAM_CONFIRMED,
    DIAGRAM_INVALID,
    DIAGRAM_MISMATCH,
    DIAGRAM_START,
    ORPHAN_VARIATION,
    UNBALANCED_PAREN,
)
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser, iter_moves
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.export_service import build_pgn
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

_WHITE = {"P": "p", "N": "n", "B": "b", "R": "r", "Q": "q", "K": "k"}
_BLACK = {"p": "o", "n": "m", "b": "v", "r": "t", "q": "w", "k": "l"}


def font_diagram(board: chess.BaseBoard, button: bool = True, swap_colors: bool = False) -> str:
    """O inverso do decodificador: o tabuleiro escrito na fonte de diagrama.

    `swap_colors` escreve cada casa com a cor da casa vizinha, que e o que sai
    de um bloco colado torto (ou de outra fonte de diagrama): as pecas sao as
    mesmas, as letras e que trocam de caixa.
    """
    rows = ['!""""""""#']
    for rank in range(7, -1, -1):
        cells = ""
        for file_index in range(8):
            light = (file_index + rank) % 2 == (0 if swap_colors else 1)
            piece = board.piece_at(chess.square(file_index, rank))
            if piece is None:
                cells += " " if light else "+"
                continue
            symbol = piece.symbol()
            letter = _WHITE[symbol] if piece.color == chess.WHITE else _BLACK[symbol]
            cells += letter if light else letter.upper()
        rows.append(f"${cells}%")
    rows.append("/(((((((()")
    if button:
        rows.append("Analisar no Lichess")
    return "\n".join(rows)


def board_after(sans: str, fen: str = chess.STARTING_FEN) -> chess.Board:
    board = chess.Board(fen)
    for san in sans.split():
        board.push_san(san)
    return board


def parse(text: str, start_fen: str = chess.STARTING_FEN):
    normalized = LiveTextNormalizer(locale="pt").normalize_with_mapping(text)
    return TolerantParser(locale="pt").parse(PGNTokenizer().tokenize(normalized), start_fen=start_fen)


def codes(ast) -> list[str]:
    return [issue.code for issue in ast.issues]


ENDGAME_FEN = "8/p5kp/1p1p2p1/2pP4/2P1b1P1/P1P4P/8/4KB2 b - - 0 42"


def endgame_text() -> str:
    """A pagina da partida 29: titulo, diagrama, comentario e os lances dali em diante."""
    return (
        "Partida 29\n\n"
        + font_diagram(chess.Board(ENDGAME_FEN))
        + "\n\n{Neste final de bispos as negras têm vantagem.}\n\n42. ... g5! 43. Kf2 Kf6 44. Ke3 Ke5"
    )


class DecodeTests(unittest.TestCase):
    def test_decodes_the_book_font(self):
        board = board_after("d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4 b5 e5 Nd5 a4 Be6")
        found = find_font_diagrams("Texto antes.\n\n" + font_diagram(board) + "\n\n8. axb5")

        self.assertEqual(1, len(found))
        self.assertEqual(board.board_fen(), found[0].placement)
        self.assertEqual((), found[0].color_mismatches)

    def test_block_includes_the_lichess_button_and_tolerates_no_button(self):
        text = font_diagram(chess.Board(), button=True)
        self.assertEqual(len(text), find_font_diagrams(text)[0].end)
        bare = font_diagram(chess.Board(), button=False)
        self.assertEqual(len(bare), find_font_diagrams(bare)[0].end)

    def test_masking_keeps_offsets_and_lines(self):
        text = "1. e4\n" + font_diagram(chess.Board()) + "\n1... e5"
        masked, diagrams = mask_font_diagrams(text, base_offset=100)

        self.assertEqual(len(text), len(masked))
        self.assertEqual(text.count("\n"), masked.count("\n"))
        self.assertNotIn("(", masked)
        self.assertEqual(100 + text.index("!"), diagrams[0].start)

    def test_ordinary_text_is_not_a_diagram(self):
        self.assertEqual([], find_font_diagrams('Ele disse "!" e (( saiu ))\n$abc%'))

    def test_the_block_is_found_with_windows_line_endings(self):
        """L-17: a pagina copiada no Windows chega em CRLF, e o bloco e o mesmo."""
        board = board_after("d4 d5 c4")
        text = ("1. d4 d5 2. c4\n\n" + font_diagram(board) + "\n\n2... e6").replace("\n", "\r\n")

        found = find_font_diagrams(text)

        self.assertEqual(1, len(found))
        self.assertEqual(board.board_fen(), found[0].placement)
        self.assertNotIn("(", mask_font_diagrams(text)[0])

    def test_castling_only_where_king_and_rook_are_home(self):
        fen = start_fen_from_placement("r3k3/8/8/8/8/8/8/4K2R", white_to_move=True, fullmove=20)
        self.assertEqual("r3k3/8/8/8/8/8/8/4K2R w Kq - 0 20", fen)

    def test_the_rights_are_deduced_from_the_origin_squares(self):
        """O que o aviso de roque deduzido le, na ordem da FEN."""
        self.assertEqual("KQkq", deduced_castling("r3k2r/8/8/8/8/8/8/R3K2R"))
        self.assertEqual("Kq", deduced_castling("r3k3/8/8/8/8/8/8/4K2R"))
        self.assertEqual("", deduced_castling(ENDGAME_FEN.split(" ")[0]))
        # Torre fora das casas de origem nao deduz direito nenhum, nem quando
        # ha outra torre da mesma cor na coluna certa.
        self.assertEqual("KQ", deduced_castling("4k3/8/8/8/8/8/8/R1R1K2R"))
        self.assertEqual("", deduced_castling("4k3/8/8/8/8/8/8/1R2K1R1"))


class StartPositionTests(unittest.TestCase):
    def test_diagram_before_first_move_is_the_start_position(self):
        ast = parse(endgame_text())

        self.assertEqual(ENDGAME_FEN, ast.start_fen)
        self.assertEqual(["g5", "Kf2", "Kf6", "Ke3", "Ke5"], [move.display_san for move in ast.moves])
        self.assertTrue(all(move.is_valid for move in ast.moves))
        self.assertIn(DIAGRAM_START, codes(ast))

    def test_diagram_glyphs_no_longer_raise_false_alerts(self):
        found = codes(parse(endgame_text()))
        for noise in (ORPHAN_VARIATION, UNBALANCED_PAREN, DANGLING_NAG):
            self.assertNotIn(noise, found)

    def test_white_to_move_from_the_number(self):
        board = chess.Board("1b6/p3k2p/1pn1p1p1/2p5/2P1KP2/1PN3P1/P2B3P/8 w - - 0 33")
        ast = parse(font_diagram(board) + "\n\n33. Nd1 Bd6 34. Nf2")
        self.assertEqual(board.fen(), ast.start_fen)
        self.assertEqual(3, len(ast.moves))

    def test_the_start_without_a_number_says_that_white_was_supposed(self):
        """A vez das brancas ai e suposicao: o aviso so a diz quando o livro nao imprimiu o numero."""
        board = chess.Board("1b6/p3k2p/1pn1p1p1/2p5/2P1KP2/1PN3P1/P2B3P/8 w - - 0 33")
        for moves, supposed in (("33. Nd1 Bd6", False), ("Nd1 Bd6", True)):
            with self.subTest(moves=moves):
                ast = parse(font_diagram(board) + f"\n\n{moves}")

                (start,) = [issue.message for issue in ast.issues if issue.code == DIAGRAM_START]
                self.assertEqual(supposed, "supondo brancas no lance 1" in start, start)

    def test_header_fen_wins_and_the_diagram_is_only_checked(self):
        board = chess.Board(ENDGAME_FEN)
        ast = parse(font_diagram(board) + "\n\n42. ... g5", start_fen=ENDGAME_FEN)
        self.assertIsNone(ast.start_fen)
        self.assertIn(DIAGRAM_CONFIRMED, codes(ast))

    def test_the_second_diagram_before_the_first_move_is_checked_not_the_start(self):
        """So o primeiro diz de onde a partida parte; o seguinte confere essa posicao."""
        other = board_after("e4 e5")
        ast = parse(font_diagram(chess.Board(ENDGAME_FEN)) + "\n\n" + font_diagram(other) + "\n\n42. ... g5")

        self.assertEqual(chess.Board(ENDGAME_FEN).board_fen(), chess.Board(ast.start_fen).board_fen())
        self.assertEqual([DIAGRAM_START, DIAGRAM_MISMATCH], [code for code in codes(ast) if code.startswith("DIAGRAM")])

    def test_a_fen_header_the_reader_refused_gives_way_to_the_diagram(self):
        """Com um `[FEN]` ilegivel a analise parte do diagrama, e o PGN leva uma posicao so."""
        text = '[FEN "isto não e um fen"]\n\n' + endgame_text()
        analysis = ParsePipeline(ParseConfig(locale="pt")).analyze_all(text)[0]

        self.assertEqual(ENDGAME_FEN, analysis.start_fen)
        self.assertEqual([ENDGAME_FEN], [value for tag, value in analysis.ast.headers if tag == "FEN"])
        pgn, report = build_pgn(analysis.ast, analysis.start_fen)
        self.assertTrue(report.ok, report.problems)
        self.assertEqual(1, pgn.count("[FEN "))

    def test_unplayable_diagram_keeps_the_start(self):
        ast = parse(font_diagram(chess.BaseBoard("8/8/8/8/8/8/8/4K3")) + "\n\n1. e4")
        self.assertIsNone(ast.start_fen)
        self.assertIn(DIAGRAM_INVALID, codes(ast))

    def test_unplayable_diagram_becomes_a_text_comment_and_not_the_mark(self):
        """`{[#]}` apontaria a posicao inicial, que nao e a do diagrama (Fase 39).

        O bloco nao vira posicao, entao o que ele mostrava vai para o PGN como
        comentario de texto: a posicao escrita por extenso, que e tudo o que o
        bloco carrega.
        """
        placement = "8/8/8/8/8/8/8/4K3"
        ast = parse(font_diagram(chess.BaseBoard(placement)) + "\n\n1. e4 e5")

        self.assertIn(DIAGRAM_INVALID, codes(ast))
        self.assertEqual([f"Diagrama não jogável: {placement}"], ast.moves[0].comments_before)

        pgn, report = build_pgn(ast)
        self.assertTrue(report.ok, report.problems)
        self.assertNotIn("[#]", pgn)
        self.assertIn(f"{{Diagrama não jogável: {placement}}}", pgn)

    def test_the_pgn_of_an_unplayable_diagram_is_read_back_by_python_chess(self):
        placement = "8/8/8/8/8/8/8/4K3"
        pgn, _report = build_pgn(parse(font_diagram(chess.BaseBoard(placement)) + "\n\n1. e4 e5 2. Nf3"))

        game = chess.pgn.read_game(io.StringIO(pgn))

        self.assertEqual([], [str(error) for error in game.errors])
        self.assertEqual("e2e4 e7e5 g1f3", " ".join(move.uci() for move in game.mainline_moves()))
        self.assertIn(placement, game.comment)

    def test_pipeline_exports_fen_and_setup(self):
        analysis = ParsePipeline(ParseConfig(locale="pt")).analyze_all(endgame_text())[0]

        self.assertEqual(ENDGAME_FEN, analysis.start_fen)
        pgn, report = build_pgn(analysis.ast, analysis.start_fen)
        self.assertTrue(report.ok, report.problems)
        self.assertIn(f'[FEN "{ENDGAME_FEN}"]', pgn)
        self.assertIn('[SetUp "1"]', pgn)
        self.assertLess(pgn.index("{[#]}"), pgn.index("42... g5"))


class SwappedColorTests(unittest.TestCase):
    """Casas claras/escuras trocadas: aviso, e a posicao lida fica como esta."""

    def test_swapped_colors_warn_and_point_at_the_block(self):
        block = font_diagram(chess.Board(ENDGAME_FEN), swap_colors=True)
        text = block + "\n\n42. ... g5 43. Kf2"

        ast = parse(text)

        (swapped,) = [issue for issue in ast.issues if issue.code == DIAGRAM_COLORS_SWAPPED]
        self.assertEqual("warning", swapped.severity)
        self.assertEqual((0, len(block)), (swapped.raw_start, swapped.raw_end))
        # A posicao continua a do diagrama, e os lances dali seguem validos.
        self.assertEqual(ENDGAME_FEN, ast.start_fen)
        self.assertEqual(["g5", "Kf2"], [move.display_san for move in ast.moves])
        self.assertIn(DIAGRAM_START, codes(ast))

    def test_a_block_with_the_right_colors_is_not_warned_about(self):
        self.assertNotIn(DIAGRAM_COLORS_SWAPPED, codes(parse(endgame_text())))

    def test_a_swapped_checkpoint_diagram_is_still_confirmed(self):
        board = board_after("e4 e5 Nf3 Nc6")
        ast = parse("1. e4 e5 2. Nf3 Nc6\n\n" + font_diagram(board, swap_colors=True) + "\n\n3. Bb5")

        self.assertIn(DIAGRAM_COLORS_SWAPPED, codes(ast))
        self.assertIn(DIAGRAM_CONFIRMED, codes(ast))


class CheckpointTests(unittest.TestCase):
    OPENING = "1. d4 d5 2. c4 c6 3. Nf3 Nf6 4. Nc3 dxc4 5. e4 b5 6. e5 Nd5"

    def test_diagram_matching_the_game_is_confirmed(self):
        board = board_after("d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4 b5 e5 Nd5")
        ast = parse(self.OPENING + "\n\n" + font_diagram(board) + "\n\n7. a4 Be6")

        confirmed = [issue for issue in ast.issues if issue.code == DIAGRAM_CONFIRMED]
        self.assertEqual(1, len(confirmed))
        self.assertIn("6...Nd5", confirmed[0].message)
        self.assertEqual(["[#]"], ast.moves[11].comments_after)
        self.assertEqual(14, len(ast.moves))

    def test_diagram_printed_before_its_moves_is_confirmed_ahead_and_the_mark_moves(self):
        board = board_after("d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4 b5 e5 Nd5 a4 Be6")
        ast = parse(self.OPENING + "\n\n" + font_diagram(board) + "\n\n{Texto.} 7. a4 Be6 8. axb5")

        confirmed = [issue for issue in ast.issues if issue.code == DIAGRAM_CONFIRMED]
        self.assertEqual(1, len(confirmed))
        self.assertIn("7...Be6", confirmed[0].message)
        self.assertNotIn("[#]", ast.moves[11].comments_after)
        self.assertEqual(["[#]"], ast.moves[13].comments_after)
        pgn, report = build_pgn(ast)
        self.assertTrue(report.ok, report.problems)
        self.assertIn("7. a4 Be6 {[#]} 8. axb5", pgn)

    def test_a_diagram_before_the_first_move_leaves_a_single_mark(self):
        """Partida de `[FEN]` com o diagrama impresso antes do primeiro lance: um `[#]` so.

        O `[#]` entrava nos comentarios de antes do primeiro lance, `add_move` os
        copiava para o lance e a marca saia so da lista antiga: eram duas.
        """
        start = board_after("e4").fen()
        ast = parse(font_diagram(board_after("e4 e5 Nf3")) + "\n\n1... e5 2. Nf3 Nc6", start_fen=start)

        self.assertIn(DIAGRAM_CONFIRMED, codes(ast))
        self.assertEqual([], ast.moves[0].comments_before)
        self.assertEqual(["[#]"], ast.moves[1].comments_after)
        marks = [c for m in ast.moves for c in (*m.comments_before, *m.comments_after) if c == "[#]"]
        self.assertEqual(1, len(marks))

    def test_diagram_that_never_matches_is_a_warning_with_the_squares(self):
        board = board_after("d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4 b5 e5 Nd5")
        board.remove_piece_at(chess.A7)
        ast = parse(self.OPENING + "\n\n" + font_diagram(board) + "\n\n7. a4 Be6")

        mismatch = [issue for issue in ast.issues if issue.code == DIAGRAM_MISMATCH]
        self.assertEqual(1, len(mismatch))
        self.assertIn("a7: diagrama vazia, partida peão preto", mismatch[0].message)
        self.assertIn("depois de 6...Nd5", mismatch[0].message)

    def test_prose_read_as_moves_shows_up_as_a_mismatch(self):
        board = board_after("e4 e5 Nf3 Nc6")
        # A prosa sem chaves com lance em descritiva entra na linha principal.
        text = "1. e4 e5 2. Nf3\n\nAqui 2. ... C3BR e possivel.\n\n2. ... Nc6\n\n" + font_diagram(board) + "\n\n3. Bb5"
        ast = parse(text)
        self.assertIn(DIAGRAM_MISMATCH, codes(ast))

    def test_a_citation_stops_at_the_diagram(self):
        board = board_after("e4 e5 Nf3 Nc6")
        text = "1. e4 e5 2. Nf3 Nc6 (Compare 1. d4 d5)\n\n" + font_diagram(board) + "\n\n3. Bb5 a6"
        ast = parse(text)

        self.assertIn(DIAGRAM_CONFIRMED, codes(ast))
        self.assertEqual(6, len(ast.moves))
        joined = " ".join(str(c) for move in iter_moves(ast.moves) for c in move.comments_after)
        self.assertNotRegex(joined, re.escape(board.board_fen()))


class TwoDiagramsInARowTests(unittest.TestCase):
    """Dois diagramas seguidos: cada um procura sozinho onde confere (Fase 42).

    O livro imprime o diagrama ao lado do lance que leva a ele, e a extracao da
    pagina junta os dois diagramas de uma pagina antes dos lances dos dois.
    Antes o segundo obrigava o primeiro a decidir na hora, sem olhar lance
    nenhum, e o primeiro saia como aviso mesmo conferindo um lance depois.
    """

    OPENING = "1. d4 d5 2. c4 c6 3. Nf3 Nf6 4. Nc3 dxc4 5. e4 b5 6. e5 Nd5"
    LINE = "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4 b5 e5 Nd5 a4 Be6 axb5 cxb5"
    TAIL = "\n\n7. a4 Be6 8. axb5 cxb5"

    def board_at(self, plies: int) -> chess.Board:
        return board_after(" ".join(self.LINE.split()[:plies]))

    def parse_blocks(self, *plies: int):
        blocks = "\n\n".join(font_diagram(self.board_at(count)) for count in plies)
        return parse(f"{self.OPENING}\n\n{blocks}{self.TAIL}")

    def marks(self, ast) -> dict[str, list[str]]:
        """Onde cada `[#]` ficou, por lance."""
        return {
            move.display_san: [str(comment) for comment in move.comments_after]
            for move in ast.moves
            if move.comments_after
        }

    def test_each_of_two_diagrams_in_a_row_finds_its_own_move(self):
        ast = self.parse_blocks(14, 15)

        self.assertEqual([DIAGRAM_CONFIRMED, DIAGRAM_CONFIRMED], [c for c in codes(ast) if c.startswith("DIAGRAM")])
        self.assertEqual({"Be6": ["[#]"], "axb5": ["[#]"]}, self.marks(ast))
        pgn, report = build_pgn(ast)
        self.assertTrue(report.ok, report.problems)
        self.assertIn("7. a4 Be6 {[#]} 8. axb5 {[#]} cxb5", pgn)

    def test_the_second_diagram_may_confirm_right_where_it_is(self):
        """O segundo confere a posicao de agora; o primeiro continua procurando."""
        ast = self.parse_blocks(14, 12)

        messages = [issue.message for issue in ast.issues if issue.code == DIAGRAM_CONFIRMED]
        self.assertEqual(2, len(messages))
        self.assertEqual([], [issue for issue in ast.issues if issue.code == DIAGRAM_MISMATCH])
        self.assertEqual({"Nd5": ["[#]"], "Be6": ["[#]"]}, self.marks(ast))

    def test_two_diagrams_of_the_same_position_land_on_the_same_move(self):
        ast = self.parse_blocks(14, 14)

        self.assertEqual([DIAGRAM_CONFIRMED, DIAGRAM_CONFIRMED], [c for c in codes(ast) if c.startswith("DIAGRAM")])
        self.assertEqual({"Be6": ["[#]", "[#]"]}, self.marks(ast))

    def test_three_in_a_row_each_land_on_their_own_move(self):
        """O que confere ja agora, o de um lance adiante e o de dois: um `[#]` em cada."""
        ast = self.parse_blocks(12, 14, 15)

        self.assertEqual([], [issue for issue in ast.issues if issue.code == DIAGRAM_MISMATCH])
        self.assertEqual({"Nd5": ["[#]"], "Be6": ["[#]"], "axb5": ["[#]"]}, self.marks(ast))

    def test_each_mark_leaves_from_its_own_place_in_the_comments(self):
        """Com prosa entre os blocos, quem confere tira o proprio `[#]`, nao o do vizinho.

        Os tres `[#]` entram na mesma lista, separados pela prosa. Tirar o
        primeiro desloca os de baixo, e sem corrigir esses indices o terceiro
        apagava o `[#]` do segundo -- que nunca confere e tem de ficar no lugar
        em que o livro o imprimiu.
        """
        never = self.board_at(14)
        never.remove_piece_at(chess.A7)
        text = (
            f"{self.OPENING}\n\n{font_diagram(self.board_at(14))}\n\n{{Primeira nota.}}\n\n"
            f"{font_diagram(never)}\n\n{{Segunda nota.}}\n\n{font_diagram(self.board_at(15))}{self.TAIL}"
        )

        ast = parse(text)

        self.assertEqual(["Primeira nota.", "[#]", "Segunda nota."], [str(c) for c in ast.moves[11].comments_after])
        self.assertEqual(
            {11: 3, 13: 1, 14: 1}, {i: len(m.comments_after) for i, m in enumerate(ast.moves) if m.comments_after}
        )

    def test_the_end_of_the_game_closes_every_diagram_that_waited(self):
        """Nenhum confere: um aviso para cada, com as casas de cada um."""
        wrong = self.board_at(14)
        wrong.remove_piece_at(chess.A7)
        other = self.board_at(14)
        other.remove_piece_at(chess.H7)
        text = f"{self.OPENING}\n\n{font_diagram(wrong)}\n\n{font_diagram(other)}{self.TAIL} 1-0"

        mismatches = [issue for issue in parse(text).issues if issue.code == DIAGRAM_MISMATCH]

        self.assertEqual(2, len(mismatches))
        self.assertIn("a7: diagrama vazia", mismatches[0].message)
        self.assertIn("h7: diagrama vazia", mismatches[1].message)

    def test_the_end_of_a_variation_closes_only_the_diagram_inside_it(self):
        """O diagrama da variante morre com ela; o da linha de fora segue procurando."""
        ahead = board_after("e4 e5 Nf3 Nc6")
        never = board_after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4")
        text = (
            "1. e4 e5 2. Nf3\n\n"
            + font_diagram(ahead)
            + "\n\n(2. Nc3 d6\n\n"
            + font_diagram(never)
            + "\n\n)\n\n2... Nc6 3. Bb5"
        )

        ast = parse(text)

        self.assertEqual([DIAGRAM_MISMATCH, DIAGRAM_CONFIRMED], [c for c in codes(ast) if c.startswith("DIAGRAM")])
        self.assertEqual(["[#]"], ast.moves[3].comments_after)


class DeducedCastlingTests(unittest.TestCase):
    """A partida que parte de um diagrama avisa que o roque foi deduzido (Fase 42).

    O bloco e uma posicao sem historia: nada nele diz se o rei ja andou. O
    programa continua deduzindo o roque das casas de origem, porque e o mais
    que se pode tirar da pagina, mas agora diz que deduziu e o que deduziu.
    """

    OPEN_BOARD = "r3k2r/pp3ppp/2n1b3/3p4/3P4/2N1B3/PP3PPP/R3K2R"

    def deduced(self, ast) -> list:
        return [issue for issue in ast.issues if issue.code == DIAGRAM_CASTLING_DEDUCED]

    def test_the_warning_names_every_right_it_deduced(self):
        ast = parse(font_diagram(chess.BaseBoard(self.OPEN_BOARD)) + "\n\n15. Bf4 Bf5")

        (warning,) = self.deduced(ast)
        self.assertEqual("warning", warning.severity)
        self.assertIn(
            "Roque deduzido do diagrama (KQkq): brancas do lado do rei, brancas do lado da dama, "
            "pretas do lado do rei, pretas do lado da dama.",
            warning.message,
        )
        self.assertIn("pode estar errado", warning.message)
        self.assertEqual("KQkq", ast.start_fen.split(" ")[2])

    def test_only_the_rights_that_were_deduced_are_named(self):
        ast = parse(font_diagram(chess.BaseBoard("r3k3/8/8/8/8/8/8/4K2R")) + "\n\n20. Rg1 Kd8")

        (warning,) = self.deduced(ast)
        self.assertIn("(Kq): brancas do lado do rei, pretas do lado da dama.", warning.message)
        self.assertEqual("Kq", ast.start_fen.split(" ")[2])

    def test_no_right_deduced_means_no_warning(self):
        """O final da partida 29 nao tem torre nas casas de origem: nada a avisar."""
        ast = parse(endgame_text())

        self.assertEqual([], self.deduced(ast))
        self.assertIn(DIAGRAM_START, codes(ast))

    def test_a_checkpoint_diagram_deduces_nothing(self):
        """So quem da a posicao inicial deduz roque; o do meio da partida confere."""
        ast = parse("1. e4 e5\n\n" + font_diagram(board_after("e4 e5")) + "\n\n2. Nf3")

        self.assertIn(DIAGRAM_CONFIRMED, codes(ast))
        self.assertEqual([], self.deduced(ast))

    def test_an_unplayable_diagram_deduces_nothing(self):
        """Sem posicao jogavel a partida nao parte do bloco, entao nao ha roque dele."""
        ast = parse(font_diagram(chess.BaseBoard("8/8/8/8/8/8/8/R3K2R")) + "\n\n1. e4")

        self.assertIn(DIAGRAM_INVALID, codes(ast))
        self.assertEqual([], self.deduced(ast))

    def test_the_second_diagram_before_the_first_move_deduces_nothing(self):
        """So o primeiro diz de onde a partida parte, e so ele deduz o roque."""
        text = font_diagram(chess.BaseBoard(self.OPEN_BOARD)) + "\n\n" + font_diagram(chess.Board()) + "\n\n15. Bf4"

        ast = parse(text)

        self.assertEqual(1, len(self.deduced(ast)))


if __name__ == "__main__":
    unittest.main()
