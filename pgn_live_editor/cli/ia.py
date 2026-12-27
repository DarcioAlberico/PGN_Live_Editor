"""O comando `ia`."""

from __future__ import annotations

import argparse
from dataclasses import replace
from typing import TYPE_CHECKING, TextIO

from .base import EXIT_OK, EXIT_PROBLEMS, CliError
from .output import _emit

if TYPE_CHECKING:
    from ..services.ai_providers import AiSettings, Provider


def _ia_provider(args: argparse.Namespace, err: TextIO) -> tuple[AiSettings, Provider]:
    from ..services.ai_providers import PROVIDER_LABELS, load_ai_settings, make_provider

    settings = load_ai_settings()
    provider = make_provider(args.provedor or settings.provider, settings, args.modelo or "")
    if provider.cloud and args.acao == "testar":
        label = PROVIDER_LABELS[provider.name]
        print(f"Vai para a nuvem ({label}, modelo {provider.model}): só a pergunta de teste.", file=err, flush=True)
    return settings, provider


def cmd_ia(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Testa a conexao com um provedor de IA ou lista os modelos dele."""
    from ..services.ai_providers import (
        LOCAL_PROVIDERS,
        PROVIDER_LABELS,
        AiError,
        check_connection,
        save_ai_settings,
    )

    if args.salvar and (args.acao != "testar" or (args.provedor or "ollama") not in LOCAL_PROVIDERS):
        raise CliError("--salvar vale só com `ia testar` e provedor local: a nuvem não vira padrão.")
    payload: dict[str, object] = {"comando": "ia", "acao": args.acao}
    try:
        settings, provider = _ia_provider(args, err)
        payload.update(provedor=provider.name, modelo=provider.model, nuvem=provider.cloud)
        label = f"{PROVIDER_LABELS[provider.name]} ({provider.model})"
        if args.acao == "modelos":
            models = provider.models()
            payload["modelos"] = models
            lines = [*models, f"{len(models)} modelo(s) em {PROVIDER_LABELS[provider.name]}"]
        else:
            answer = check_connection(provider)
            payload["segundos"] = round(answer.seconds, 1)
            lines = [f"{label} respondeu em {answer.seconds:.1f} s: conexão ok"]
            if args.salvar:
                save_ai_settings(replace(settings, provider=provider.name, model=provider.model))
                lines.append(f"{label} gravado como padrão")
    except AiError as exc:
        payload.update(ok=False, erro=str(exc))
        _emit(out, args.json, payload, [])
        print(f"erro: {exc}", file=err)
        return EXIT_PROBLEMS
    payload["ok"] = True
    _emit(out, args.json, payload, lines)
    return EXIT_OK
