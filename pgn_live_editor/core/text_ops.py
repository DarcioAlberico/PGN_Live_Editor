"""Gestos de edicao estrutural sobre o **texto bruto**.

Tudo aqui e funcao pura: recebe o texto e a AST, devolve uma lista de `TextEdit`.
Quem aplica e a interface, dentro de um unico bloco de desfazer -- assim o
Ctrl+Z volta o gesto inteiro de uma vez.

Os `TextEdit` sao devolvidos ja ordenados de tras para frente, para que aplicar
um nao invalide as posicoes do seguinte.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise

import chess

from .annotations import VisualAnnotations, apply_annotations, format_annotations
from .candidates import ANNOTATION_SUFFIX_RE
from .delimiters import (  # noqa: F401 - reexportados: e daqui que o resto do programa os importa
    RESULT_TAIL_RE,
    BalanceProblem,
    check_balance,
    find_enclosing_delimiter,
    scope_end,
)
from .normalizer import comment_span_end
from .parser import GameAST, MoveNode, iter_moves
from .tokenizer import PGNTokenizer

#: O que, depois do SAN, ainda **pertence** ao lance: os simbolos de avaliacao.
#: Vem da mesma tabela que o tokenizador usa, e por isso `+-`, `⩲` e o `N` de
#: novidade contam como parte do lance tanto aqui quanto la.
#:
#: `[ \t]*` e nao `\s*`: um `!` na linha seguinte e do proximo lance.
_TRAILING_NAG_RE = re.compile(rf"[ \t]*(?:{PGNTokenizer.NAG_PATTERN})")
_STANDALONE_NAG_RE = re.compile(rf"(?:{PGNTokenizer.NAG_PATTERN})+")


@dataclass
class TextEdit:
    """Uma substituicao no texto bruto."""

    start: int
    end: int
    replacement: str

    def apply_to(self, text: str) -> str:
        return text[: self.start] + self.replacement + text[self.end :]


@dataclass
class OperationResult:
    edits: list[TextEdit]
    message: str = ""
    # Onde deixar a selecao depois de aplicar (posicoes no texto ja editado).
    select_start: int | None = None
    select_end: int | None = None

    @property
    def ok(self) -> bool:
        return bool(self.edits)


def apply_edits(text: str, edits: list[TextEdit]) -> str:
    for edit in sorted(edits, key=lambda item: item.start, reverse=True):
        text = edit.apply_to(text)
    return text


# ---------------------------------------------------------------------------
# Utilitarios
# ---------------------------------------------------------------------------


def _trim_selection(text: str, start: int, end: int) -> tuple[int, int]:
    start = max(0, min(start, len(text)))
    end = max(0, min(end, len(text)))
    if start > end:
        start, end = end, start
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end)


def _space_before(text: str, position: int) -> str:
    """O espaco que separa o que entra em `position` do que vem antes; vazio se ja ha espaco ali."""
    return "" if position == 0 or text[position - 1].isspace() else " "


def _space_after(text: str, position: int) -> str:
    return "" if position >= len(text) or text[position].isspace() else " "


def _sanitize_comment_body(body: str) -> str:
    """Limpa prosa para caber em uma única linha de comentário PGN.

    PDF/HTML costuma trazer quebras físicas e entidades de espaço no meio da
    frase. Dentro de ``{...}`` elas não carregam informação estrutural, então
    viram espaços normais; chaves internas continuam sendo convertidas para
    evitar comentários aninhados inválidos.
    """
    body = body.replace("&#x20;", " ").replace("&#X20;", " ").replace("&#160;", " ").replace("&nbsp;", " ")
    body = re.sub(r"\s+", " ", body)
    return body.replace("{", "(").replace("}", ")").strip()


def _prose_as_comment_body(body: str) -> str:
    """Prosa vinda de fora pronta para morar entre chaves.

    Duas coisas acontecem aqui. A primeira: um comentario nao pode atravessar
    linha em branco -- passando dela, deixa de ser comentario para o
    tokenizador --, e uma pagina de PDF na area de transferencia vem cheia
    delas; o texto vira uma linha so. A segunda: quem copiou `{...}` de outro
    ponto do documento quer o **conteudo**, nao um comentario dentro de outro.
    """
    body = body.strip()
    if body.startswith("{") and body.endswith("}"):
        body = body[1:-1]
    return _sanitize_comment_body(re.sub(r"\s+", " ", body))


def _skip_trailing_nags(text: str, position: int) -> int:
    """Fim do lance, simbolos de avaliacao inclusive.

    E onde o comentario do lance comeca: `12.Be3!` recebe `12.Be3! {…}`, e nao
    `12.Be3 {…}!` -- o `!` e do lance, nao do que vem depois dele.
    """
    while True:
        match = _TRAILING_NAG_RE.match(text, position)
        if match is None or match.end() == position:
            return position
        position = match.end()


def nag_end_of(text: str, move: MoveNode) -> int:
    """Fim do lance com os NAGs dele (`e5!`, `e5 $1 $14`) -- R-202.

    E o ponto em que o lance acaba para todo gesto de edicao: o comentario
    novo nasce aqui, a prosa solta comeca depois daqui. Usar o fim da SAN
    deixava o NAG do lado errado (N-08).
    """
    return _skip_trailing_nags(text, max(move.san_end_index, move.nag_end))


def move_end(text: str, move: MoveNode) -> int:
    """Fim do lance com os NAGs **e o comentario dele** -- o que pertence ao lance (R-202).

    Promover uma variante troca o que vem **depois** disto; antes, o NAG e o
    comentario da ancora iam junto para a linha rebaixada (N-06).
    """
    end = nag_end_of(text, move)
    span = _comment_starting_at(text, end)
    return span[1] if span else end


def _comment_starting_at(text: str, position: int) -> tuple[int, int] | None:
    """Span do comentario que comeca em `position`, saltando espaco horizontal."""
    cursor = position
    while cursor < len(text) and text[cursor] in " \t":
        cursor += 1
    if cursor < len(text) and text[cursor] == "{":
        return (cursor, comment_span_end(text, cursor))
    return None


def move_number_for(move: MoveNode, *, force: bool = True) -> str | None:
    """Numero de lance deduzido da posicao anterior ao lance.

    Da posicao so interessam duas coisas -- o numero do lance e de quem e a vez
    --, e as duas estao no instantaneo que o parser guarda. Montar um
    `chess.Board` para le-las custava ~79 us por lance: `board.fen()` serializa
    a posicao inteira (31 us) e `chess.Board(fen)` a le de volta (48 us). O
    `parent_move_identity` custa 0,14 us. A arvore do PGN chama isto uma vez por
    lance a cada tecla digitada dentro da partida, entao numa pagina de livro de
    94 lances eram 6 ms de espera por tecla na thread da interface (R-401).
    """
    identity = move.parent_move_identity()
    if identity is None:
        return None

    fullmove_number, black_to_move = identity
    if not black_to_move:
        return f"{fullmove_number}."
    return f"{fullmove_number}..." if force else None


def moves_in_span(ast: GameAST, start: int, end: int) -> list[MoveNode]:
    return [move for move in iter_moves(ast.moves) if start <= move.san_start_index and move.san_end_index <= end]


def first_move_after(ast: GameAST, position: int) -> MoveNode | None:
    candidates = [move for move in iter_moves(ast.moves) if move.san_start_index >= position]
    return min(candidates, key=lambda move: move.san_start_index) if candidates else None


# ---------------------------------------------------------------------------
# Gestos
# ---------------------------------------------------------------------------


def wrap_as_comment(text: str, start: int, end: int) -> OperationResult:
    """Ctrl+K -- envolve a selecao em chaves."""
    start, end = _trim_selection(text, start, end)
    if start >= end:
        return OperationResult([], "Selecione o texto que deve virar comentário.")

    body = text[start:end]
    if body.startswith("{") and body.endswith("}"):
        return OperationResult([], "Este trecho já é um comentário.")

    replacement = "{" + _sanitize_comment_body(body) + "}"
    return OperationResult(
        [TextEdit(start, end, replacement)],
        "Trecho transformado em comentário.",
        select_start=start,
        select_end=start + len(replacement),
    )


def wrap_as_variation(text: str, start: int, end: int, ast: GameAST) -> OperationResult:
    """Ctrl+9 -- envolve a selecao em parenteses **com a numeracao certa**.

    E o gesto que o fluxo de livro mais usa: seleciona-se `Nf6 5.Be3` no meio do
    texto e sai `(4... Nf6 5. Be3)`, com o lance seguinte da linha principal
    recuperando o proprio numero.
    """
    start, end = _trim_selection(text, start, end)
    if start >= end:
        return OperationResult([], "Selecione os lances que devem virar variante.")

    body = text[start:end].strip()
    if body.startswith("(") and body.endswith(")"):
        return OperationResult([], "Este trecho já é uma variante.")

    inner_moves = moves_in_span(ast, start, end)
    replacement = f"({_opening_number(inner_moves, start)}{body})"
    return OperationResult(
        [TextEdit(start, end, replacement), *_following_number(ast, end, inner_moves)],
        "Trecho transformado em variante.",
        select_start=start,
        select_end=start + len(replacement),
    )


#: O que separa dois lances na descritiva do livro: `P4R, PXP; 5. CXP`. So
#: vira espaco quando o intervalo e **so** isso -- prosa entre os lances fica.
_DESCRIPTIVE_GAP_RE = re.compile(r"[ \t]*[,;][ \t]*")


def convert_to_algebraic(text: str, start: int, end: int, ast: GameAST) -> OperationResult:
    """Ctrl+Shift+N -- os lances do trecho passam a ser escritos em algebrica (SAN).

    Serve para a descritiva dos comentarios (`4. P4R, PXP; 5. CXP` vira
    `4. e4 dxe4 5. Nxe4`): o parser ja resolveu cada lance na posicao certa,
    entao o gesto so troca o texto escrito pelo SAN que a analise encontrou. A
    virgula e o ponto e virgula entre dois lances viram espaco; a prosa em volta
    fica como esta.

    Dois tipos de lance ficam intocados, e a mensagem diz quantos foram: o que
    a analise nao entendeu, e o que ela leu com pouca confianca
    (`_read_with_doubt`). O segundo e o motivo de o gesto contar duas coisas:
    gravar o SAN de um palpite apagaria o alerta junto com o texto do livro.
    """
    start, end = _trim_selection(text, start, end)
    if start >= end:
        return OperationResult([], "Selecione os lances que devem virar notação algébrica.")

    moves = sorted(moves_in_span(ast, start, end), key=lambda move: move.san_start_index)
    if not moves:
        return OperationResult([], "Nenhum lance reconhecido no trecho selecionado.")

    edits, tally = _moves_as_algebraic(text, moves)
    edits.extend(_separators_as_space(text, moves))
    return _algebraic_result(edits, start, end, tally)


@dataclass
class _AlgebraicTally:
    """O que o gesto fez com os lances do trecho, para a mensagem do fim."""

    converted: int = 0
    #: A analise nao entendeu o lance: ele nao tem SAN para colocar no lugar.
    unresolved: int = 0
    #: A analise leu o lance com pouca confianca: tem SAN, mas e palpite.
    uncertain: int = 0

    def message(self, *, changed: bool) -> str:
        """O que o usuario le no fim: o que mudou, e o que ficou como estava e por que.

        Os dois motivos de ficar como estava pedem coisas diferentes do leitor
        -- corrigir o lance, ou conferir a leitura --, entao cada um tem a sua
        frase.
        """
        if self.converted:
            done = f"{self.converted} lance(s) convertido(s) para notação algébrica."
        elif changed:
            done = "Pontuação entre os lances trocada por espaço."
        elif self.unresolved or self.uncertain:
            # Dizer "já está em algébrica" aqui seria falso: ha lance em
            # descritiva no trecho, o gesto e que nao o reescreveu.
            done = "Nenhum lance convertido."
        else:
            done = "O trecho já está em notação algébrica."
        unresolved = f" {self.unresolved} lance(s) não reconhecido(s) ficaram como estavam." if self.unresolved else ""
        uncertain = (
            f" {self.uncertain} lance(s) lido(s) sem certeza ficaram como estavam -- confira os alertas."
            if self.uncertain
            else ""
        )
        return f"{done}{unresolved}{uncertain}"


#: Como o parser marca a leitura que ele **inferiu** da partida, em vez de
#: le-la do que esta escrito: o conserto pela continuacao
#: (`parser._apply_contextual_reading`) e o desempate entre leituras
#: igualmente provaveis (`parser._break_tie_by_continuation`). As duas valem
#: `CONTINUATION_CONFIDENCE`, e o comentario dela no parser diz por que: "a
#: continuacao e evidencia forte, mas continua sendo inferencia".
_INFERRED_READING_MARKS = ("contexto", "continuação")


def _read_with_doubt(move: MoveNode) -> bool:
    """O programa leu este lance com pouca confianca?

    Sao os dois casos que o proprio programa ja marca, e nenhum limiar novo
    entra aqui. `needs_review` e a correcao aplicada abaixo de
    `CONFIDENCE_AUTO_APPLY` -- o mesmo campo com que a exportacao avisa de
    "correcoes por conferir". O outro e a leitura tirada da continuacao da
    partida: ali o SAN nao saiu do que esta escrito, saiu do que vem depois.

    Gravar o SAN desses lances apagaria o alerta junto com o texto do livro:
    reescrito, o trecho e SAN valido e o parser nao tem mais do que duvidar.
    Aceitar a correcao continua possivel, pelo "Aceitar" do painel de alertas,
    que e onde essa decisao mora.
    """
    if move.needs_review:
        return True
    best = move.candidates[0] if move.candidates else None
    return best is not None and any(mark in best.source for mark in _INFERRED_READING_MARKS)


def _moves_as_algebraic(text: str, moves: list[MoveNode]) -> tuple[list[TextEdit], _AlgebraicTally]:
    """Um `TextEdit` por lance que muda de escrita, com a conta do que ficou de fora."""
    edits: list[TextEdit] = []
    tally = _AlgebraicTally()
    for move in moves:
        if not move.is_valid or move.is_null_move:
            tally.unresolved += 1
            continue
        written = text[move.san_start_index : move.san_end_index]
        # `P4R!` e `Cf3!` chegam ao parser como um token so, e o SAN resolvido
        # sai sem o sinal: reescrever o lance sem devolve-lo apagava a
        # avaliacao do autor, que e do lance (R-202).
        annotation = ANNOTATION_SUFFIX_RE.search(written)
        algebraic = move.display_san + (annotation.group() if annotation else "")
        if written == algebraic:
            continue
        if _read_with_doubt(move):
            tally.uncertain += 1
            continue
        edits.append(TextEdit(move.san_start_index, move.san_end_index, algebraic))
        tally.converted += 1
    return edits, tally


def _separators_as_space(text: str, moves: list[MoveNode]) -> list[TextEdit]:
    """`P4R, PXP; 5. CXP` vira `P4R PXP 5. CXP`: entre dois lances, a pontuacao e deles."""
    return [
        TextEdit(previous.nag_end, following.start_index, " ")
        for previous, following in pairwise(moves)
        if previous.nag_end < following.start_index
        and _DESCRIPTIVE_GAP_RE.fullmatch(text, previous.nag_end, following.start_index)
    ]


def _algebraic_result(edits: list[TextEdit], start: int, end: int, tally: _AlgebraicTally) -> OperationResult:
    message = tally.message(changed=bool(edits))
    if not edits:
        return OperationResult([], message)

    edits.sort(key=lambda edit: edit.start, reverse=True)
    new_end = end + sum(len(edit.replacement) - (edit.end - edit.start) for edit in edits)
    return OperationResult(edits, message, select_start=start, select_end=new_end)


def _opening_number(inner_moves: list[MoveNode], start: int) -> str:
    """O primeiro lance da variante precisa se identificar: `4... ` quando ele nao traz o proprio numero."""
    first = inner_moves[0] if inner_moves else None
    if first is None or first.number or first.san_start_index != start:
        return ""
    number = move_number_for(first)
    return f"{number} " if number else ""


def _following_number(ast: GameAST, end: int, inner_moves: list[MoveNode]) -> list[TextEdit]:
    """O lance seguinte da linha principal volta a ter numero.

    Senao o leitor tem de contar lances para saber de quem e a vez depois do parentese.
    """
    following = first_move_after(ast, end)
    if following is None or following.number or following in inner_moves:
        return []
    number = move_number_for(following)
    return [TextEdit(following.san_start_index, following.san_start_index, f"{number} ")] if number else []


def unwrap_at(text: str, position: int) -> OperationResult:
    """Ctrl+Shift+K -- tira os delimitadores em volta do cursor."""
    found = find_enclosing_delimiter(text, position)
    if not found:
        return OperationResult([], "O cursor não esta dentro dé um comentário nem dé uma variante.")

    open_index, close_index, kind = found
    body = text[open_index + 1 : close_index].strip()
    label = "Comentário" if kind == "{}" else "Variante"
    return OperationResult(
        [TextEdit(open_index, close_index + 1, body)],
        f"{label} desenvolvido.",
        select_start=open_index,
        select_end=open_index + len(body),
    )


def paragraph_to_comment(text: str, position: int, ast: GameAST) -> OperationResult:
    """Ctrl+Shift+C -- pega a prosa solta em volta do cursor e vira comentario.

    "Prosa solta" e o trecho continuo, entre os lances vizinhos, que ainda nao
    esta entre chaves. E o caso classico do parágrafo que veio do PDF entre dois
    lances.
    """
    if not 0 <= position <= len(text):
        return OperationResult([], "")

    moves = sorted(iter_moves(ast.moves), key=lambda move: move.san_start_index)
    lower = 0
    upper = len(text)
    for move in moves:
        if move.san_end_index <= position:
            lower = max(lower, nag_end_of(text, move))
        if move.san_start_index >= position:
            upper = min(upper, move.start_index)

    # Nao atravessar delimitadores ja existentes.
    for char in "{}()\n":
        left = text.rfind(char, lower, position)
        if left != -1:
            lower = max(lower, left + 1)
        right = text.find(char, position, upper)
        if right != -1:
            upper = min(upper, right)

    start, end = _trim_selection(text, lower, upper)
    if start >= end:
        return OperationResult([], "Não ha prosa solta sob o cursor.")

    return wrap_as_comment(text, start, end)


def move_label(move: MoveNode) -> str:
    """`12. Be3` -- como se fala do lance numa mensagem para o usuario."""
    return " ".join(part for part in (move.number or move_number_for(move), move.display_san) if part)


def insert_comment(text: str, move: MoveNode, body: str, *, before: bool) -> OperationResult:
    """Cola prosa como comentario **do lance escolhido**, antes ou depois dele.

    Os dois lados nao sao o mesmo gesto visto de dois angulos. Em
    `7.Qd2 ( 7.Be2 … ) 7...Be7` ha mais de um ponto de insercao entre `Qd2` e
    `Be7`: "depois de 7.Qd2" cai antes de a variante abrir e "antes de 7...Be7"
    cai depois de ela fechar. E a diferenca que faz o comentario introdutorio de
    um lance nao ir para dentro da variante que o precede.

    Colar **antes** e antes do numero (`{c} 12.Be3`), e nao entre o numero e o
    lance. Vale dizer o que o PGN faz com isso: um comentario no meio da linha
    pertence, na leitura, ao lance **anterior** -- e a mesma posicao no fluxo do
    movetext, escolhida pelo lance de que a prosa fala.

    Um caso vale ser sabido de antemao, porque nao e escolha deste modulo:
    quando o lance e seguido de uma variante que o **substitui**, a prosa entre
    os dois e lida como introducao da variante -- e o que o PGN da editora faz
    (`7. Qd2 ( {Placing the queen on d2 …} 7. Be2 … )`, no gabarito do Najdorf),
    e por isso o parser faz igual. Para que ela fique com o lance, a variante
    precisa ter a introducao dela; ai as duas convivem.
    """
    body = _prose_as_comment_body(body)
    if not body:
        return OperationResult([], "Não ha texto para colar como comentário.")

    position = move.start_index if before else nag_end_of(text, move)
    if not 0 <= position <= len(text):
        return OperationResult([], "Lance fora do texto.")

    label = move_label(move)

    # Juntar ao comentario vizinho so vale **depois** do lance: ali o vizinho e
    # o comentario do proprio lance, e o livro quer um comentario por lance, nao
    # dois colados. Antes do lance, o vizinho a esquerda e do lance anterior --
    # reescreve-lo seria mexer no que não foi escolhido.
    existing = None if before else _comment_starting_at(text, position)
    if existing is not None:
        open_index, close_index = existing
        # Sem `}` no fim quando o comentario esta aberto -- e ele continua
        # aberto depois de juntar, que e o estado que o alerta ja aponta.
        existing_body = text[open_index + 1 : close_index].removesuffix("}")
        replacement = "{" + f"{existing_body.strip()} {body}".strip() + "}"
        return OperationResult(
            [TextEdit(open_index, close_index, replacement)],
            f"Comentário juntado ao que {label} já tinha.",
            select_start=open_index,
            select_end=open_index + len(replacement),
        )

    prefix = _space_before(text, position)
    replacement = f"{prefix}{{{body}}}{_space_after(text, position)}"
    return OperationResult(
        [TextEdit(position, position, replacement)],
        f"Comentário colado {'antes' if before else 'depois'} de {label}.",
        select_start=position + len(prefix),
        select_end=position + len(prefix) + len(body) + 2,
    )


def renumber_document(text: str, ast: GameAST) -> OperationResult:
    """Ctrl+R -- reescreve todos os numeros de lance a partir do tabuleiro.

    Conserta de uma vez os `10... .` herdados do OCR, os numeros que faltam
    depois dé uma variante e a numeracao que o livro trouxe errada.
    """
    edits: list[TextEdit] = []
    _renumber_line(text, ast.moves, edits)
    if not edits:
        return OperationResult([], "A numeracao já esta correta.")
    return OperationResult(edits, f"{len(edits)} número(s) de lance corrigido(s).")


def _renumber_line(text: str, moves: list[MoveNode], edits: list[TextEdit]) -> None:
    # Depois de um lance nao reconhecido o tabuleiro esta dessincronizado:
    # renumerar dali em diante inventaria numeros a partir de uma posicao
    # que nao existe -- inclusive trocando um lance das pretas por um das
    # brancas. Melhor deixar como esta e o alerta pedir a correcao.
    trustworthy = True
    for position, move in enumerate(moves):
        trustworthy = trustworthy and move.is_valid
        # `move.parent_fen` aqui so respondia "o lance tem posicao?", mas ler a
        # propriedade **materializa** a FEN de cada lance do documento: era o
        # maior custo do Ctrl+R, e nenhum dos dois ramos abaixo precisava dela.
        if trustworthy and move.parent_move_identity() is not None:
            edit = _number_edit(text, moves, position)
            if edit is not None:
                edits.append(edit)
        for variation in move.variations:
            _renumber_line(text, variation, edits)


def _number_edit(text: str, moves: list[MoveNode], position: int) -> TextEdit | None:
    """O numero que o lance `moves[position]` pede, se o texto traz outro."""
    move = moves[position]
    needs_number = _needs_number(text, moves, position)
    between = text[move.number_end : move.san_start_index] if move.number_end is not None else ""
    if between.strip(" \t\n."):
        # Prosa ou comentario entre o numero e o lance (`2. {boa ideia} Nf3`):
        # reescrever o numero, e so ele (N-05). Pontos soltos (`10. ... Nc6`,
        # o D5 do OCR) sao pedaco do numero quebrado, nao texto do autor.
        assert move.number_start is not None and move.number_end is not None
        start, end = move.number_start, move.number_end
        desired = (move_number_for(move) or "") if needs_number else ""
    else:
        start, end = move.start_index, move.san_start_index
        desired = f"{move_number_for(move)} " if needs_number else ""
    return TextEdit(start, end, desired) if text[start:end] != desired else None


def _needs_number(text: str, moves: list[MoveNode], position: int) -> bool:
    move = moves[position]
    # Sem posicao, as brancas: e o que `chess.Board(None)` respondia aqui antes.
    identity = move.parent_move_identity()
    white_to_move = identity is None or not identity[1]
    if white_to_move or position == 0 or move.number or move.comments_before:
        return True
    # Um lance das pretas so precisa de numero quando algo foi impresso entre
    # ele e o lance anterior. Testar isso no texto -- e nao na arvore -- cobre
    # comentario e variante de uma vez, sem depender de onde a heuristica
    # ancorou a variante.
    gap = text[moves[position - 1].san_end_index : move.start_index]
    return ")" in gap or "}" in gap


def promote_variation(text: str, ast: GameAST, owner: MoveNode, variation_index: int) -> OperationResult:
    """Troca uma variante com a linha principal a partir da mesma posicao.

    `A ( V ) M` vira `V ( A M )` quando a variante e alternativa a `A`, e
    `( V ) M` vira `V ( M )` quando ela parte da posicao depois de `A`.
    """
    problem = _span_problem(owner, variation_index)
    if problem:
        return OperationResult([], problem)
    open_index, close_index = owner.variations[variation_index].span
    anchor_after = owner.variations[variation_index].anchor_after

    variation_body = text[open_index + 1 : close_index - 1].strip()
    if not variation_body:
        return OperationResult([], "Variante vazia.")

    # O parser ancora a variante numa **posicao**, nao num lance. Com
    # `anchor_after`, ela parte de depois do lance ancora -- entao o lance da
    # linha principal que vem logo a seguir tambem faz parte do que e rebaixado.
    region_start = move_end(text, owner) if anchor_after else owner.start_index
    demoted_head = text[region_start:open_index].strip()

    region_end = scope_end(text, close_index)
    mainline_tail = text[close_index:region_end].strip()

    demoted = " ".join(part for part in (demoted_head, mainline_tail) if part)
    if not demoted:
        return OperationResult([], "Não ha linha principal para trocar com a variante.")

    # A regiao comeca colada ao lance ancora; sem isto sairia `e52.Bc4`.
    separator = _space_before(text, region_start)
    replacement = f"{separator}{variation_body} ({demoted})"

    return OperationResult(
        [TextEdit(region_start, region_end, replacement)],
        "Variante promovida a linha principal.",
        select_start=region_start + len(separator),
        select_end=region_start + len(separator) + len(variation_body),
    )


def move_variation(text: str, owner: MoveNode, variation_index: int, delta: int) -> OperationResult:
    """Sobe ou descé uma variante entre as irmas do mesmo lance.

    A ordem das variantes nao e decorativa: em livro, a primeira e a principal
    alternativa e as seguintes sao secundarias. Trocar duas de lugar e so trocar
    dois trechos de texto -- e como não há aninhamento entre irmas, uma troca
    nunca invalida a posicao da outra.
    """
    spans = [variation.span for variation in owner.variations]
    target_index = variation_index + delta

    if not 0 <= variation_index < len(spans):
        return OperationResult([], "Variante sem posição registrada no texto.")
    if not 0 <= target_index < len(spans):
        return OperationResult([], "A variante já esta no fim da lista.")

    first, second = sorted((spans[variation_index], spans[target_index]))
    if first[1] > second[0]:
        return OperationResult([], "As variantes se sobrepoem no texto.")

    return OperationResult(
        [
            TextEdit(second[0], second[1], text[first[0] : first[1]]),
            TextEdit(first[0], first[1], text[second[0] : second[1]]),
        ],
        "Variante movida." if delta < 0 else "Variante rebaixada entre as irmas.",
    )


def reanchor_variation(
    text: str,
    owner: MoveNode,
    variation_index: int,
    new_owner: MoveNode,
    anchor_after: bool = True,
) -> OperationResult:
    """Pendura a variante noutro lance, quando a heuristica de ancora errar.

    A ancoragem por legalidade acerta quase sempre, mas quando erra não hávia
    saida nenhuma a nao ser recortar e colar a mao. Aqui a variante e movida
    inteira -- parenteses incluidos -- para logo depois (ou logo antes) do lance
    escolhido, e o primeiro lance dela ganha o numero certo da posicao nova.
    """
    problem = _span_problem(owner, variation_index) or _reanchor_problem(
        text, owner, variation_index, new_owner, anchor_after
    )
    if problem:
        return OperationResult([], problem)

    open_index, close_index = owner.variations[variation_index].span
    destination = _anchor_point(text, new_owner, anchor_after)
    body = _renumbered_body(text[open_index + 1 : close_index - 1].strip(), new_owner, anchor_after)
    # Tirar a variante deixaria dois espacos onde ela estava.
    removal_start = open_index - 1 if open_index > 0 and text[open_index - 1] == " " else open_index

    # Ambas as posicoes sao do texto **original**: `apply_edits` aplica de tras
    # para frente justamente para que uma edicao nao desloque a outra.
    return OperationResult(
        [
            TextEdit(removal_start, close_index, ""),
            TextEdit(destination, destination, f"{_space_before(text, destination)}({body})"),
        ],
        "Variante reancorada.",
    )


def _span_problem(owner: MoveNode, variation_index: int) -> str:
    """Por que a variante nao tem um trecho de texto para mover; vazio se tem."""
    if not 0 <= variation_index < len(owner.variations):
        return "Variante sem posição registrada no texto."
    open_index, close_index = owner.variations[variation_index].span
    return "Variante sem parentese de fechamento." if close_index <= open_index else ""


def _reanchor_problem(text: str, owner: MoveNode, variation_index: int, new_owner: MoveNode, anchor_after: bool) -> str:
    """Por que a variante nao pode ir para `new_owner`; vazio se pode."""
    open_index, close_index = owner.variations[variation_index].span
    if new_owner is owner:
        return "A variante já esta neste lance."
    if open_index <= _anchor_point(text, new_owner, anchor_after) <= close_index:
        return "Não da para pendurar a variante nela mesma."
    if not text[open_index + 1 : close_index - 1].strip():
        return "Variante vazia."
    if anchor_after and not new_owner.is_valid:
        # A variante partiria da posicao **depois** de um lance que nao foi
        # reconhecido -- posicao que nao existe. Antes isto levantava
        # InvalidMoveError no meio do gesto (N-13).
        return (
            f"'{new_owner.raw_text}' não foi reconhecido: corrija o lance antes de pendurar uma variante depois dele."
        )
    return ""


def _anchor_point(text: str, new_owner: MoveNode, anchor_after: bool) -> int:
    """Onde a variante entra: logo depois do lance (com NAGs e comentario) ou logo antes dele."""
    return move_end(text, new_owner) if anchor_after else new_owner.start_index


def _renumbered_body(body: str, new_owner: MoveNode, anchor_after: bool) -> str:
    """O corpo da variante com o numero do primeiro lance tirado da posicao nova.

    O numero de dentro da variante fala da posicao **antiga**: sem trocar,
    `(12... Be6)` continuaria dizendo 12 depois de mudar de lugar.
    """
    body = re.sub(r"^\d+\s*\.+\s*", "", body)
    number = move_number_for(new_owner, force=anchor_after)
    if number and anchor_after:
        # Depois do lance ancora, quem joga e o outro lado.
        board = chess.Board(new_owner.parent_fen)
        board.push_san(new_owner.display_san)
        number = f"{board.fullmove_number}." if board.turn == chess.WHITE else f"{board.fullmove_number}..."
    return f"{number} {body}" if number else body


def renumber_movetext(movetext: str, board: chess.Board) -> str:
    """Renumera um trecho de movetext a partir de uma posicao.

    E o que falta para colar uma linha copiada de outro lugar do livro: os
    numeros vem da posicao de origem, e no destino eles estao errados. Aqui os
    lances sao empurrados num tabuleiro de verdade, entao a renumeracao tambem
    diz **se a linha e legal** naquela posicao -- e quando nao e, o texto volta
    intocado em vez de sair numerado errado.
    """
    working = board.copy(stack=False)
    parts: list[str] = []

    for token in movetext.split():
        # O numero antigo sai fora -- solto (`12...`) ou colado ao lance
        # (`13.Bb5`), que e como o livro escreve. O novo vem da posicao. O
        # ponto e obrigatorio: sem ele a regra comia o `0` de `0-0` (N-14).
        san = re.sub(r"^\d+\s*\.+\s*", "", token)
        if _STANDALONE_NAG_RE.fullmatch(san):
            parts.append(san)
        elif san:
            numbered = _numbered_move(working, san, first=not parts)
            if numbered is None:
                return movetext
            parts += numbered

    return " ".join(parts) if parts else movetext


def _numbered_move(board: chess.Board, san: str, *, first: bool) -> list[str] | None:
    """O lance jogado em `board` com o numero que a posicao pede; None se ele nao e legal ali."""
    # `e4!`: o sinal de avaliacao fica com o lance, mas nao entra na SAN.
    core = san.rstrip("!?") or san
    try:
        move = board.parse_san(core)
    except (ValueError, AssertionError):
        return None
    if board.turn == chess.WHITE:
        number = [f"{board.fullmove_number}."]
    else:
        number = [f"{board.fullmove_number}..."] if first else []
    numbered = [*number, board.san(move) + san[len(core) :]]
    board.push(move)
    return numbered


# ---------------------------------------------------------------------------
# Verificacao de balanceamento
# ---------------------------------------------------------------------------


def set_move_annotations(text: str, move: MoveNode, annotations: VisualAnnotations) -> OperationResult:
    """Grava as setas e casas coloridas no comentario do lance.

    O PGN guarda anotacao visual dentro do comentario, entao e isso que se
    edita -- não há estrutura paralela nenhuma, e o texto bruto continua sendo a
    fonte da verdade. Se o lance ja tem comentario, a prosa dele e preservada e
    so os comandos `[%cal]`/`[%csl]` sao trocados; se nao tem, um comentario
    novo nasce logo depois do lance.
    """
    insert_at = nag_end_of(text, move)
    if not 0 <= insert_at <= len(text):
        return OperationResult([], "Lance fora do texto.")

    cursor = insert_at
    while cursor < len(text) and text[cursor] in " \t":
        cursor += 1

    if cursor < len(text) and text[cursor] == "{":
        end = comment_span_end(text, cursor)
        body = text[cursor:end].strip("{}")
        updated = apply_annotations(body, annotations)
        if not updated:
            # Sem prosa e sem anotacao, o comentario deixa de ter razao de ser.
            return OperationResult(
                [TextEdit(insert_at, end, "")],
                "Anotações removidas.",
            )
        return OperationResult(
            [TextEdit(cursor, end, "{" + updated + "}")],
            "Anotações gravadas no comentário.",
        )

    commands = format_annotations(annotations)
    if not commands:
        return OperationResult([], "Não ha anotação para gravar.")

    return OperationResult(
        [TextEdit(insert_at, insert_at, " {" + commands + "}")],
        "Anotações gravadas.",
    )
