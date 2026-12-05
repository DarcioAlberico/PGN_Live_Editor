"""Ancorar variante sem refazer a partida a cada variante (R-403).

N-16 (resto): cada variante recalculava a posicao depois de **todos** os
lances da linha (tabuleiro novo + `push_san` + `fen()`) e pontuava todos eles
-- ~7 ms por variante, quadratico num jogo muito anotado.

A prova aqui e a **contagem** de posicoes que a analise manda o python-chess
calcular, nao um teto de relogio. A contagem e a mesma em qualquer maquina e nao
muda sob `coverage run`, que dobra o tempo sem mudar uma chamada -- era por isso
que o teto de 1 s reprovava as vezes, e um portao que depende da maquina nao
prova escala. O teto de relogio continua existindo, no lugar certo:
`test_performance_budgets.py` mede analisar 1 MB de SAN com ~3 000 variantes,
marcado `slow` e com a margem de 2x para maquina de CI lenta.

As duas metades do R-403 dao duas contas, e cada uma cai sozinha:

- o cache de `_fen_after_move` da a cada lance da linha uma posicao calculada
  uma vez, nao uma vez por pergunta -- e o **nivel** da contagem;
- a poda do candidato a ancora faz cada variante olhar poucos lances, nao todos
  -- e o **crescimento** da contagem quando a linha principal dobra.
"""

from __future__ import annotations

import random
import unittest
from unittest import mock

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import GameAST, TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer

#: A partida do teste: 40 lances (80 meios-lances) e 500 variantes legais.
PLIES = 80
VARIATIONS = 500


def annotated_game(plies: int = PLIES, variations: int = VARIATIONS, seed: int = 7) -> tuple[str, dict[int, int]]:
    """Um jogo de `plies` meios-lances com `variations` variantes legais; e quantas por meio-lance."""
    rng = random.Random(seed)
    board = chess.Board()
    mainline: list[chess.Move] = []
    while len(mainline) < plies:
        legal = list(board.legal_moves)
        if len(legal) < 2:
            board = chess.Board()
            mainline = []
            continue
        move = rng.choice(legal)
        mainline.append(move)
        board.push(move)

    per_ply: dict[int, int] = {}
    for _ in range(variations):
        ply = rng.randrange(plies)
        per_ply[ply] = per_ply.get(ply, 0) + 1

    board = chess.Board()
    parts: list[str] = []
    for ply, move in enumerate(mainline):
        number = board.fullmove_number
        prefix = f"{number}." if board.turn == chess.WHITE else f"{number}..."
        parts.append(f"{prefix} {board.san(move)}")
        for _ in range(per_ply.get(ply, 0)):
            alternatives = [m for m in board.legal_moves if m != move]
            alternative = rng.choice(alternatives)
            line = board.copy(stack=False)
            text = [f"{prefix} {line.san(alternative)}"]
            line.push(alternative)
            reply = next(iter(line.legal_moves), None)
            if reply is not None:
                text.append(line.san(reply))
            parts.append("(" + " ".join(text) + ")")
        board.push(move)
    return " ".join(parts), per_ply


def parse(text: str) -> GameAST:
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


def parse_counting_positions(text: str) -> tuple[GameAST, int]:
    """Analisa `text` e conta as posicoes que a analise manda o python-chess calcular.

    `chess.Board.fen()` e a conta que o N-16 cobrava: era ela que cada variante
    pedia para todos os lances da linha. Contar a chamada da biblioteca, e nao um
    atributo do analisador, deixa a medida sobreviver a qualquer redesenho que
    mantenha o custo -- e cair assim que uma variante voltar a refazer a partida.
    """
    calls = 0
    original = chess.Board.fen

    def counted(board: chess.Board, *args: object, **kwargs: object) -> str:
        nonlocal calls
        calls += 1
        return original(board, *args, **kwargs)  # type: ignore[arg-type]

    with mock.patch.object(chess.Board, "fen", counted):
        ast = parse(text)
    return ast, calls


class VariationScaleTests(unittest.TestCase):
    def test_five_hundred_variations_in_a_forty_move_game(self):
        text, per_ply = annotated_game()

        ast, positions = parse_counting_positions(text)

        self.assertEqual(PLIES, len(ast.moves))
        # Convencao do parser: a alternativa ao lance N fica no lance N-1 (a
        # posicao de onde ela sai); a do primeiro lance fica nele mesmo.
        expected = [per_ply.get(ply + 1, 0) for ply in range(PLIES)]
        expected[0] += per_ply.get(0, 0)
        self.assertEqual(
            expected,
            [len(move.variations) for move in ast.moves],
            "cada variante tem de continuar ancorada no lance certo",
        )
        # Uma posicao por lance da linha mais uma por variante: 580 = 80 + 500,
        # igual em dez sementes. O teto de duas por variante e o que separa isso de
        # recalcular a posicao a cada pergunta -- sem o cache do N-16 sao 1 487.
        self.assertLess(
            positions,
            PLIES + 2 * VARIATIONS,
            f"{positions} posicoes para {PLIES} meios-lances e {VARIATIONS} variantes: "
            "a posicao de um lance voltou a ser recalculada a cada pergunta",
        )

    def test_doubling_the_mainline_does_not_cost_a_position_per_variation(self):
        """A metade quadratica do N-16: a variante que percorre todos os lances da linha.

        Com o mesmo numero de variantes, dobrar a linha principal tem de custar
        ~uma posicao por meio-lance novo. Medido: +40 para +40 meios-lances. Sem a
        poda da ancora sao +9 076, uma leitura da partida inteira por variante.
        """
        short_text, _ = annotated_game(plies=PLIES // 2)
        long_text, _ = annotated_game(plies=PLIES)

        _, short_positions = parse_counting_positions(short_text)
        _, long_positions = parse_counting_positions(long_text)

        self.assertLess(
            long_positions - short_positions,
            VARIATIONS,
            f"{long_positions} - {short_positions} posicoes a mais ao dobrar a linha "
            f"com as mesmas {VARIATIONS} variantes: cada variante voltou a percorrer a partida",
        )


if __name__ == "__main__":
    unittest.main()
