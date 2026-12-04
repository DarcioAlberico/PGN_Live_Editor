from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from html import escape

import chess

from .nag_table import NAG_BY_GLYPH, Nag
from .parser import GameAST, MoveNode, Variation
from .pgn_headers import STANDARD_PGN_HEADERS, normalize_pgn_date, normalize_pgn_result
from .text_ops import move_number_for
from .tree_walk import Line

#: Glifo -> `$n`, para os simbolos que nao dependem do lado. Vem da tabela
#: unica de `nag_table`; os que dependem do lado (zugzwang, compensacao,
#: iniciativa, ataque, contrajogo, apuro de tempo) sao resolvidos em
#: `render_nags`, que tem o tabuleiro na mao.
CANONICAL_NAG_MAP: dict[str, str] = {
    nag.glyph: nag.code
    for nag in NAG_BY_GLYPH.values()
    if (nag.safe_glyph or nag.suffix_only) and not nag.is_side_dependent
}


@dataclass
class MoveEntry:
    node: MoveNode
    path: tuple[MoveNode, ...]
    depth: int
    node_id: str
    selection_key: str
    start_index: int
    end_index: int


def _selection_key_for(path: Sequence[MoveNode]) -> str:
    parts = []
    for ply_index, move in enumerate(path):
        parts.append(f"{ply_index}:{move.number or '_'}:{move.display_san}")
    return "|".join(parts)


def build_move_entries(ast: GameAST) -> list[MoveEntry]:
    entries: list[MoveEntry] = []
    _add_entries(Line(ast.moves), (), entries)
    return entries


def _add_entries(line: Line, before: tuple[MoveNode, ...], entries: list[MoveEntry]) -> None:
    """Os lances da linha em ordem de leitura, cada um seguido das variantes guardadas nele.

    `before` sao os lances jogados ate o primeiro desta linha: o `path` de cada
    entrada e a partida inteira ate o lance, que e o que a chave de selecao usa.
    """
    branches_of: dict[MoveNode | None, list[Line]] = {}
    for branch in line.branches():
        branches_of.setdefault(branch.anchor, []).append(branch)

    for move_index, move in enumerate(line.moves):
        path = (*before, *line.moves[: move_index + 1])
        entries.append(
            MoveEntry(
                node=move,
                path=path,
                depth=line.depth,
                node_id=line.node_id(move_index),
                selection_key=_selection_key_for(path),
                start_index=move.start_index,
                end_index=move.end_index,
            )
        )
        for branch in branches_of.get(move, []):
            _add_entries(branch, (*before, *line.moves[: branch.replaces]), entries)


def build_entry_maps(entries: Sequence[MoveEntry]) -> tuple[dict[str, MoveEntry], dict[int, MoveEntry]]:
    by_node_id = {entry.node_id: entry for entry in entries}
    by_move_identity = {id(entry.node): entry for entry in entries}
    return by_node_id, by_move_identity


def resolve_selection_key(entries: Sequence[MoveEntry], selection_key: str | None) -> MoveEntry | None:
    if not selection_key:
        return None

    exact_match = next((entry for entry in entries if entry.selection_key == selection_key), None)
    if exact_match:
        return exact_match

    requested_parts = selection_key.split("|")
    best_match: MoveEntry | None = None
    best_score = -1
    for entry in entries:
        current_parts = entry.selection_key.split("|")
        score = 0
        for requested, current in zip(requested_parts, current_parts, strict=False):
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
            if not move.is_valid:
                waiting.extend(variation for variation in move.variations if variation)
                yield move, []
                continue
            before = [variation for variation in move.variations if variation and not variation.anchor_after]
            yield move, before + waiting
            waiting = [variation for variation in move.variations if variation and variation.anchor_after]
        if not waiting:
            return
        moves, waiting = waiting[0], waiting[1:]


def render_game_movetext(ast: GameAST, result_override: str | None = None, canonical_nags: bool = False) -> str:
    def render_comments(comments: Sequence[str]) -> list[str]:
        return [f"{{{comment}}}" for comment in comments if comment]

    def render_nags(move: MoveNode, nags: Sequence[str]) -> list[str]:
        rendered_nags: list[str] = []
        for nag in nags:
            if not canonical_nags:
                rendered_nags.append(nag)
                continue

            entry = NAG_BY_GLYPH.get(nag)
            if entry is not None and entry.is_side_dependent:
                # `\u2a00`, `\u00a9`, `\u2192`, `\u2191`, `\u21c6`, `\u2a01` mudam de numero conforme quem
                # jogou. Depois do `push_san`, `board.turn` e o adversario --
                # entao vez das pretas significa que **as brancas** jogaram.
                code = _side_dependent_code(move, entry)
                rendered_nags.append(code if code else nag)
                continue

            rendered_nags.append(CANONICAL_NAG_MAP.get(nag, nag))
        return rendered_nags

    def render_move(move: MoveNode, force_number: bool = False) -> str:
        parts: list[str] = []
        parts.extend(render_comments(move.comments_before))

        number = move.number
        if not number and (force_number or move.comments_before):
            number = move_number_for(move)

        move_label = " ".join(part for part in [number, move.display_san] if part)
        if move_label:
            parts.append(move_label)

        if move.nags:
            parts.extend(render_nags(move, move.nags))

        parts.extend(render_comments(move.comments_after))
        return " ".join(parts)

    def render_unrecognized(move: MoveNode) -> str:
        label = " ".join(part for part in (move.number, move.display_san, *move.nags) if part)
        return " ".join([*render_comments(move.comments_before), f"{{{label}}}", *render_comments(move.comments_after)])

    def render_line(moves: Sequence[MoveNode]) -> str:
        rendered_parts: list[str] = []
        # Depois de fechar uma variante, o proximo lance da linha principal
        # precisa reafirmar o numero (`) 12... Be6`), senao leitores como o
        # ChessBase podem se perder. Depois de um lance que virou comentario, idem.
        force_number = False

        for move, alternatives in pgn_line(moves):
            if not move.is_valid:
                rendered_parts.append(render_unrecognized(move))
                force_number = True
                continue

            rendered_parts.append(render_move(move, force_number=force_number))
            rendered_parts.extend(f"( {render_line(variation)} )" for variation in alternatives)
            force_number = bool(alternatives)

        return " ".join(rendered_parts)

    movetext = render_line(ast.moves).strip()
    result = result_override or ast.result or "*"
    if movetext:
        return f"{movetext} {result}".strip()
    return result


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


def render_game_pgn(ast: GameAST) -> str:
    def escape_tag_value(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    header_values = dict(ast.headers)
    result = normalize_pgn_result(ast.result or header_values.get("Result") or "*")

    merged_headers = {tag: value for tag, value in STANDARD_PGN_HEADERS}
    extra_headers: list[tuple[str, str]] = []

    for tag, value in ast.headers:
        if tag in merged_headers:
            merged_headers[tag] = value
        elif tag not in {"Result", "SetUp"}:
            extra_headers.append((tag, value))

    merged_headers["Date"] = normalize_pgn_date(merged_headers["Date"])

    # `SetUp` e derivado, nunca copiado: sem isso o PGN sai incoerente com o FEN.
    fen = header_values.get("FEN", "").strip()
    if fen:
        extra_headers.append(("SetUp", "1"))

    header_lines = [f'[{tag} "{escape_tag_value(merged_headers[tag])}"]' for tag, _default in STANDARD_PGN_HEADERS]
    header_lines.append(f'[Result "{escape_tag_value(result)}"]')
    header_lines.extend(f'[{tag} "{escape_tag_value(value)}"]' for tag, value in extra_headers)

    movetext = render_game_movetext(ast, result_override=result, canonical_nags=True)
    return "\n".join(header_lines + ["", movetext])


def render_game_html(ast: GameAST, entries: Sequence[MoveEntry], current_node_id: str | None = None) -> str:
    _by_node_id, by_move_identity = build_entry_maps(entries)

    def render_comments(comments: Sequence[str]) -> str:
        if not comments:
            return ""
        return " ".join(f"<span class='comment'>{{{escape(comment)}}}</span>" for comment in comments)

    def render_move(move: MoveNode) -> str:
        entry = by_move_identity[id(move)]
        move_classes = ["move"]
        if current_node_id == entry.node_id:
            move_classes.append("current")
        if not move.is_valid:
            move_classes.append("invalid")
        elif move.corrected_san:
            move_classes.append("corrected")

        title = ""
        if move.corrected_san:
            title = f"Corrigido: {move.san} -> {move.corrected_san}"
        elif not move.is_valid:
            title = f"Lance inválido: {move.san}"

        label_parts = []
        if move.number:
            label_parts.append(move.number)
        label_parts.append(move.display_san)
        move_label = escape(" ".join(label_parts))

        parts = []
        before_comments = render_comments(move.comments_before)
        if before_comments:
            parts.append(before_comments)

        parts.append(
            f"<a name='{entry.node_id}'></a><a href='move:{entry.node_id}' class='{' '.join(move_classes)}' title='{escape(title)}'>{move_label}</a>"
        )

        if move.nags:
            parts.append(f"<span class='nag'>{escape(''.join(move.nags))}</span>")

        after_comments = render_comments(move.comments_after)
        if after_comments:
            parts.append(after_comments)

        for variation in move.variations:
            variation_html = render_line(variation)
            if variation_html:
                parts.append(f"<span class='variation'>( {variation_html} )</span>")

        return " ".join(part for part in parts if part)

    def render_line(moves: Sequence[MoveNode]) -> str:
        return " ".join(render_move(move) for move in moves if move)

    movetext = render_line(ast.moves)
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
