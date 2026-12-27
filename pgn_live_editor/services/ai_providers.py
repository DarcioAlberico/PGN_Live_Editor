"""Provedores de IA: o modelo local (Ollama, LM Studio) e, so por opcao explicita, o Claude.

O dono decidiu (Fase 78) que o texto do livro so sai da maquina quando ele pede na
linha de comando. Por isso a regra mora aqui, e nao em quem chama:

- o padrao gravado (`ia.json`) so aceita provedor **local**; um `ia.json` editado a
  mao com `claude` volta ao padrao local, com aviso no log;
- o Claude entra so quando o nome dele chega explicito (`--provedor claude`), e o
  provedor diz que e nuvem (`cloud`), para quem chama avisar o que vai sair.

Os dois servidores locais falam a API de chat no formato da OpenAI
(`/v1/chat/completions`, `/v1/models`): o Ollama e o LM Studio expoem a mesma rota,
entao um cliente so serve aos dois, pela `urllib`, sem dependencia nova. O Claude e a
CLI dele (`claude -p`), na assinatura do dono, sem chave de API: roda sem ferramentas,
sem MCP e sem gravar sessao, numa pasta temporaria, para que a pergunta seja so a
pergunta.

Nenhum provedor decide legalidade de lance: quem pergunta confere a resposta no
python-chess (Fase 80).
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Protocol

from .executables import which_executable
from .json_store import load_logged, save_json
from .project_service import app_data_dir
from .schemas import from_payload

logger = logging.getLogger(__name__)

LOCAL_PROVIDERS = ("ollama", "lmstudio")
CLOUD_PROVIDERS = ("claude",)
PROVIDERS = (*LOCAL_PROVIDERS, *CLOUD_PROVIDERS)
PROVIDER_LABELS = {"ollama": "Ollama", "lmstudio": "LM Studio", "claude": "Claude"}

AI_SETTINGS_FILE = "ia.json"
#: Os apelidos de modelo que a CLI do Claude aceita em `--model`.
CLAUDE_MODELS = ("sonnet", "opus", "haiku")

#: O teste de conexao: texto inventado, que pode ir a qualquer provedor.
CHECK_SYSTEM = "Você responde só com JSON, sem texto em volta."
CHECK_PROMPT = 'Responda exatamente com o JSON {"ok": true}.'


class AiError(Exception):
    """O provedor nao respondeu, ou respondeu o que nao serve; a mensagem vai para a pessoa."""


class AiUnavailable(AiError):
    """O erro que a proxima pergunta repetiria: servidor fechado, CLI ausente, pedido recusado."""


@dataclass(frozen=True)
class AiSettings:
    """O provedor local padrao e o que cada provedor precisa para ser chamado."""

    provider: str = "ollama"
    model: str = "gemma4:e2b-it-qat"
    ollama_url: str = "http://localhost:11434"
    lmstudio_url: str = "http://localhost:1234"
    claude_model: str = "sonnet"
    timeout_s: int = 180
    #: Teto da resposta. Modelo que raciocina antes de responder gasta daqui tambem.
    max_tokens: int = 1024
    #: `reasoning_effort` mandado ao servidor local; vazio nao manda nada. O padrao
    #: `none` desliga o raciocinio: o gemma4 do Ollama gastava os 1024 tokens pensando
    #: numa pergunta de lance, e o gemma-4-12b do LM Studio levava 41 s em vez de 11.
    local_reasoning: str = "none"

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "ollama_url": self.ollama_url,
            "lmstudio_url": self.lmstudio_url,
            "claude_model": self.claude_model,
            "timeout_s": self.timeout_s,
            "max_tokens": self.max_tokens,
            "local_reasoning": self.local_reasoning,
        }

    @classmethod
    def from_dict(cls, payload: object) -> AiSettings:
        """Campo a campo (S-07); provedor da nuvem nao vira padrao."""
        base = cls()
        settings, warnings = from_payload(cls, payload, source=AI_SETTINGS_FILE)
        for warning in warnings:
            logger.warning("%s", warning)
        if settings.provider not in LOCAL_PROVIDERS:
            logger.warning(
                "%s: provedor %r não vale como padrão; a nuvem só entra com --provedor na linha de comando",
                AI_SETTINGS_FILE,
                settings.provider,
            )
            settings = replace(settings, provider=base.provider, model=base.model)
        return replace(
            settings,
            timeout_s=settings.timeout_s if settings.timeout_s > 0 else base.timeout_s,
            max_tokens=settings.max_tokens if settings.max_tokens > 0 else base.max_tokens,
        )

    def url_for(self, provider: str) -> str:
        return self.ollama_url if provider == "ollama" else self.lmstudio_url


def load_ai_settings() -> AiSettings:
    return load_logged(
        app_data_dir() / AI_SETTINGS_FILE,
        AiSettings.from_dict,
        AiSettings,
        fallback="vale o provedor local padrão",
        log=logger,
    )


def save_ai_settings(settings: AiSettings) -> None:
    if settings.provider not in LOCAL_PROVIDERS:
        raise ValueError(f"só provedor local vira padrão, não {settings.provider!r}")
    save_json(app_data_dir() / AI_SETTINGS_FILE, settings.to_dict(), log=logger, failure="ia.json não gravado")


@dataclass(frozen=True)
class AiAnswer:
    provider: str
    model: str
    text: str
    seconds: float


class Provider(Protocol):
    name: str
    model: str
    cloud: bool

    def ask(self, system: str, prompt: str) -> AiAnswer: ...

    def models(self) -> list[str]: ...


Opener = Callable[..., Any]


class LocalServer:
    """Ollama ou LM Studio pela rota de chat no formato da OpenAI."""

    cloud = False

    def __init__(
        self,
        name: str,
        url: str,
        model: str,
        *,
        timeout_s: int,
        max_tokens: int,
        reasoning: str = "",
        opener: Opener = urllib.request.urlopen,
    ):
        self.name = name
        self.url = url.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.reasoning = reasoning
        self._open = opener

    @property
    def label(self) -> str:
        return PROVIDER_LABELS[self.name]

    def _call(self, path: str, body: dict[str, object] | None = None) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"})
        try:
            with self._open(request, timeout=self.timeout_s) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            # 4xx (menos o 429, que passa) e pedido ou modelo errado: o proximo daria o mesmo.
            kind = AiUnavailable if 400 <= exc.code < 500 and exc.code != 429 else AiError
            raise kind(f"O {self.label} recusou o pedido (HTTP {exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise AiUnavailable(f"O {self.label} não respondeu em {self.url} ({exc.reason}). Ele está aberto?") from exc
        except TimeoutError as exc:
            raise AiError(f"O {self.label} não respondeu em {self.timeout_s} s.") from exc
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise AiError(f"O {self.label} respondeu algo que não é JSON: {raw[:200]!r}") from exc
        if not isinstance(payload, dict):
            raise AiError(f"O {self.label} respondeu um JSON fora do formato esperado.")
        return payload

    def models(self) -> list[str]:
        entries = self._call("/v1/models").get("data")
        return [str(entry["id"]) for entry in entries or [] if isinstance(entry, dict) and "id" in entry]

    def ask(self, system: str, prompt: str) -> AiAnswer:
        if not self.model:
            raise AiError(
                f"Diga o modelo do {self.label} com --modelo; `ia modelos --provedor {self.name}` lista os que ele tem."
            )
        body: dict[str, object] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.reasoning:
            body["reasoning_effort"] = self.reasoning
        started = time.perf_counter()
        payload = self._call("/v1/chat/completions", body)
        seconds = time.perf_counter() - started
        try:
            choice = payload["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise AiError(f"O {self.label} respondeu sem a mensagem do modelo.") from exc
        if not text.strip():
            if choice.get("finish_reason") == "length":
                raise AiError(
                    f"O modelo {self.model} gastou os {self.max_tokens} tokens da resposta pensando e não "
                    f"respondeu: use um modelo que não raciocina antes, ou aumente max_tokens em {AI_SETTINGS_FILE}."
                )
            raise AiError(f"O modelo {self.model} devolveu uma resposta vazia.")
        return AiAnswer(self.name, self.model, text, seconds)


Runner = Callable[..., subprocess.CompletedProcess[str]]


class ClaudeCli:
    """A CLI do Claude (`claude -p`), na assinatura de quem a instalou."""

    name = "claude"
    cloud = True
    label = PROVIDER_LABELS["claude"]

    def __init__(self, model: str, *, timeout_s: int, executable: str = "", run: Runner = subprocess.run):
        self.model = model
        self.timeout_s = timeout_s
        self._executable = executable
        self._run = run

    def models(self) -> list[str]:
        return list(CLAUDE_MODELS)

    def _argv(self, system: str) -> list[str]:
        executable = self._executable or which_executable("claude")
        if not executable:
            raise AiUnavailable("A CLI do Claude (`claude`) não está no PATH.")
        return [
            executable,
            "-p",
            "--output-format",
            "json",
            "--model",
            self.model,
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--system-prompt",
            system,
        ]

    def ask(self, system: str, prompt: str) -> AiAnswer:
        argv = self._argv(system)
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="pgn-live-editor-ia-") as scratch:
            try:
                done = self._run(
                    argv,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout_s,
                    cwd=scratch,
                )
            except subprocess.TimeoutExpired as exc:
                raise AiError(f"O Claude não respondeu em {self.timeout_s} s.") from exc
            except OSError as exc:
                raise AiUnavailable(f"Não deu para rodar a CLI do Claude: {exc}") from exc
        seconds = time.perf_counter() - started
        try:
            payload = json.loads(done.stdout)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            detail = (done.stderr or done.stdout).strip()[-300:] or f"código de saída {done.returncode}"
            raise AiError(f"A CLI do Claude falhou: {detail}")
        text = str(payload.get("result") or "")
        if done.returncode != 0 or payload.get("is_error"):
            raise AiError(f"O Claude não respondeu: {text or payload.get('subtype') or done.returncode}")
        if not text.strip():
            raise AiError("O Claude devolveu uma resposta vazia.")
        return AiAnswer(self.name, self.model, text, seconds)


def make_provider(name: str, settings: AiSettings, model: str = "") -> Provider:
    """O provedor `name` com o modelo pedido, ou o gravado para ele (vazio se nao ha: so lista)."""
    if name == "claude":
        return ClaudeCli(model or settings.claude_model, timeout_s=settings.timeout_s)
    if name not in LOCAL_PROVIDERS:
        raise AiError(f"Provedor desconhecido: {name}. Os que existem: {', '.join(PROVIDERS)}.")
    chosen = model or (settings.model if name == settings.provider else "")
    return LocalServer(
        name,
        settings.url_for(name),
        chosen,
        timeout_s=settings.timeout_s,
        max_tokens=settings.max_tokens,
        reasoning=settings.local_reasoning,
    )


def extract_json(text: str) -> dict[str, Any]:
    """O objeto JSON da resposta, do primeiro `{` ao ultimo `}`: sai de ```json ... ``` e de frase em volta."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0:
        raise AiError(f"A resposta não traz um objeto JSON: {text[:200]!r}")
    try:
        payload = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise AiError(f"A resposta traz um JSON quebrado: {text[:200]!r}") from exc
    if not isinstance(payload, dict):
        raise AiError(f"A resposta não traz um objeto JSON: {text[:200]!r}")
    return payload


def check_connection(provider: Provider) -> AiAnswer:
    """Faz a pergunta do teste e confere que o JSON pedido voltou."""
    answer = provider.ask(CHECK_SYSTEM, CHECK_PROMPT)
    if extract_json(answer.text).get("ok") is not True:
        raise AiError(f"O modelo respondeu, mas não o JSON pedido: {answer.text[:200]!r}")
    return answer
