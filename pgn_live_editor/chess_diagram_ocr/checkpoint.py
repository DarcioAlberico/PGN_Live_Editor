"""Leitura do checkpoint do classificador de peças, com os metadados gravados no treino.

O treino mora no projeto de origem (ChessVisionOFF); aqui só se carrega o modelo para
inferência. A escrita do checkpoint e os utilitários de treino que vieram junto na
cópia foram removidos por não terem uso neste programa (R-008 do docs/ROADMAP_V3.md).
Dois formatos são aceitos: `{"model_state": ..., "metadata": ...}` (formato 2) e o
dicionário de pesos cru (formato 1, legado).
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHECKPOINT_FORMAT = 2
"""1 = `{"model_state": ...}` cru (pré-Fase 5). 2 = com metadados."""

BUNDLED_MODEL_SHA256 = "fccd0097537319a228ca48112967cd2698af76af61116b7b7ec32d42a1de10fd"
"""sha256 de `models/piece_classifier.pt`, o modelo que acompanha o programa (R-507).

Trocar o modelo embutido exige trocar este valor junto: sem isso o arquivo novo e
recusado como qualquer outro de fora.

**O valor anterior era `a907f610...`**, o checkpoint de 4.117 amostras e `augment_version`
`aug0`. O de agora tem 15.431 amostras e `augx`, e e o do ChessVisionOFF treinado depois de
as casas marcadas entrarem no conjunto: a estrela impressa sobre a casa, que o modelo antigo
lia como bispo preto, agora le como casa vazia. Mesma arquitetura (`cnn-gray-64-linear`),
mesmo formato (2), mesmas 13 classes **na mesma ordem** -- conferido contra
`config.PIECE_CLASSES`, porque nada no codigo compara as duas e uma ordem diferente carregaria
sem erro e erraria toda FEN com confianca alta."""


class CheckpointRefused(ValueError):
    """O `.pt` nao foi carregado: conteudo nao confirmado, ou nao e so pesos.

    E `ValueError` para que quem ja trata checkpoint invalido trate este tambem."""


@dataclass(frozen=True)
class Checkpoint:
    """Um checkpoint carregado, com os metadados separados dos pesos."""

    state: dict[str, Any]
    path: Path
    metadata: dict[str, Any] = field(default_factory=dict)
    temperature: float = 1.0
    """Temperatura da calibração (S-28). 1,0 significa não calibrado."""

    sha256: str = ""
    """sha256 dos bytes que o torch carregou -- os mesmos que a R-507 conferiu (R-504)."""

    @property
    def is_legacy(self) -> bool:
        """Checkpoint sem metadados: gravado antes da Fase 5.

        Continua carregando para inferência de propósito -- `piece_classifier_baseline.pt`
        é a única forma de reproduzir os números do BASELINE.md, e recusá-lo tornaria o
        baseline do projeto inverificável. O que ele **não** pode fazer é ser retomado
        para treino, porque aí a arquitetura precisa ser conhecida.
        """
        return int(self.metadata.get("checkpoint_format", 1)) < CHECKPOINT_FORMAT

    @property
    def arch_version(self) -> str:
        return str(self.metadata.get("arch_version", ""))

    @property
    def class_names(self) -> list[str]:
        names = self.metadata.get("class_names")
        return list(names) if names else []

    @property
    def best_metric(self) -> float | None:
        value = self.metadata.get("best_metric")
        return float(value) if value is not None else None


def _load_raw(data: bytes, path: Path, *, map_location: str) -> Any:
    # `import torch` aqui dentro, e não no topo: este módulo não usa torch em NENHUM escopo
    # de módulo (medido: 0 usos), e o topo dele é o que faz `qt/janela.py` exigir torch para
    # abrir -- pela cadeia qt.campo -> field_eval -> checkpoint. Um import dentro de função
    # custa uma consulta a `sys.modules` por chamada, e `torch.load` sozinho custa cinco
    # ordens de grandeza mais do que isso.
    import torch

    # So pesos, sem segunda tentativa (O-07). A antiga recaia no pickle completo a
    # qualquer `TypeError`, e um `.pt` montado para falhar assim executava codigo.
    try:
        return torch.load(io.BytesIO(data), map_location=map_location, weights_only=True)
    except Exception as exc:
        raise CheckpointRefused(f"{path} nao carrega como pesos puros (weights_only): {exc}") from exc


def _require_confirmed(path: Path, actual: str, confirmed_sha256: str | None) -> None:
    """Sem confirmacao, so carrega o conteudo do modelo embutido.

    A confianca vai no conteudo e nao no caminho: o sha256 confirmado pelo usuario
    deixa de valer se o arquivo mudar depois da confirmacao.
    """
    accepted = {BUNDLED_MODEL_SHA256}
    if confirmed_sha256:
        accepted.add(confirmed_sha256.strip().lower())
    if actual in accepted:
        return
    raise CheckpointRefused(
        f"{path} nao e o modelo embutido (sha256 {actual[:16]}) "
        f"nem um modelo confirmado pelo usuario. Um modelo de fora so carrega com a "
        f"confirmacao do sha256 dele."
    )


def load_checkpoint(path: Path, *, map_location: str = "cpu", confirmed_sha256: str | None = None) -> Checkpoint:
    """Le um checkpoint .pt nos dois formatos em uso.

    `confirmed_sha256` e o sha256 que o usuario confirmou para um modelo de fora;
    sem ele, so o modelo embutido carrega (R-507).
    """
    path = Path(path)
    # Uma leitura so: o sha256 conferido e o dos bytes que o torch carrega, e e ele que
    # identifica o modelo na proveniencia de cada diagrama (R-504).
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CheckpointRefused(f"{path} nao pode ser lido: {exc}") from exc
    sha256 = hashlib.sha256(data).hexdigest()
    _require_confirmed(path, sha256, confirmed_sha256)
    raw = _load_raw(data, path, map_location=map_location)

    if isinstance(raw, dict) and "model_state" in raw:
        state = raw["model_state"]
        metadata = dict(raw.get("metadata") or {})
        stored = raw.get("temperature", metadata.get("temperature"))
        temperature = 1.0 if stored is None else float(stored)
    else:
        state = raw
        metadata = {}
        temperature = 1.0

    if not isinstance(state, dict):
        raise ValueError(f"Checkpoint inválido em {path}: esperado dict de pesos, obtido {type(state).__name__}.")

    if temperature <= 0:
        raise ValueError(f"Temperatura inválida em {path}: {temperature}. Deve ser positiva.")

    return Checkpoint(state=state, path=path, metadata=metadata, temperature=temperature, sha256=sha256)


def load_state_dict(path: Path, *, map_location: str) -> dict[str, Any]:
    """Compatibilidade: só os pesos. Prefira `load_checkpoint`."""
    return load_checkpoint(Path(path), map_location=map_location).state
