"""De onde saiu cada parte do FEN de um diagrama lido (R-504, SPEC v3 6.3).

O servico monta um registro destes por diagrama e ele viaja sem reconstrucao ate o
projeto: o adaptador nao recompoe o FEN (O-03) e o `.plez` grava estes mesmos campos.
Sem numpy nem torch, para o editor ler e gravar o registro sem o extra do OCR.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Literal, cast

CastlingSource = Literal["text", "inferred", "none"]
"""`text`: o livro declarou o roque. `inferred`: so a posicao o permite, e por isso ele fica
fora do FEN ate alguem confirmar (O-04). `none`: nenhum roque cabe nesta posicao."""

_CASTLING_SOURCES: frozenset[str] = frozenset(("text", "inferred", "none"))


def fen_castling(castling: str, source: CastlingSource) -> str:
    """O campo de roque que vai no FEN: o inferido nao entra antes da confirmacao (O-04)."""
    return "-" if source == "inferred" else castling


@dataclass(frozen=True)
class DiagramProvenance:
    """Um diagrama lido e a origem de cada decisao que levou ao FEN dele."""

    fen: str
    """O FEN canonico do servico, o unico. Quem precisa de lado ou pecas le daqui."""

    side_source: str
    """Procedencia da vez no vocabulario de `semantics.SideSource` ("text", "caption-move",
    "legality", "default"...), ou "manual" depois da revisao. Vazia em registro antigo."""

    side_conflicting: bool
    """O texto disse um lado e a legalidade impos o outro."""

    castling: str
    """Os direitos de roque que a evidencia sustenta, inclusive os inferidos que o FEN nao leva."""

    castling_source: CastlingSource

    repaired_squares: tuple[str, ...]
    """Casas que a decodificacao com restricoes trocou em relacao ao argmax ("e1", ...)."""

    square_confidence: Mapping[str, float]
    """Confianca da classe escolhida em cada uma das 64 casas, pelo nome da casa."""

    model_sha256: str
    """sha256 dos bytes do modelo que o torch carregou. Vazio quando o carregador nao diz."""

    model_arch: str

    orientation_margin: float
    """Confianca minima da orientacao escolhida menos a da descartada. Negativa quando uma
    regra (legalidade, peoes) escolheu a menos confiante (O-09); 0 quando foi imposta."""

    detection_warnings: tuple[str, ...]
    """O que degradou a deteccao desta pagina, como a queda para o contorno (O-12)."""

    @property
    def placement(self) -> str:
        return self.fen.split()[0]

    @property
    def side_to_move(self) -> str:
        return self.fen.split()[1]

    def reviewed(self, fen: str) -> DiagramProvenance:
        """A posicao que a pessoa conferiu na revisao: a vez passa a ser decisao dela."""
        return replace(self, fen=fen, side_source="manual", side_conflicting=False)

    def to_record(self) -> dict[str, object]:
        """Os campos no formato plano do registro de diagrama do projeto."""
        return {
            "fen": self.fen,
            "side_source": self.side_source,
            "side_conflicting": self.side_conflicting,
            "castling": self.castling,
            "castling_source": self.castling_source,
            "repaired_squares": list(self.repaired_squares),
            "square_confidence": dict(self.square_confidence),
            "model_sha256": self.model_sha256,
            "model_arch": self.model_arch,
            "orientation_margin": self.orientation_margin,
            "detection_warnings": list(self.detection_warnings),
        }

    @classmethod
    def from_record(cls, record: Mapping[str, object]) -> DiagramProvenance:
        """Le o registro plano. Campo ausente e registro gravado antes da R-504."""
        castling_source = str(record.get("castling_source", "none"))
        if castling_source not in _CASTLING_SOURCES:
            raise ValueError(f"Origem de roque desconhecida: {castling_source!r}")
        confidences = record.get("square_confidence") or {}
        return cls(
            fen=str(record["fen"]),
            side_source=str(record.get("side_source", "")),
            side_conflicting=bool(record.get("side_conflicting", False)),
            castling=str(record.get("castling", "-")),
            castling_source=cast(CastlingSource, castling_source),
            repaired_squares=tuple(str(square) for square in _items(record.get("repaired_squares"))),
            square_confidence={str(square): float(value) for square, value in dict(confidences).items()},
            model_sha256=str(record.get("model_sha256", "")),
            model_arch=str(record.get("model_arch", "")),
            orientation_margin=float(record.get("orientation_margin", 0.0)),
            detection_warnings=tuple(str(warning) for warning in _items(record.get("detection_warnings"))),
        )


def _items(value: object) -> list[object]:
    return list(value) if isinstance(value, list | tuple) else []
