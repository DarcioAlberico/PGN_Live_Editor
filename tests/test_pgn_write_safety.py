"""R-902: o bloco de cabecalhos e o comentario de diagrama que o editor grava.

Duas formas de o texto gravado sair quebrado, as duas por um caminho que a
pessoa percorre no programa:

* O dialogo de cabecalhos nao devolve campo vazio (`HeaderDialog.values()`), e
  o editor traduz o que faltou em `None`. Com `None` valendo "apague esta tag",
  apagar no dialogo o `Event` que o titulo do separador preencheu (R-804)
  gravava um bloco sem `[Event]`: o rol das sete tags obrigatorias do PGN perde
  uma, e quem le o arquivo depois nao acha a partida.
* O comentario `{ Diagrama OCR ... }` leva texto do OCR (o numero do diagrama,
  a lista de problemas) para dentro de `{...}`. O PGN nao escapa chave, ela
  abre ou fecha comentario: um `}` vindo do OCR fecha o comentario no meio e o
  resto da linha vira prosa da partida.
* O cabecalho `[Site "..."]` do mesmo bloco leva o nome do PDF, e `[FEN "..."]`
  leva a leitura do OCR. O padrao PGN exige aspa e contrabarra escapadas num
  valor de tag, e e assim que `extract_pgn_headers` le de volta -- a mesma
  perda que R-806 consertou na copia, no ultimo escritor que ficou de fora.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.diagram_text import (
    diagram_block,
    diagram_comment,
    diagram_header_block,
    place_in_text,
    sync_reviewed_blocks,
)
from pgn_live_editor.core.pgn_headers import SEVEN_TAG_ROSTER, extract_pgn_headers, upsert_headers
from pgn_live_editor.core.text_ops import apply_edits
from pgn_live_editor.core.tokenizer import PGNTokenizer

GAME = (
    '[Event "Capitulo 3 - o ataque de peoes"]\n'
    '[Site "?"]\n'
    '[Date "1945.??.??"]\n'
    '[Round "?"]\n'
    '[White "Smyslov"]\n'
    '[Black "Botvinnik"]\n'
    '[Result "1-0"]\n'
    "\n"
    "1. e4 e5\n"
)

RECORD = {
    "pdf_path": "C:/livros/finais.pdf",
    "page": 12,
    "diagram": 7,
    "fen": "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1",
    "min_confidence": 0.9,
    "review": "pending",
    "problems": [],
}


def written(raw_text: str, updates: dict[str, str | None]) -> str:
    """O documento depois de gravar os cabecalhos, ou ele mesmo se nada muda."""
    change = upsert_headers(raw_text, updates)
    if change is None:
        return raw_text
    start, end, block = change
    return raw_text[:start] + block + raw_text[end:]


def confirmed(raw_text: str, cleared: tuple[str, ...]) -> str:
    """O documento depois de apagar `cleared` no dialogo e confirmar.

    O dialogo devolve so os campos preenchidos e o editor transforma o que
    faltou em `None`, como faz `action_apply_headers`.
    """
    current, _body, _consumed = extract_pgn_headers(raw_text)
    filled = {tag: value for tag, value in current.items() if tag not in cleared}
    updates: dict[str, str | None] = {tag: None for tag in current if tag not in filled}
    updates.update(filled)
    return written(raw_text, updates)


def comment_tokens(text: str) -> list[str]:
    return [token.value for token in PGNTokenizer().tokenize(text) if token.type == "COMMENT"]


class ClearedHeaderFieldTests(unittest.TestCase):
    def test_clearing_the_event_field_writes_the_default_instead_of_dropping_the_tag(self):
        headers, body, _consumed = extract_pgn_headers(confirmed(GAME, ("Event",)))

        self.assertEqual(headers["Event"], "PGN Live Editor Export")
        self.assertEqual(headers["White"], "Smyslov")
        self.assertIn("1. e4 e5", body)

    def test_an_empty_dialog_keeps_every_mandatory_tag(self):
        headers, _body, _consumed = extract_pgn_headers(confirmed(GAME, SEVEN_TAG_ROSTER))

        self.assertEqual(tuple(headers), SEVEN_TAG_ROSTER)
        self.assertEqual(headers["Result"], "*")
        self.assertEqual(headers["Date"], "????.??.??")

    def test_clearing_an_extra_tag_still_removes_it_from_the_block(self):
        raw = GAME.replace('[Result "1-0"]\n', '[Result "1-0"]\n[Annotator "Smyslov"]\n')

        headers, _body, _consumed = extract_pgn_headers(confirmed(raw, ("Annotator",)))

        self.assertNotIn("Annotator", headers)
        self.assertEqual(tuple(headers), SEVEN_TAG_ROSTER)

    def test_clearing_the_start_position_still_removes_fen_and_setup(self):
        raw = GAME.replace(
            '[Result "1-0"]\n',
            '[Result "1-0"]\n[SetUp "1"]\n[FEN "4k3/8/5K2/4P3/8/8/8/8 w - - 0 1"]\n',
        )

        headers, _body, _consumed = extract_pgn_headers(written(raw, {"FEN": None, "SetUp": None}))

        self.assertNotIn("FEN", headers)
        self.assertNotIn("SetUp", headers)
        self.assertEqual(tuple(headers), SEVEN_TAG_ROSTER)


class DiagramCommentTests(unittest.TestCase):
    def test_a_closing_brace_in_a_problem_does_not_end_the_comment_early(self):
        record = {**RECORD, "problems": ["casa h8 } ilegivel"]}

        tokens = comment_tokens(diagram_block(record))

        self.assertEqual(len(tokens), 1, tokens)
        self.assertIn("casa h8", tokens[0])
        self.assertIn("ilegivel", tokens[0])
        self.assertTrue(tokens[0].endswith("origem: página 12 }"), tokens[0])

    def test_an_opening_brace_in_a_problem_does_not_nest_a_comment(self):
        record = {**RECORD, "problems": ["peca fora do { tabuleiro"]}

        comment = diagram_comment(record, problems=True)

        self.assertEqual((comment.count("{"), comment.count("}")), (1, 1), comment)
        self.assertIn("tabuleiro", comment)

    def test_the_review_still_reaches_a_block_already_in_the_text(self):
        text = "1. e4 e5\n" + diagram_block(RECORD)
        accepted = {**RECORD, "review": "accepted"}

        self.assertIsNotNone(place_in_text(text, RECORD))
        result = apply_edits(text, sync_reviewed_blocks(text, [(RECORD, accepted)]).edits)

        self.assertIn('[DiagramOCRReview "0"]', result)
        self.assertNotIn("revisão necessária", result)

    def test_the_review_reaches_a_block_whose_problem_carried_a_brace(self):
        record = {**RECORD, "problems": ["casa h8 } ilegivel"]}
        text = "1. e4 e5\n" + diagram_block(record)
        accepted = {**record, "review": "accepted"}

        self.assertIsNotNone(place_in_text(text, record))
        result = apply_edits(text, sync_reviewed_blocks(text, [(record, accepted)]).edits)

        self.assertIn('[DiagramOCRReview "0"]', result)
        self.assertNotIn("revisão necessária", result)


class DiagramTagValueTests(unittest.TestCase):
    """Aspas e contrabarra num valor de tag do bloco de diagrama.

    O `[Site]` leva o nome do arquivo e o `[FEN]` leva a leitura do OCR, os dois
    tirados do registro -- um dicionario de JSON que `record_fields` documenta
    como vindo tambem de arquivo editado a mao e de processo de outra versao.
    Aspas em titulo de livro sao comuns, e `"` so e nome de arquivo ilegal no
    Windows.

    Quem confere aqui e o leitor **deste** programa. O `python-chess` nao serve
    de juiz: a expressao dele e gulosa, entao engole a aspa sem acusar erro, e
    ele nem desfaz a contrabarra dobrada que o padrao manda escrever.
    """

    QUOTED = {**RECORD, "pdf_path": '/livros/Kasparov - "Predecessores".pdf'}
    #: Contrabarra no fim do valor, que e o que leva embora a aspa de fechamento.
    BACKSLASHED = {**RECORD, "fen": RECORD["fen"] + "\\"}

    def test_our_reader_gets_the_diagram_position_back(self):
        headers, body, _consumed = extract_pgn_headers(diagram_header_block(self.QUOTED) + "\n")

        # Sem o escape o bloco morria no `Site`: o `SetUp`, o `FEN` do diagrama e
        # as tags da revisao ficavam de fora e voltavam como prosa da partida.
        self.assertEqual('Kasparov - "Predecessores".pdf - página 12', headers.get("Site"))
        self.assertEqual(RECORD["fen"], headers.get("FEN"))
        self.assertEqual("1", headers.get("SetUp"))
        self.assertEqual("7", headers.get("DiagramOCR"))
        self.assertEqual("", body.strip())

    def test_a_backslash_keeps_the_tags_written_after_it(self):
        headers, _body, _consumed = extract_pgn_headers(diagram_header_block(self.BACKSLASHED) + "\n")

        self.assertEqual(self.BACKSLASHED["fen"], headers.get("FEN"))
        self.assertEqual("7", headers.get("DiagramOCR"))
        self.assertEqual("1", headers.get("DiagramOCRReview"))

    def test_the_review_reaches_a_block_whose_pdf_name_carried_a_quote(self):
        text = "1. e4 e5\n" + diagram_block(self.QUOTED)
        accepted = {**self.QUOTED, "review": "accepted"}

        self.assertIsNotNone(place_in_text(text, self.QUOTED))
        result = apply_edits(text, sync_reviewed_blocks(text, [(self.QUOTED, accepted)]).edits)

        self.assertIn('[DiagramOCRReview "0"]', result)
        self.assertNotIn("revisão necessária", result)

    def test_a_reviewed_fen_with_a_backslash_is_rewritten_escaped(self):
        text = "1. e4 e5\n" + diagram_block(self.BACKSLASHED)
        fixed = {**self.BACKSLASHED, "fen": RECORD["fen"], "review": "accepted"}

        self.assertIsNotNone(place_in_text(text, self.BACKSLASHED))
        result = apply_edits(text, sync_reviewed_blocks(text, [(self.BACKSLASHED, fixed)]).edits)

        headers, _body, _consumed = extract_pgn_headers(result[result.index("[Event") :])
        self.assertEqual(RECORD["fen"], headers.get("FEN"))
        self.assertEqual("0", headers.get("DiagramOCRReview"))


if __name__ == "__main__":
    unittest.main()
