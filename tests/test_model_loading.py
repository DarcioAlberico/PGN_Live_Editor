"""Carga segura do classificador de pecas (R-507, O-07 da docs/AUDITORIA_2026-11.md).

Tres regras, todas no `checkpoint.load_checkpoint`:

- so pesos (`weights_only=True`), sem recair no pickle completo quando falha;
- sem confirmacao, so carrega o conteudo do modelo embutido (sha256 gravado);
- um modelo de fora carrega com o sha256 que o usuario confirmou, e so com ele.

Os testes que montam `.pt` de verdade precisam de torch e pulam sem ele; a recusa de
arquivo nao confirmado acontece antes do torch e roda em qualquer ambiente.
"""

from __future__ import annotations

import collections
import hashlib
import importlib.util
import os
import pickle
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import pytest

from pgn_live_editor.chess_diagram_ocr.checkpoint import (
    BUNDLED_MODEL_SHA256,
    CheckpointRefused,
    load_checkpoint,
)
from pgn_live_editor.chess_diagram_ocr.config import DEFAULT_MODEL_PATH

needs_torch = pytest.mark.skipif(importlib.util.find_spec("torch") is None, reason="torch nao instalado")
needs_bundled_model = pytest.mark.skipif(not DEFAULT_MODEL_PATH.exists(), reason="modelo embutido ausente")


class _WritesMarker:
    """Unpickling disto executa codigo: cria o arquivo-marcador."""

    def __init__(self, marker: Path) -> None:
        self.marker = marker

    def __reduce__(self):
        return (exec, (f"open({str(self.marker)!r}, 'w').close()",))


class _TypeErrorInRestrictedUnpickler:
    """`OrderedDict` com estado `(None, {...})`.

    O pickle completo aceita (vira atributo); o unpickler restrito do torch tenta
    `__dict__.update(estado)` e levanta `TypeError` -- exatamente o erro que fazia a
    carga antiga tentar de novo sem `weights_only`.
    """

    def __reduce__(self):
        return (collections.OrderedDict, (), (None, {"x": 1}))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_unconfirmed_external_file_is_refused_without_being_unpickled(tmp_path: Path):
    marker = tmp_path / "executou.txt"
    malicious = tmp_path / "modelo.pt"
    malicious.write_bytes(pickle.dumps({"model_state": {}, "carga": _WritesMarker(marker)}))

    with pytest.raises(CheckpointRefused):
        load_checkpoint(malicious)

    assert not marker.exists()


@needs_torch
def test_malicious_pickle_is_refused_even_when_confirmed(tmp_path: Path):
    import torch

    marker = tmp_path / "executou.txt"
    malicious = tmp_path / "modelo.pt"
    torch.save(
        {"model_state": {}, "gatilho": _TypeErrorInRestrictedUnpickler(), "carga": _WritesMarker(marker)},
        malicious,
    )

    # A variavel faz o torch.load sem `weights_only` explicito usar o pickle completo:
    # e o ambiente em que a recaida antiga executava a carga.
    with mock.patch.dict(os.environ, {"TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1"}):
        with pytest.raises(CheckpointRefused):
            load_checkpoint(malicious, confirmed_sha256=_sha256(malicious))

    assert not marker.exists()

    # Controle: o arquivo executa codigo de verdade quando lido sem `weights_only`.
    torch.load(malicious, weights_only=False)
    assert marker.exists()


@needs_torch
def test_external_weights_need_the_confirmed_sha256(tmp_path: Path):
    import torch

    external = tmp_path / "externo.pt"
    torch.save({"model_state": {"w": torch.zeros(2)}, "metadata": {}}, external)
    confirmed = _sha256(external)

    with pytest.raises(CheckpointRefused):
        load_checkpoint(external)
    assert list(load_checkpoint(external, confirmed_sha256=confirmed).state) == ["w"]

    # O checkpoint diz de que bytes veio: e o sha256 que vai para cada diagrama (R-504).
    assert load_checkpoint(external, confirmed_sha256=confirmed).sha256 == confirmed

    # O arquivo mudou depois da confirmacao: a confirmacao nao vale para o conteudo novo.
    torch.save({"model_state": {"w": torch.ones(2)}, "metadata": {}}, external)
    with pytest.raises(CheckpointRefused):
        load_checkpoint(external, confirmed_sha256=confirmed)


@needs_bundled_model
def test_bundled_model_matches_the_recorded_sha256():
    assert _sha256(DEFAULT_MODEL_PATH) == BUNDLED_MODEL_SHA256


@needs_torch
@needs_bundled_model
def test_ocr_service_loads_bundled_model_and_external_only_when_confirmed(tmp_path: Path):
    import torch

    from pgn_live_editor.chess_diagram_ocr.service import OcrService

    with OcrService().model_session() as (model, _device):
        assert model is not None

    # Os mesmos pesos regravados em outro arquivo: conteudo de fora, sha256 diferente.
    external = tmp_path / "externo.pt"
    torch.save(torch.load(DEFAULT_MODEL_PATH, map_location="cpu", weights_only=True), external)
    assert _sha256(external) != BUNDLED_MODEL_SHA256

    with pytest.raises(CheckpointRefused):
        with OcrService(model_path=external).model_session():
            pass
    with OcrService(model_path=external, confirmed_sha256=_sha256(external)).model_session() as (model, _device):
        assert model is not None
