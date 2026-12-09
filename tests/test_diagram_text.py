"""O bloco que o editor escreveu para um diagrama acompanha a revisao do registro.

Antes a revisao (a fila, o lado decidido em lote, o duplo clique) mudava so o registro: o
texto, e com ele o PGN exportado, seguia com o FEN lido e a marca de revisao necessaria.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.diagram_text import diagram_comment, diagram_header_block, sync_reviewed_blocks
from pgn_live_editor.core.fen_tools import DIAGRAM_MARK
from pgn_live_editor.core.text_ops import apply_edits

# Lido com as brancas jogando por padrao; a pessoa decide que sao as pretas.
READ = {
    "pdf_path": "C:/livros/finais.pdf",
    "page": 12,
    "diagram": 0,
    "fen": "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1",
    "min_confidence": 0.9999,
    "review": "pending",
    "problems": [],
}
BLACK = {**READ, "fen": "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1", "review": "accepted"}


def full_pdf_text(*records) -> str:
    """O texto como o PDF inteiro o escreve: a pagina, o comentario e o cabecalho de cada diagrama."""
    blocks = []
    for record in records:
        blocks += [f"{{ PDF página {record['page']} }}", "Texto da página."]
        blocks += [diagram_comment(record, problems=False), diagram_header_block(record), ""]
    return "\n".join(blocks)


def synced(text: str, *changes) -> str:
    return apply_edits(text, sync_reviewed_blocks(text, changes).edits)


class GeneratedBlockTests(unittest.TestCase):
    def test_deciding_black_rewrites_the_fen_the_review_mark_and_the_comment(self):
        text = full_pdf_text(READ)

        result = synced(text, (READ, BLACK))

        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1"]', result)
        self.assertIn('[DiagramOCRReview "0"]', result)
        self.assertIn("{ Diagrama OCR 0: confiança 100.0% | origem: página 12 }", result)
        self.assertNotIn("revisão necessária", result)
        self.assertEqual(full_pdf_text(BLACK), result)

    def test_accepting_clears_the_marks_and_keeps_the_fen(self):
        text = full_pdf_text(READ)

        result = synced(text, (READ, {**READ, "review": "accepted"}))

        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1"]', result)
        self.assertIn('[DiagramOCRReview "0"]', result)
        self.assertNotIn("revisão necessária", result)

    def test_the_problem_list_of_a_page_reading_follows_the_review(self):
        illegal = {**READ, "fen": "8/8/5K2/4P3/8/8/8/8 w - - 0 1", "problems": ["rei preto ausente"]}
        text = "1. e4\n" + diagram_comment(illegal, problems=True) + "\n" + diagram_header_block(illegal) + "\n"

        result = synced(text, (illegal, BLACK))

        self.assertIn("{ Diagrama OCR 0: confiança 100.0% | problemas: nenhum | origem: página 12 }", result)
        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1"]', result)

    def test_a_page_reading_inserted_after_moves_on_the_same_line_follows(self):
        """A leitura de uma pagina insere no cursor: o comentario pode vir colado aos lances."""
        block = diagram_comment(READ, problems=True) + "\n" + diagram_header_block(READ) + "\n"
        text = "1. e4 e5 *" + block

        result = synced(text, (READ, BLACK))

        self.assertIn("1. e4 e5 *{ Diagrama OCR 0: confiança 100.0% | problemas: nenhum | origem: página 12 }", result)
        self.assertIn('[DiagramOCRReview "0"]', result)

    def test_a_blank_line_inside_the_header_does_not_hide_the_block(self):
        """Como no `game_splitter`: linha em branco entre tags nao parte o cabecalho."""
        text = full_pdf_text(READ).replace('[Result "*"]\n', '[Result "*"]\n\n')

        result = synced(text, (READ, BLACK))

        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1"]', result)
        self.assertNotIn("revisão necessária", result)

    def test_what_the_person_wrote_around_the_owned_fields_is_kept(self):
        """O caso de um projeto real: numero do exercicio e legenda nos cabecalhos, lances depois."""
        text = (
            full_pdf_text(READ)
            .replace('[White "?"]', '[White "10"]')
            .replace('[Black "?"]', '[Black "Theoretical position"]')
        )
        text = text.replace('[DiagramOCRReview "1"]\n', '[DiagramOCRReview "1"]\n\n1...Kd8 2.Kf7 *\n')

        result = synced(text, (READ, BLACK))

        self.assertIn('[White "10"]\n[Black "Theoretical position"]', result)
        self.assertIn('[DiagramOCRReview "0"]\n\n1...Kd8 2.Kf7 *\n', result)
        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1"]', result)

    def test_a_fen_already_put_in_the_block_counts_as_followed(self):
        """'Usar FEN na partida' com o cursor no proprio bloco ja trocou o FEN: falta o resto."""
        text = full_pdf_text(READ).replace(READ["fen"], BLACK["fen"])

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual([], sync.left_alone)
        self.assertEqual(full_pdf_text(BLACK), apply_edits(text, sync.edits))

    def test_running_it_again_changes_nothing(self):
        once = synced(full_pdf_text(READ), (READ, BLACK))

        sync = sync_reviewed_blocks(once, [(READ, BLACK)])

        self.assertEqual(([], []), (sync.edits, sync.left_alone))

    def test_a_change_the_text_does_not_show_needs_no_edit(self):
        """Aceito e comentado escrevem a mesma marca: o bloco nao tem o que mudar.

        Rejeitar e ignorar, que antes tambem escreviam `"0"`, passaram a dizer qual foi a
        decisao (`test_diagram_reject_ignore.py`).
        """
        accepted, commented = {**READ, "review": "accepted"}, {**READ, "review": "commented"}
        text = full_pdf_text(accepted)

        sync = sync_reviewed_blocks(text, [(accepted, commented)])

        self.assertEqual(([], []), (sync.edits, sync.left_alone))


class HandEditedBlockTests(unittest.TestCase):
    def test_a_fen_changed_by_hand_is_left_alone_and_reported(self):
        text = full_pdf_text(READ).replace(READ["fen"], "4k3/8/8/4P3/8/5K2/8/8 w - - 0 1")

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual([], sync.edits)
        self.assertEqual([BLACK], sync.left_alone)

    def test_a_review_mark_changed_by_hand_is_left_alone(self):
        text = full_pdf_text(READ).replace('[DiagramOCRReview "1"]', '[DiagramOCRReview "conferir"]')

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual(([], [BLACK]), (sync.edits, sync.left_alone))

    def test_a_comment_changed_by_hand_leaves_the_whole_block_alone(self):
        text = full_pdf_text(READ).replace("revisão necessária", "revisão necessária: rei em xeque?")

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual(([], [BLACK]), (sync.edits, sync.left_alone))

    def test_a_comment_moved_away_from_its_header_is_not_touched(self):
        """Lances entre o comentario e o cabecalho: so o cabecalho e dele com certeza."""
        comment = diagram_comment(READ, problems=False)
        text = full_pdf_text(READ).replace(comment + "\n", comment + "\n1. e4 e5 *\n\n")

        result = synced(text, (READ, BLACK))

        self.assertIn(comment + "\n1. e4 e5 *", result)
        self.assertIn('[FEN "4k3/8/5K2/4P3/8/8/8/8 b - - 0 1"]', result)
        self.assertIn('[DiagramOCRReview "0"]', result)


class AnchorTests(unittest.TestCase):
    def test_only_the_reviewed_diagram_changes(self):
        neighbour = {**READ, "diagram": 1}
        other_book = {**READ, "pdf_path": "C:/livros/aberturas.pdf"}
        text = full_pdf_text(other_book, READ, neighbour)

        result = synced(text, (READ, BLACK))

        self.assertEqual(full_pdf_text(other_book, BLACK, neighbour), result)

    def test_a_page_read_twice_has_both_copies_follow(self):
        text = full_pdf_text(READ, READ)

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual(2, sync.updated)
        self.assertEqual(full_pdf_text(BLACK, BLACK), apply_edits(text, sync.edits))

    def test_two_records_behind_the_same_header_are_left_alone(self):
        """O mesmo nome de PDF em pastas diferentes: o cabecalho nao diz de qual e o bloco."""
        twin = {**READ, "pdf_path": "D:/outra/finais.pdf"}
        text = full_pdf_text(READ)

        sync = sync_reviewed_blocks(text, [(READ, BLACK), (twin, {**twin, "review": "accepted"})])

        self.assertEqual([], sync.edits)
        self.assertEqual(1, len(sync.left_alone))

    def test_a_record_without_a_block_in_the_text_changes_nothing(self):
        sync = sync_reviewed_blocks("1. e4 e5 *", [(READ, BLACK)])

        self.assertEqual(([], [], []), (sync.edits, sync.left_alone, sync.merged))


class JoinedDiagramTests(unittest.TestCase):
    """O diagrama que a propria partida confirmou nao tem bloco: dele se reescreve o comentario.

    `diagram_merge` troca o bloco pela marca `{[#]}` e leva o comentario do diagrama com ela.
    Nao ha FEN nem `[DiagramOCRReview]` ali -- a posicao sai dos lances --, mas o comentario
    continua dizendo "revisão necessária" ao lado de uma posicao ja decidida, e e o unico
    lugar do texto que ainda fala deste diagrama.
    """

    def joined(self, record=READ) -> str:
        return f"1. e4 e5 {DIAGRAM_MARK} {diagram_comment(record, problems=True)}\n2. Nf3 *\n"

    def test_the_comment_of_a_joined_diagram_follows_the_review(self):
        sync = sync_reviewed_blocks(self.joined(), [(READ, BLACK)])

        self.assertEqual([], sync.left_alone)
        self.assertEqual([BLACK], sync.merged)
        self.assertEqual(self.joined(BLACK), apply_edits(self.joined(), sync.edits))

    def test_the_mark_and_the_moves_around_the_comment_stay(self):
        result = apply_edits(self.joined(), sync_reviewed_blocks(self.joined(), [(READ, BLACK)]).edits)

        self.assertIn(f"1. e4 e5 {DIAGRAM_MARK} {{ Diagrama OCR 0:", result)
        self.assertNotIn("revisão necessária", result)
        self.assertIn("2. Nf3 *", result)

    def test_a_comment_changed_by_hand_is_left_as_it_is(self):
        text = self.joined().replace("confiança 100.0%", "confiança conferida a olho")

        sync = sync_reviewed_blocks(text, [(READ, BLACK)])

        self.assertEqual([], sync.edits)
        self.assertEqual([BLACK], sync.merged)

    def test_a_diagram_with_a_block_is_rewritten_and_not_counted_as_joined(self):
        sync = sync_reviewed_blocks(full_pdf_text(READ), [(READ, BLACK)])

        self.assertEqual(1, sync.updated)
        self.assertEqual([], sync.merged)

    def test_the_two_kinds_are_counted_side_by_side(self):
        neighbour = {**READ, "diagram": 1}
        text = self.joined() + full_pdf_text(neighbour)

        sync = sync_reviewed_blocks(text, [(READ, BLACK), (neighbour, {**neighbour, "review": "accepted"})])

        self.assertEqual(2, sync.updated)
        self.assertEqual([BLACK], sync.merged)


if __name__ == "__main__":
    unittest.main()
