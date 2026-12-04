"""Figurinas de livro (`♘f3`) viram letras inglesas sem perder o caminho de volta ao bruto."""

import _isolation  # noqa: F401

from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.tokenizer import PGNTokenizer

RAW = "1.♘f3 ♟e5 2.♗b5 {♔ seguro}"


def test_piece_glyphs_become_english_letters_and_the_pawn_glyph_disappears():
    normalized = LiveTextNormalizer(locale="pt").normalize_with_mapping(RAW)

    assert normalized.text == "1. Nf3 e5 2. Bb5 {K seguro}"


def test_tokens_from_glyphs_point_back_at_the_raw_glyphs():
    normalized = LiveTextNormalizer(locale="pt").normalize_with_mapping(RAW)

    tokens = PGNTokenizer().tokenize(normalized)

    assert [(token.value, RAW[token.start_index : token.end_index]) for token in tokens] == [
        ("1.", "1."),
        ("Nf3", "♘f3"),
        ("e5", "e5"),
        ("2.", "2."),
        ("Bb5", "♗b5"),
        ("{K seguro}", "{♔ seguro}"),
    ]
