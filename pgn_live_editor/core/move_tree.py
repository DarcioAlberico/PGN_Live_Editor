from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from html import escape

import chess

from .nag_table import NAG_BY_GLYPH, Nag
from .parser import GameAST, MoveNode, Variation
from .pgn_headers import (
    STANDARD_PGN_HEADERS,
    escape_tag_value,
    normalize_pgn_date,
    normalize_pgn_result,
)
from .tree_walk import Line, move_label

#: Glifo -> `$n`, para os simbolos que nao dependem do lado. Vem da tabela
#: unica de `nag_table`; os que dependem do lado (zugzwang, compensacao,
#: iniciativa, ataque, contrajogo, apuro de tempo) sao resolvidos em
#: `_canonical_nag`, que tem o tabuleiro na mao.
CANONICAL_NAG_MAP: dict[str, str] = {
    nag.glyph: nag.code
    for nag in NAG_BY_GLYPH.values()
    if (nag.safe_glyph or nag.suffix_only) and not nag.is_side_dependent
}


#: A chave de selecao de um lance: um pedaco por lance do caminho, da partida
#: inteira ate ele. E o que reencontra o lance selecionado na AST nova que
#: chega a cada tecla, por igualdade ou pelo maior prefixo comum
#: (`resolve_selection_key`). Em tupla e nao numa string unica porque as duas
#: operacoes andam por pedaco: a chave de cada lance sai da do lance anterior,
#: sem reformatar o caminho, e o resolve compara sem partir texto -- em string,
#: as duas remontavam o caminho inteiro por lance, e uma partida de 504 nos do
#: livro do dono gastava 16,5 ms dos 16 ms que R-401 da a thread por tecla.
#: Ninguem fora deste modulo olha dentro da chave.
SelectionKey = tuple[str, ...]


@dataclass
class MoveEntry:
    node: MoveNode
    path: tuple[MoveNode, ...]
    depth: int
    node_id: str
    selection_key: SelectionKey
    start_index: int
    end_index: int


def _key_part(ply_index: int, move: MoveNode) -> str:
    return f"{ply_index}:{move.number or '_'}:{move.display_san}"


def build_move_entries(ast: GameAST) -> list[MoveEntry]:
    entries: list[MoveEntry] = []
    _add_entries(Line(ast.moves), (), (), entries)
    return entries


def _add_entries(line: Line, before: tuple[MoveNode, ...], before_key: SelectionKey, entries: list[MoveEntry]) -> None:
    """Os lances da linha em ordem de leitura, cada um seguido das variantes guardadas nele.

    `before` sao os lances jogados ate o primeiro desta linha: o `path` de cada
    entrada e a partida inteira ate o lance, que e o que a chave de selecao usa.
    `before_key` e a chave desse mesmo trecho; `keys` guarda a de cada lance
    desta linha, porque a variante guardada num lance comeca da chave do lance
    que ela substitui (`Line.replaces`), que nem sempre e o lance anterior.
    """
    branches_of: dict[MoveNode | None, list[Line]] = {}
    for branch in line.branches():
        branches_of.setdefault(branch.anchor, []).append(branch)

    keys: list[SelectionKey] = []
    for move_index, move in enumerate(line.moves):
        path = (*before, *line.moves[: move_index + 1])
        key = (*(keys[-1] if keys else before_key), _key_part(len(path) - 1, move))
        keys.append(key)
        entries.append(
            MoveEntry(
                node=move,
                path=path,
                depth=line.depth,
                node_id=line.node_id(move_index),
                selection_key=key,
                start_index=move.start_index,
                end_index=move.end_index,
            )
        )
        for branch in branches_of.get(move, []):
            _add_entries(
                branch,
                (*before, *line.moves[: branch.replaces]),
                keys[branch.replaces - 1] if branch.replaces else before_key,
                entries,
            )


def build_entry_maps(entries: Sequence[MoveEntry]) -> tuple[dict[str, MoveEntry], dict[int, MoveEntry]]:
    by_node_id = {entry.node_id: entry for entry in entries}
    by_move_identity = {id(entry.node): entry for entry in entries}
    return by_node_id, by_move_identity


def resolve_selection_key(entries: Sequence[MoveEntry], selection_key: SelectionKey | None) -> MoveEntry | None:
    if not selection_key:
        return None

    exact_match = next((entry for entry in entries if entry.selection_key == selection_key), None)
    if exact_match:
        return exact_match

    best_match: MoveEntry | None = None
    best_score = -1
    for entry in entries:
        score = 0
        for requested, current in zip(selection_key, entry.selection_key, strict=False):
            if requested != current:
                break
            score += 1

        if score > best_score:
            best_score = score
            best_match = entry

    return best_match


def find_entry_for_insertion_position(entries: Sequence[MoveEntry], position: int) -> MoveEntry | None:
    containing_entries = [entry for entry in entries if entry.start_index < position <= entry.end_index]
    if containing_entries:
        return min(containing_entries, key=lambda entry: (entry.end_index - entry.start_index, entry.depth))

    preceding_entries = [entry for entry in entries if entry.end_index < position]
    if not preceding_entries:
        return None

    return max(preceding_entries, key=lambda entry: (entry.end_index, entry.depth, len(entry.path)))


# ----------------------------------------------------------------------
# O que as duas vistas da partida tem igual
#
# O movetext do PGN e o HTML do painel escrevem a mesma arvore, e por lance
# escrevem os mesmos pedacos na mesma ordem: comentario antes, o lance com os
# NAGs dele, comentario depois, as variantes. O que muda e a forma de cada
# pedaco -- `{prosa}` contra `<span class='comment'>`, `( ... )` contra
# `<span class='variation'>` -- e de onde sai a variante de cada lance. A ordem
# dos pedacos mora em `_parts_in_order` e o rotulo (`12... Be6`) em
# `tree_walk.move_label`, de onde as outras tres vistas ja o tiravam (R-604):
# antes cada uma destas duas tinha a sua copia dos dois.
# ----------------------------------------------------------------------


def _parts_in_order(before: Sequence[str], body: Sequence[str], after: Sequence[str]) -> str:
    """Os pedacos de um lance, na ordem em que as duas vistas os escrevem.

    `body` e o lance com os NAGs dele. A variante vem depois de tudo isto,
    acrescentada pela linha -- as duas vistas a poem no mesmo lugar, cada uma
    com o seu delimitador. Pedaco vazio nao entra, para nao sobrar espaco duplo
    no meio do texto.
    """
    return " ".join(part for part in (*before, *body, *after) if part)


@dataclass(frozen=True)
class _Alternatives:
    """As variantes nao vazias de um lance, como o escritor de PGN as ve.

    Variante vazia nao e alternativa a nada: nao vai para o PGN nem entra na
    fila de espera, e por isso nao esta em nenhuma destas listas.
    """

    #: Todas, na ordem do texto. E a ordem em que entram na fila de espera
    #: quando o lance nao anda o tabuleiro -- e a ordem da fila decide qual
    #: delas continua a linha no fim, entao `before + after` nao serve aqui.
    every: list[Variation]
    #: Partem da posicao antes do lance: sao alternativa a ele.
    before: list[Variation]
    #: `anchor_after`: partem da posicao depois dele, entao sao alternativa ao
    #: lance reconhecido seguinte, e nao a este.
    after: list[Variation]


def _anchored_variations(move: MoveNode) -> _Alternatives:
    every = [variation for variation in move.variations if variation]
    return _Alternatives(
        every=every,
        before=[variation for variation in every if not variation.anchor_after],
        after=[variation for variation in every if variation.anchor_after],
    )


def pgn_line(moves: Sequence[MoveNode]) -> Iterator[tuple[MoveNode, list[Variation]]]:
    """Os lances da linha na ordem em que o PGN os escreve, cada um com as variantes que sao alternativa a ele.

    O leitor de PGN so entende variante como alternativa ao lance que acabou de
    ler, saindo da posicao antes dele; a AST guarda mais que isso. O leitor do
    python-chess 1.11, diante de um SAN que nao consegue jogar dentro de
    variante, desalinha a pilha de tabuleiros, perde os lances seguintes e pode
    quebrar com `IndexError`. Entao:

    - lance nao reconhecido nao vai como lance (o escritor o poe em comentario)
      e nao anda o tabuleiro: as variantes guardadas nele esperam o proximo
      lance reconhecido da linha;
    - variante `anchor_after` sai da posicao depois do lance dono: espera o
      lance reconhecido seguinte;
    - as que ainda esperam quando a linha acaba saem do fim dela: a primeira
      continua a linha, e as outras sao alternativa ao primeiro lance dela.

    `export_service` le a linha principal por aqui, para conferir a mesma
    linha que o PGN escreve. Lance nao reconhecido vem com a lista vazia.
    """
    waiting: list[Variation] = []
    while True:
        for move in moves:
            alternatives = _anchored_variations(move)
            if not move.is_valid:
                waiting.extend(alternatives.every)
                yield move, []
                continue
            yield move, alternatives.before + waiting
            waiting = alternatives.after
        if not waiting:
            return
        moves, waiting = waiting[0], waiting[1:]


# ----------------------------------------------------------------------
# Movetext: a partida como o arquivo PGN a escreve
# ----------------------------------------------------------------------


def _movetext_comments(comments: Sequence[str]) -> list[str]:
    return [f"{{{comment}}}" for comment in comments if comment]


def _canonical_nag(move: MoveNode, nag: str) -> str:
    """O `$n` do glifo, ou o proprio glifo quando a tabela nao tem numero para ele."""
    entry = NAG_BY_GLYPH.get(nag)
    if entry is not None and entry.is_side_dependent:
        # `\u2a00`, `\u00a9`, `\u2192`, `\u2191`, `\u21c6`, `\u2a01` mudam de numero conforme quem
        # jogou. Depois do `push_san`, `board.turn` e o adversario --
        # entao vez das pretas significa que **as brancas** jogaram.
        return _side_dependent_code(move, entry) or nag
    return CANONICAL_NAG_MAP.get(nag, nag)


def _movetext_nags(move: MoveNode, canonical_nags: bool) -> list[str]:
    if not canonical_nags:
        return list(move.nags)
    return [_canonical_nag(move, nag) for nag in move.nags]


def _unrecognized_move(move: MoveNode) -> str:
    """O lance que o leitor de PGN nao reconhece, dentro de um comentario.

    Numero, SAN e NAGs num bloco so. Vai como prosa e nao como lance porque um
    SAN impossivel desalinha a pilha de tabuleiros do leitor, que ai perde o
    resto da variante -- e o alerta do editor ja disse que o lance esta torto.
    """
    label = " ".join(part for part in (move.number, move.display_san, *move.nags) if part)
    return _parts_in_order(
        _movetext_comments(move.comments_before),
        [f"{{{label}}}"],
        _movetext_comments(move.comments_after),
    )


def _movetext_move(move: MoveNode, force_number: bool, canonical_nags: bool) -> str:
    if not move.is_valid:
        return _unrecognized_move(move)
    return _parts_in_order(
        _movetext_comments(move.comments_before),
        [
            # Com comentario antes, o numero vem mesmo que o texto nao o traga:
            # `{prosa} Be6` sozinho nao diz em que lance o leitor esta.
            move_label(move, force_number=force_number or bool(move.comments_before)),
            *_movetext_nags(move, canonical_nags),
        ],
        _movetext_comments(move.comments_after),
    )


def _movetext_line(moves: Sequence[MoveNode], canonical_nags: bool) -> str:
    rendered_parts: list[str] = []
    # Depois de fechar uma variante, o proximo lance da linha principal
    # precisa reafirmar o numero (`) 12... Be6`), senao leitores como o
    # ChessBase podem se perder. Depois de um lance que virou comentario, idem.
    force_number = False

    for move, alternatives in pgn_line(moves):
        rendered_parts.append(_movetext_move(move, force_number, canonical_nags))
        rendered_parts.extend(f"( {_movetext_line(variation, canonical_nags)} )" for variation in alternatives)
        force_number = not move.is_valid or bool(alternatives)

    return " ".join(rendered_parts)


def render_game_movetext(ast: GameAST, result_override: str | None = None, canonical_nags: bool = False) -> str:
    movetext = _movetext_line(ast.moves, canonical_nags).strip()
    result = result_override or ast.result or "*"
    # `ast.comments` so tem algo numa partida sem lance nenhum (ver
    # `parser._keep_unclaimed_comments`): e a legenda da posicao de um diagrama, e sem ela
    # o movetext seria so o resultado. Com lances, a prosa de antes do primeiro esta em
    # `moves[0].comments_before` e sai de `_movetext_line`.
    parts = _movetext_comments(ast.comments)
    if movetext:
        parts.append(movetext)
    parts.append(result)
    return " ".join(parts)


def _side_dependent_code(move: MoveNode, entry: Nag) -> str:
    """`$n` de um simbolo que muda de numero conforme o lado.

    Sem tabuleiro nao ha como saber de quem se fala: nesse caso vale a forma
    das brancas, que e o codigo base. Deixar o glifo cru no PGN seria pior --
    quebraria a validacao de ida e volta que a SPEC 2.7 exige antes de gravar.
    """
    if not (move.parent_fen and move.is_valid):
        return entry.code

    board = chess.Board(move.parent_fen)
    try:
        board.push_san(move.display_san)
    except ValueError:
        return entry.code

    # Depois do lance a vez ja e do adversario.
    mover_is_white = board.turn == chess.BLACK
    subject_is_white = mover_is_white if entry.side_is_mover else not mover_is_white
    return entry.code_for(subject_is_white)


def _pgn_headers(ast: GameAST) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Os sete cabecalhos padrao com o valor da partida, e os demais na ordem do texto."""
    merged_headers = dict(STANDARD_PGN_HEADERS)
    extra_headers: list[tuple[str, str]] = []

    for tag, value in ast.headers:
        if tag in merged_headers:
            merged_headers[tag] = value
        elif tag not in {"Result", "SetUp"}:
            extra_headers.append((tag, value))

    merged_headers["Date"] = normalize_pgn_date(merged_headers["Date"])

    # `SetUp` e derivado, nunca copiado: sem isso o PGN sai incoerente com o FEN.
    if dict(ast.headers).get("FEN", "").strip():
        extra_headers.append(("SetUp", "1"))

    return merged_headers, extra_headers


def render_game_pgn(ast: GameAST) -> str:
    merged_headers, extra_headers = _pgn_headers(ast)
    result = normalize_pgn_result(ast.result or dict(ast.headers).get("Result") or "*")

    header_lines = [f'[{tag} "{escape_tag_value(merged_headers[tag])}"]' for tag, _default in STANDARD_PGN_HEADERS]
    header_lines.append(f'[Result "{escape_tag_value(result)}"]')
    header_lines.extend(f'[{tag} "{escape_tag_value(value)}"]' for tag, value in extra_headers)

    movetext = render_game_movetext(ast, result_override=result, canonical_nags=True)
    return "\n".join(header_lines + ["", movetext])


# ----------------------------------------------------------------------
# HTML: a mesma partida no painel ao lado do editor
# ----------------------------------------------------------------------


def _html_comments(comments: Sequence[str]) -> str:
    if not comments:
        return ""
    return " ".join(f"<span class='comment'>{{{escape(comment)}}}</span>" for comment in comments)


def _html_classes(move: MoveNode, is_current: bool) -> list[str]:
    move_classes = ["move"]
    if is_current:
        move_classes.append("current")
    if not move.is_valid:
        move_classes.append("invalid")
    elif move.corrected_san:
        move_classes.append("corrected")
    return move_classes


def _html_title(move: MoveNode) -> str:
    """A dica de tela do lance: o que o editor fez com ele, quando fez algo."""
    if move.corrected_san:
        return f"Corrigido: {move.san} -> {move.corrected_san}"
    if not move.is_valid:
        return f"Lance inválido: {move.san}"
    return ""


def _html_move(move: MoveNode, by_move_identity: dict[int, MoveEntry], current_node_id: str | None) -> str:
    entry = by_move_identity[id(move)]
    move_classes = " ".join(_html_classes(move, current_node_id == entry.node_id))
    rendered_label = escape(move_label(move, force_number=False))
    link = f"<a name='{entry.node_id}'></a><a href='move:{entry.node_id}' class='{move_classes}' title='{escape(_html_title(move))}'>{rendered_label}</a>"
    nags = f"<span class='nag'>{escape(''.join(move.nags))}</span>" if move.nags else ""
    return _parts_in_order([_html_comments(move.comments_before)], [link, nags], [_html_comments(move.comments_after)])


def _html_line(moves: Sequence[MoveNode], by_move_identity: dict[int, MoveEntry], current_node_id: str | None) -> str:
    rendered_parts: list[str] = []
    for move in moves:
        rendered_parts.append(_html_move(move, by_move_identity, current_node_id))
        for variation in move.variations:
            # Variante vazia nao vira nada: o painel nao mostra `( )`.
            variation_html = _html_line(variation, by_move_identity, current_node_id)
            if variation_html:
                rendered_parts.append(f"<span class='variation'>( {variation_html} )</span>")
    return " ".join(rendered_parts)


def render_game_html(ast: GameAST, entries: Sequence[MoveEntry], current_node_id: str | None = None) -> str:
    _by_node_id, by_move_identity = build_entry_maps(entries)

    movetext = _html_line(ast.moves, by_move_identity, current_node_id)
    # A legenda de uma posicao sem lance (ver `parser._keep_unclaimed_comments`): sem ela o
    # painel mostrava o aviso de "cole o texto" numa partida que tem posicao e legenda.
    if ast.comments:
        movetext = f"{_html_comments(ast.comments)} {movetext}".strip()
    if ast.result:
        movetext = f"{movetext} <span class='result'>{escape(ast.result)}</span>".strip()

    if not movetext:
        movetext = "<span class='empty'>Cole o texto do PGN ou do PDF para ver a estrutura aqui.</span>"

    return f"""
    <html>
    <head>
        <style>
            body {{
                margin: 0;
                font-family: 'Consolas', 'Courier New', monospace;
                background: #16181c;
                color: #e9edf3;
            }}
            .wrap {{
                padding: 14px 16px 20px;
                line-height: 1.65;
                font-size: 14px;
                white-space: normal;
            }}
            .move {{
                color: #d6e2ff;
                text-decoration: none;
                border-radius: 6px;
                padding: 1px 4px;
            }}
            .move:hover {{
                background: #273244;
            }}
            .move.current {{
                background: #d8b13b;
                color: #1a1b1e;
                font-weight: 700;
            }}
            .move.invalid {{
                color: #ff8c8c;
                text-decoration: underline wavy #ff6b6b;
            }}
            .move.corrected {{
                color: #9ce1a5;
                text-decoration: underline;
            }}
            .comment {{
                color: #8fa2b9;
                font-style: italic;
            }}
            .variation {{
                color: #c7d0dc;
                display: inline;
                margin-left: 2px;
            }}
            .nag {{
                color: #f0c05a;
                font-weight: 700;
            }}
            .result {{
                color: #8ee0ff;
                font-weight: 700;
            }}
            .empty {{
                color: #758195;
            }}
        </style>
    </head>
    <body>
        <div class='wrap'>{movetext}</div>
    </body>
    </html>
    """
