"""O comando `cabecalhos`, e o padrao de cabecalho que o `converter` tambem le."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO, cast

from ..core.header_patterns import (
    HeaderPattern,
    HeaderPatternError,
    PatternLine,
    SuggestedLine,
    document_lines,
    pattern_to_json,
    patterns_from_json,
    scan_text,
    suggest_pattern,
)
from ..core.pgn_headers import tags_on_one_line
from .base import AUTO_LOCALE, EXIT_OK, EXIT_PROBLEMS, CliError
from .output import _emit
from .reading import read_document


def load_patterns(path: Path) -> list[HeaderPattern]:
    """Os padroes de cabecalho de um `.json`, ou os gravados num projeto `.plez`."""
    if not path.is_file():
        raise CliError(f"Arquivo de padrão não encontrado: {path}")
    if path.suffix.lower() == ".plez":
        from ..services.project_service import header_patterns_of, load_project

        patterns, problems = header_patterns_of(load_project(path).state)
        if problems:
            raise CliError(" ".join(problems))
        if not patterns:
            raise CliError(f"O projeto {path.name} não tem padrão de cabeçalho gravado.")
        return patterns
    try:
        return patterns_from_json(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise CliError(f"{path}:{exc.lineno}: não é JSON ({exc.msg}).") from exc
    except HeaderPatternError as exc:
        raise CliError(f"{path}: {exc}") from exc


def _patterns(args: argparse.Namespace, *, required: bool) -> list[HeaderPattern]:
    """O padrao do arquivo (`--padrao-cabecalho`) ou o escrito na linha de comando (`--linha`)."""
    path, lines = args.padrao_cabecalho, args.linhas or []
    if path and lines:
        raise CliError("Use --padrao-cabecalho ou --linha/--opcional, não os dois.")
    if path:
        return load_patterns(Path(path))
    if lines:
        try:
            return [HeaderPattern(lines=tuple(PatternLine(text, optional=optional) for text, optional in lines))]
        except HeaderPatternError as exc:
            raise CliError(str(exc)) from exc
    if required:
        raise CliError("Diga o padrão: --padrao-cabecalho ARQUIVO, ou uma --linha por linha do cabeçalho.")
    return []


def _example_range(value: str, total: int) -> tuple[int, int]:
    """`N-M` (ou `N`), contado de 1 e com as duas pontas: o indice da primeira linha e o fim, contados de 0."""
    first, _, last = value.partition("-")
    try:
        start, end = int(first), int(last or first)
    except ValueError as exc:
        raise CliError(f"--exemplo pede as linhas do cabeçalho como N-M: {value!r}") from exc
    if not 1 <= start <= end <= total:
        raise CliError(f"--exemplo {value}: o texto tem {total} linha(s).")
    return start - 1, end


def _suggested_pattern(
    args: argparse.Namespace, text: str, text_lines: list[str], err: TextIO
) -> tuple[HeaderPattern, dict[str, object]]:
    """O padrao sugerido para as linhas de `--exemplo`: pela regra e, com `--ia`, melhorado pela IA."""
    start, end = _example_range(args.exemplo, len(text_lines))
    example = text_lines[start:end]
    rule = suggest_pattern(example)
    lines, from_ai = rule, [False] * len(rule)
    notes: Sequence[str] = ()
    payload: dict[str, object] = {"exemplo": [start + 1, end]}
    if args.ia:
        from ..services.ai_header_pattern import MAX_OTHERS, ask_header_pattern, near_miss_headers
        from ..services.ai_providers import PROVIDER_LABELS, AiError, load_ai_settings, make_provider

        settings = load_ai_settings()
        provider = make_provider(args.provedor or settings.provider, settings, args.modelo or "")
        others: list[list[str]] = []
        try:
            others = near_miss_headers(text, _rule_pattern(rule), start, len(example))[:MAX_OTHERS]
        except HeaderPatternError:
            pass
        if provider.cloud:
            print(
                f"Vai para a nuvem ({PROVIDER_LABELS[provider.name]}, modelo {provider.model}): as {len(example)} "
                f"linha(s) do exemplo e {len(others)} cabeçalho(s) parecido(s) do livro.",
                file=err,
                flush=True,
            )
        payload.update(provedor=provider.name, modelo=provider.model, nuvem=provider.cloud)
        try:
            result = ask_header_pattern(provider, example, others, rule)
        except AiError as exc:
            payload["erro_ia"] = str(exc)
            print(f"A IA não ajudou: {exc} Fica a sugestão da regra.", file=err, flush=True)
        else:
            lines, from_ai, notes = result.lines, list(result.from_ai), result.notes
            payload["segundos"] = round(result.seconds, 1)
    payload.update(
        linhas=[{"impressa": line.printed.strip(), "padrao": line.text, "opcional": line.optional} for line in lines],
        da_ia=[number for number, ai in enumerate(from_ai, start=1) if ai],
        notas=list(notes),
    )
    try:
        return _rule_pattern(lines), payload
    except HeaderPatternError as exc:
        raise CliError(
            f"A sugestão para --exemplo {args.exemplo} não vale: {exc} Escreva o padrão com --linha."
        ) from exc


def _rule_pattern(lines: Sequence[SuggestedLine]) -> HeaderPattern:
    return HeaderPattern(lines=tuple(PatternLine(line.text, optional=line.optional) for line in lines if line.text))


def _suggestion_lines(suggestion: dict[str, object]) -> list[str]:
    """O padrao sugerido, uma linha por linha impressa, para a pessoa copiar ou corrigir."""
    shown = ["Padrão sugerido:"]
    from_ai = set(cast("list[int]", suggestion.get("da_ia") or []))
    for number, line in enumerate(cast("list[dict[str, object]]", suggestion["linhas"]), start=1):
        mark = " (IA)" if number in from_ai else ""
        optional = " (opcional)" if line["opcional"] else ""
        shown.append(f"  {line['impressa']!s:40}  {line['padrao'] or '(fora do padrão)'}{optional}{mark}")
    shown += [f"  {note}" for note in cast("list[str]", suggestion.get("notas") or [])]
    if suggestion.get("erro_ia"):
        shown.append(f"  A IA não ajudou: {suggestion['erro_ia']}")
    return shown


def cmd_cabecalhos(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """A previa do padrao de cabecalho: os blocos que ele le no livro, e os que quase casaram."""
    from ..services.project_service import load_project, save_project

    source = Path(args.entrada)
    document = read_document(source, AUTO_LOCALE, err)
    text_lines = document_lines(document.text)
    suggestion: dict[str, object] | None = None
    if args.exemplo:
        if args.padrao_cabecalho or args.linhas:
            raise CliError("Use --exemplo ou o padrão escrito (--padrao-cabecalho, --linha), não os dois.")
        pattern, suggestion = _suggested_pattern(args, document.text, text_lines, err)
        patterns = [pattern]
    else:
        if args.ia:
            raise CliError("--ia sugere o padrão a partir de um exemplo: diga as linhas dele com --exemplo N-M.")
        patterns = _patterns(args, required=True)
    scan = scan_text(document.text, patterns)

    saved = None
    if args.gravar:
        target = Path(args.gravar)
        if target.suffix.lower() != ".plez" or not target.is_file():
            raise CliError(f"--gravar pede um projeto .plez que já existe: {target}")
        project = load_project(target)
        project.state.header_patterns = [pattern_to_json(pattern) for pattern in patterns]
        saved = save_project(project, target)

    payload: dict[str, object] = {
        "comando": "cabecalhos",
        "entrada": str(source),
        "padroes": [pattern_to_json(pattern) for pattern in patterns],
        "sugestao": suggestion,
        "blocos": [
            {"linha": match.start + 1, "linhas": match.end - match.start, "cabecalhos": match.headers}
            for match in scan.matches
        ],
        "quase": [
            {
                "linha": miss.start + 1,
                "linha_que_falhou": miss.failed_line + 1,
                "linha_do_padrao": miss.pattern_line,
                "texto": text_lines[miss.failed_line] if miss.failed_line < len(text_lines) else "",
            }
            for miss in scan.misses
        ],
        "gravado_em": str(saved) if saved else None,
    }
    lines = _suggestion_lines(suggestion) if suggestion else []
    lines += [f"{source}:{match.start + 1}: {tags_on_one_line(match.headers, ' | ')}" for match in scan.matches]
    for miss in scan.misses:
        shown = text_lines[miss.failed_line].strip() if miss.failed_line < len(text_lines) else ""
        lines.append(f"{source}:{miss.failed_line + 1}: quase: a linha {miss.pattern_line} do padrão não leu «{shown}»")
    lines.append(f"{len(scan.matches)} bloco(s) lido(s) pelo padrão, {len(scan.misses)} quase")
    if saved:
        lines.append(f"Padrão gravado no projeto {saved}")
    _emit(out, args.json, payload, lines)
    return EXIT_OK if scan.matches else EXIT_PROBLEMS
