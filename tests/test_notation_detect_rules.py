"""Quando a deteccao de idioma da notacao **sugere** e quando se cala (R-704).

A deteccao so sugere: quem troca o idioma e o usuario. Sugerir errado e pior
que nao sugerir -- o livro inteiro passa a ser lido com a letra de peca errada.
Os testes aqui vem dos mutantes que a suite nao matava: eram as regras do
limiar e do desempate, as que decidem entre sugerir e calar.
"""

import _isolation  # noqa: F401

from pgn_live_editor.core.notation_detect import SAMPLE_CHARS, detect_notation_locale


def test_one_or_two_signals_are_not_enough_to_suggest_a_locale():
    # Um `Nf3` solto numa pagina de prosa nao decide nada.
    assert detect_notation_locale("1. Nf3") is None
    assert detect_notation_locale("1. Nf3 Nc6") is None
    # Com tres, a notacao e inglesa sem duvida.
    assert detect_notation_locale("1. Nf3 Nc6 2. Qd2") == "en"


def test_a_bishop_move_only_leans_portuguese_next_to_a_latin_piece_letter():
    # `B` de bispo serve ao ingles e ao portugues. Ao lado de `C`/`D` so pode
    # ser portugues, e e o bispo que leva o portugues ao limiar.
    assert detect_notation_locale("1. Cf3 Cc6 2. Bb5 Bc5 3. Cd5 Cd4") == "pt"
    # Sem a letra latina de peca, o mesmo bispo nao conta: `T` e comum a cinco
    # idiomas e nao distingue nenhum.
    assert detect_notation_locale("1. Tf3 Tc6 2. Bb5 Bc5 3. Td5 Td4") is None


def test_a_tie_between_portuguese_and_spanish_descriptive_suggests_nothing():
    # `P4R`, `C3R` e `T1D` sao iguais nos dois idiomas. Ha sinal de sobra, mas
    # nenhum vencedor: a caixa fica como o usuario a deixou.
    assert detect_notation_locale("1. P4R P4R 2. C3R C3R 3. T1D T1D") is None


def test_exactly_one_and_a_half_times_the_runner_up_already_decides():
    # Oito lances de `C` dao 2.0 a pt, es, fr e it; o bispo portugues soma 1.0
    # so a pt, que fica em 3.0 -- exatamente 1,5x o segundo colocado. E o
    # limite de "claramente mais forte", e nele a deteccao ja se compromete.
    assert detect_notation_locale("1. Cf3 Cc6 2. Cd5 Cd4 3. Ce3 Ce6 4. Cg5 Cg4 5. Bb5") == "pt"


def test_signals_past_the_sample_window_do_not_count():
    # Um capitulo basta para decidir; o livro inteiro custaria a cada pausa na
    # digitacao. Notacao que mora depois da janela nao muda o veredito.
    prefix = "z" * (SAMPLE_CHARS + 1000)

    assert detect_notation_locale(prefix + " 1. Nf3 Nc6 2. Qd2 Qd7") is None


def test_moves_inside_comments_do_not_count():
    # Comentario e prosa do autor: `{1 P-K4}` nao diz em que idioma esta a
    # notacao da partida.
    assert detect_notation_locale("{1. Cf3 Cc6 2. Bb5 Bc5 3. Cd5 Cd4}") is None
