"""Diagnóstico seguro: ambiente e contadores, nunca texto do documento."""

from __future__ import annotations

import hashlib
import importlib.util
import platform
import sys
from pathlib import Path

from .observability import metrics_path, read_metrics_with_losses, summarize_metrics

#: Os cinco pacotes do extra `diagram-ocr`, sem nenhum dos quais nao ha leitura de
#: diagrama. `packaging/pgn-live-editor.spec` **le esta lista** em vez de ter a sua: o
#: portao do build e esta linha do relatorio tem de falar dos mesmos pacotes, senao sai
#: um pacote aprovado no portao cujo diagnostico mente na mao do suporte.
DIAGRAM_OCR_PACKAGES = ("torch", "torchvision", "cv2", "numpy", "pymupdf")

#: Inicio da linha do `.qm` do Qt. O `tools/ci/smoke_exe.py` **le esta constante** em vez
#: de ter a sua: e por esta linha que ele confere, de fora, que o executavel levou a
#: traducao, e um rotulo mudado aqui calaria o portao dele.
QT_TRANSLATION_PREFIX = "Tradução do Qt: "


def _is_installed(name: str) -> bool:
    """Se o pacote esta ai, sem importar nada dele.

    `find_spec` so resolve onde o modulo mora. Importar o torch custa segundos e
    365 MiB de DLL, e o diagnostico e justamente o que se pede quando o ambiente
    esta incompleto: ele nao pode depender de carregar a peca que pode estar
    quebrada. Nome com pai ausente levanta `ModuleNotFoundError` e modulo sem
    `__spec__` levanta `ValueError`; as duas coisas sao "nao da para contar com
    ele", que e o que o relatorio precisa dizer.
    """
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _diagram_reader_part() -> list[str]:
    """Se **este** programa le diagrama, e o que falta quando nao le.

    Sao dois executaveis do mesmo spec (`packaging/README.md`), e o leve e o
    completo menos o leitor. Ate aqui a unica diferenca visivel era o tamanho da
    pasta -- 121 MiB contra 717 MiB -- e quem manda o diagnostico ao suporte nao
    pesa pasta nenhuma. Num `.exe` nao ha o que instalar: o programa congelado so
    importa do proprio pacote, entao a saida e o outro download, e nao um
    `uv sync` que nao mudaria nada.
    """
    missing = [name for name in DIAGRAM_OCR_PACKAGES if not _is_installed(name)]
    if not missing:
        return ["Leitor de diagramas: disponível"]
    fix = (
        "  Este .exe é o pacote leve. O leitor vem dentro do pacote completo; instalar pacotes aqui não o acrescenta."
        if getattr(sys, "frozen", False)
        else "  Instale os pacotes com `uv sync --extra diagram-ocr`."
    )
    return [f"Leitor de diagramas: indisponível — faltam {', '.join(missing)}", fix]


def _model_part() -> list[str]:
    """O classificador de pecas: qual arquivo, e os bytes dele (R-807).

    O modelo nao vai no pacote instalavel -- 8,8 MB de pesos num wheel que a
    maioria usa so para texto. Num checkout ele esta no repositorio e num `.exe`
    ele vai dentro do pacote; quem instala por wheel aponta o arquivo com
    `PGN_DIAGRAM_OCR_MODEL`. Isso cria tres jeitos de o programa achar (ou nao
    achar) o modelo, e o diagnostico e onde o suporte descobre qual aconteceu.

    O sha256 e a identidade do modelo: e ele que `checkpoint.load_checkpoint`
    confere e ele que vai na proveniencia de cada diagrama (R-504). Nao se le
    metadado nenhum aqui de proposito -- isso exigiria o torch, que pode nem
    estar instalado, e o diagnostico tem de sair justamente quando o ambiente
    esta incompleto.
    """
    # Import tardio, igual as pecas opcionais: o diagnostico sai de qualquer jeito.
    try:
        from .diagram_ocr import MODEL_PATH_ENV, model_path_in_use

        path = model_path_in_use()
    except Exception as exc:  # noqa: BLE001 - diagnostico nunca levanta
        return [f"Modelo de diagramas: erro ao procurar ({exc})"]

    try:
        data = path.read_bytes()
    except OSError:
        return [
            f"Modelo de diagramas: ausente em {path}",
            "  Sem ele nao ha leitura de diagrama. Ele nao vai no pacote instalavel: copie "
            f"o `piece_classifier.pt` do repositorio para esse caminho, ou aponte outro com {MODEL_PATH_ENV} "
            "(um modelo de fora so carrega com o sha256 dele em PGN_DIAGRAM_OCR_MODEL_SHA256).",
        ]

    from ..chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256

    digest = hashlib.sha256(data).hexdigest()
    origem = "o modelo que acompanha o programa" if digest == BUNDLED_MODEL_SHA256 else "modelo de fora"
    tamanho = f"{len(data) / 1048576:.1f}".replace(".", ",")
    return [
        f"Modelo de diagramas: {path.name} ({tamanho} MiB) em {path}",
        f"  sha256 {digest} -- {origem}",
    ]


def _translation_part() -> list[str]:
    """Qual `.qm` do Qt este pacote acha -- a prova de fora do empacotamento.

    A traducao do Qt entra no pacote pelo gancho do PyInstaller, e no executavel
    o programa a procura pela pasta de traducoes **dentro** do bundle. Nenhuma
    das duas coisas a suite consegue conferir: ela roda do codigo-fonte. Aqui o
    caminho sai do proprio exe, como o sha256 do modelo, e um pacote sem o
    arquivo (ou que o procura no lugar errado) reprova no `smoke_exe.py` -- e
    nao na primeira caixa de dialogo na mao do usuario, em ingles.
    """
    # Import tardio, como as outras pecas: o diagnostico tem de sair mesmo com o
    # ambiente quebrado, e este e o unico trecho que carrega o Qt.
    try:
        from .qt_translation import CATALOG, INTERFACE_LOCALE, translation_file, translations_directory

        path = translation_file()
    except Exception as exc:  # noqa: BLE001 - diagnostico nunca levanta
        return [f"{QT_TRANSLATION_PREFIX}erro ao procurar ({exc})"]
    if not path:
        return [
            f"{QT_TRANSLATION_PREFIX}ausente — nenhum {CATALOG}_*.qm para "
            f"{INTERFACE_LOCALE.name()} em {translations_directory()}",
            "  O programa abre, mas os botões padrão dos diálogos saem em inglês.",
        ]
    return [f"{QT_TRANSLATION_PREFIX}{path}"]


def _optional_parts() -> list[str]:
    """As pecas opcionais: sem elas o programa abre, mas perde uma funcao."""
    # Import tardio: o diagnostico precisa sair mesmo com o ambiente quebrado.
    try:
        from .engine_service import discover_engine_path, load_engine_settings

        engine = discover_engine_path(load_engine_settings().path)
    except Exception as exc:  # noqa: BLE001 - diagnostico nunca levanta
        engine = f"erro ao procurar ({exc})"
    try:
        from .text_ocr import text_ocr_unavailable_reason

        # A razao distingue pacote `winrt` que falta de idioma de OCR que falta
        # (R-906): sao consertos diferentes, e antes o relatorio dizia so
        # "indisponível" para os dois.
        reason = text_ocr_unavailable_reason()
        ocr = f"indisponível — {reason}" if reason else "disponível (Windows)"
    except Exception as exc:  # noqa: BLE001
        ocr = f"erro ({exc})"
    return [
        f"Motor de xadrez: {engine or 'nenhum encontrado'}",
        f"OCR de texto: {ocr}",
        *_diagram_reader_part(),
        *_model_part(),
        *_translation_part(),
    ]


def build_diagnostic_report(*, project_path: Path | None = None, pdf_path: Path | None = None) -> str:
    lines = [
        "PGN Live Editor — diagnóstico",
        "==============================",
        f"Python: {sys.version.split()[0]} ({platform.architecture()[0]})",
        f"Sistema: {platform.platform()}",
        f"Máquina: {platform.machine()}",
        f"Executável: {sys.executable}",
        f"Projeto aberto: {'sim' if project_path else 'não'}",
        f"PDF aberto: {'sim' if pdf_path else 'não'}",
        f"Métricas locais: {metrics_path()}",
        *_optional_parts(),
    ]
    metrics, losses = read_metrics_with_losses()
    # O que o relatorio deixou de fora vem antes dos numeros, nao depois: quem
    # le a media tem de saber sobre quantas medidas ela e (R-906).
    lines.extend(f"Métricas: {loss}" for loss in losses)
    if metrics:
        operations = sorted({str(item["operation"]) for item in metrics})
        lines.append(f"Métricas registradas: {len(metrics)} ({', '.join(operations)})")
        summary = summarize_metrics(metrics)
        for operation in sorted(summary):
            item = summary[operation]
            lines.append(
                f"  {operation}: {int(item['count'])}x, média {item['average_ms']:.2f} ms, máximo {item['max_ms']:.2f} ms"
            )
    if project_path:
        lines.append(f"Projeto: {project_path.name}")
    if pdf_path:
        lines.append(f"PDF: {pdf_path.name}")
    return "\n".join(lines) + "\n"
