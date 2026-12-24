"""As tres camadas do dicionario de OCR (SPEC 5.2).

    embutida  ->  minha (global)  ->  deste projeto
    (base)        (do usuario)        (mais especifica, vence)

A ordem tem uma razao pratica: o ruido de OCR de um scanner especifico e do
**usuario** e vale para todos os livros dele; a leitura errada de uma fonte
especifica e do **projeto** e nao deve contaminar os outros. A camada embutida
so carrega o que e verdade em qualquer digitalizacao.

Aqui tambem mora o "aprendiz": `register_acceptance` conta quantas vezes a mesma
correcao ja foi aceita a mao, e na terceira o programa oferece grava-la. Tres e
o numero da SPEC, e a razao e boa -- uma vez e acaso, duas e coincidencia, tres
e o scanner fazendo sempre a mesma coisa.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..core.normalizer import LiveTextNormalizer
from ..core.substitutions import (
    LAYER_GLOBAL,
    LAYER_PROJECT,
    SCOPE_TOKEN,
    Dictionary,
    RuleKey,
    Substitution,
    load_base_dictionary,
    merge_layers,
)
from ..core.tokenizer import PGNTokenizer
from .json_store import load_json, save_json
from .project_service import app_data_dir

logger = logging.getLogger(__name__)

GLOBAL_DICTIONARY_FILE = "dictionary.json"

#: Aceitacoes da mesma correcao antes de o programa oferecer aprende-la.
LEARN_AFTER_ACCEPTANCES = 3


def global_dictionary_path() -> Path:
    return app_data_dir() / GLOBAL_DICTIONARY_FILE


def load_global_dictionary() -> tuple[Dictionary, list[str]]:
    """A camada "meu dicionario", mais o que nao deu para ler dela (R-906).

    Ilegivel, a camada do usuario abre vazia -- como em S-15 --, e o que ele
    corrigiu a mao em todos os livros para de valer. O aviso vem como dado,
    para `DictionaryService` logar e o dialogo do dicionario mostrar.
    """
    return load_json(
        global_dictionary_path(),
        lambda payload: Dictionary.from_payload(payload, LAYER_GLOBAL),
        Dictionary,
        fallback='a camada "meu dicionário" abre vazia nesta sessão',
    )


def save_global_dictionary(dictionary: Dictionary) -> None:
    # Falha fica no log: antes sumia, e um arquivo pela metade voltava como
    # dicionario vazio (S-15).
    save_json(
        global_dictionary_path(),
        {"entries": dictionary.to_list()},
        log=logger,
        failure="Dicionario global nao gravado",
    )


@dataclass
class SubstitutionUse:
    """O que uma substituicao alcanca no texto que esta aberto agora."""

    entry: Substitution
    tokens: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.tokens)


class DictionaryService:
    """Junta as camadas e responde por elas."""

    def __init__(self, locale: str = "pt"):
        self.locale = locale
        # Camada que veio quebrada do disco -- a embutida ou a do usuario -- vai
        # para o log e fica a mao do dialogo do dicionario, que e onde o
        # usuario ve as camadas (R-906). A do projeto nao entra aqui: ela chega
        # pronta pelo `.plez`, por `set_project`.
        self.base, self.base_warnings = load_base_dictionary()
        self.user, self.user_warnings = load_global_dictionary()
        for warning in self.base_warnings + self.user_warnings:
            logger.warning("%s", warning)
        self.project = Dictionary()

    # ------------------------------------------------------------------

    def set_locale(self, locale: str) -> None:
        self.locale = locale

    def set_project(self, dictionary: Dictionary) -> None:
        self.project = dictionary

    def merged(self) -> Dictionary:
        """O que o resolvedor enxerga: a camada mais especifica vence."""
        return merge_layers(self.base, self.user, self.project)

    def layer(self, layer: str) -> Dictionary:
        return {"base": self.base, LAYER_GLOBAL: self.user, LAYER_PROJECT: self.project}[layer]

    # ------------------------------------------------------------------

    def learn(
        self,
        pattern: str,
        replacement: str,
        scope: str = SCOPE_TOKEN,
        layer: str = LAYER_PROJECT,
        note: str = "",
        locales: Sequence[str] = (),
    ) -> list[Substitution]:
        """Grava uma substituicao por idioma em `locales`, na camada pedida, e devolve as entradas.

        A regra aprendida de um alerta vale so no idioma da linha em que ele foi
        lido: a analise so aplica a regra do idioma em que esta lendo.
        """
        entries = [
            Substitution(pattern=pattern, replacement=replacement, scope=scope, locale=locale, layer=layer, note=note)
            for locale in dict.fromkeys(locale for locale in locales if locale) or (self.locale,)
        ]
        target = self.user if layer == LAYER_GLOBAL else self.project
        for entry in entries:
            target = target.with_entry(entry)
        if layer == LAYER_GLOBAL:
            self.user = target
            save_global_dictionary(self.user)
        else:
            self.project = target
        return entries

    def forget(self, key: RuleKey, layer: str) -> None:
        if layer == LAYER_GLOBAL:
            self.user = self.user.without(key)
            save_global_dictionary(self.user)
        elif layer == LAYER_PROJECT:
            self.project = self.project.without(key)
        # A camada embutida nao se apaga: sobrepoe-se com uma entrada de cima.

    def move_to_global(self, key: RuleKey) -> Substitution | None:
        """Promove uma regra do projeto para valer em todos os livros."""
        entry = next((item for item in self.project if item.key == key), None)
        if entry is None:
            return None

        self.project = self.project.without(key)
        # O idioma vai junto: a regra so troca de camada.
        return self.learn(entry.pattern, entry.replacement, entry.scope, LAYER_GLOBAL, entry.note, (entry.locale,))[0]

    # ------------------------------------------------------------------
    # Aprendizado por repeticao
    # ------------------------------------------------------------------

    @staticmethod
    def acceptance_key(raw_text: str, san: str) -> str:
        return f"{raw_text}→{san}"

    @classmethod
    def register_acceptance(cls, counters: dict[str, int], raw_text: str, san: str) -> int:
        """Conta mais uma aceitacao manual desta correcao e devolve o total."""
        key = cls.acceptance_key(raw_text, san)
        counters[key] = counters.get(key, 0) + 1
        return counters[key]

    @staticmethod
    def should_offer_to_learn(times_accepted: int) -> bool:
        return times_accepted == LEARN_AFTER_ACCEPTANCES

    # ------------------------------------------------------------------
    # Teste ao vivo
    # ------------------------------------------------------------------

    def preview(self, text: str, dictionary: Dictionary | None = None) -> dict[RuleKey, SubstitutionUse]:
        """Que tokens do texto atual cada substituicao alcanca.

        E a resposta a pergunta que a SPEC chama de "teste ao vivo": antes de
        gravar uma regra, ver **onde ela pega** neste livro. O texto passa pelo
        mesmo tokenizador da analise, entao o que aparece aqui e exatamente o
        que o resolvedor vai ver.
        """
        source = dictionary if dictionary is not None else self.merged()
        uses = {entry.key: SubstitutionUse(entry=entry) for entry in source.for_locale(self.locale)}
        if not uses or not text.strip():
            return uses

        normalized = LiveTextNormalizer(locale=self.locale).normalize_with_mapping(text)
        tokens = [
            token.value for token in PGNTokenizer().tokenize(normalized) if token.type in {"MOVE_CANDIDATE", "SAN_MOVE"}
        ]

        for token in tokens:
            for use in uses.values():
                if use.entry.apply(token) is not None:
                    use.tokens.append(token)

        return uses
