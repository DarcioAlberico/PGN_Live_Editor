"""O modelo de OCR nao vai dentro do pacote instalavel (R-807, O-13 da auditoria).

O `piece_classifier.pt` tem 8,8 MB. Enquanto ele estava no `package-data`, todo
wheel do programa carregava os pesos -- inclusive o de quem instala so o editor de
texto, que nunca abre o OCR. O arquivo continua no repositorio e continua indo
dentro do `.exe`; o que ele nao faz mais e viajar no pacote que o `pip` instala.

Quem instala por wheel aponta o modelo com `PGN_DIAGRAM_OCR_MODEL`, e o
diagnostico diz isso quando o arquivo nao esta onde o programa procura
(`tests/test_diagnostics.py`).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import _isolation  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _package_data() -> list[str]:
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as handle:
        config = tomllib.load(handle)
    return list(config["tool"]["setuptools"]["package-data"]["pgn_live_editor"])


def test_the_installable_package_does_not_carry_the_weights():
    weights = [pattern for pattern in _package_data() if pattern.endswith(".pt")]
    assert weights == [], (
        f"{weights} no package-data poe os 8,8 MB do modelo em todo wheel. "
        "O modelo vai no repositorio e no exe, nao no pacote instalavel (R-807)."
    )


def test_the_installable_package_still_carries_the_json_data():
    """`substitutions.json` e `header_templates.json` sao lidos em tempo de execucao."""
    assert "data/*.json" in _package_data()

