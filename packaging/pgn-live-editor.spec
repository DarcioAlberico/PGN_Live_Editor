# Empacotamento com PyInstaller (SPEC 6.2).
#
# O publico-alvo nao instala Python: o que ele quer e um `.exe` que abre. Este
# spec produz um executavel de pasta unica (`--onedir`), e nao um arquivo unico,
# de proposito -- o `--onefile` descompacta o Qt inteiro numa pasta temporaria a
# cada abertura, o que custa segundos de espera e costuma acordar o antivirus.
#
# Rodar da raiz do projeto:
#     uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
#
# Com o Stockfish de `engine/` junto (~100 MB a mais):
#     $env:PGN_BUNDLE_ENGINE = "1"; uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
#
# Com o leitor de diagramas junto (717 MiB no lugar de 121 MiB, medidos):
#     $env:PGN_BUNDLE_DIAGRAM_OCR = "1"; uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm

import importlib.util
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

PROJECT_ROOT = Path(SPECPATH).parent

# Dois executaveis, um spec (decisao do dono, 2026-12-05). A variavel nao escolhe o que
# entra -- quem escolhe e o ambiente que empacota, como ja acontece com o `text-ocr`
# abaixo. Ela declara **qual dos dois** se esta construindo, e o spec para se o ambiente
# discordar. Sem essa declaracao os dois jeitos de errar passam calados: um `uv sync` com
# o extra transforma o exe leve num pacote de 717 MiB que ninguem pesa antes de publicar, e
# um `uv sync` sem o extra entrega um exe "completo" que abre, deixa o usuario escolher o
# PDF, e so na leitura diz que falta instalar coisa -- num pacote que existe para ler.
#
# As duas paradas nao sao simetricas. Com a variavel em 1 exigem-se os cinco pacotes do
# extra: faltando um, nao ha leitura. Sem a variavel basta o `torch` estar ausente -- o
# peso e ele (365 MiB dos 717), e e o unico que ninguem tem instalado por outro
# motivo. O PyMuPDF sozinho vale o botao "Ordenar colunas" do painel de PDF (U-16), e por
# isso nao obriga a declarar nada.
BUNDLE_DIAGRAM_OCR = os.environ.get("PGN_BUNDLE_DIAGRAM_OCR") == "1"
DIAGRAM_OCR_PACKAGES = ("torch", "torchvision", "cv2", "numpy", "pymupdf")

if BUNDLE_DIAGRAM_OCR:
    absent = [name for name in DIAGRAM_OCR_PACKAGES if importlib.util.find_spec(name) is None]
    if absent:
        raise SystemExit(
            f"PGN_BUNDLE_DIAGRAM_OCR=1, mas o ambiente que empacota nao tem {', '.join(absent)}: "
            "o exe sairia sem o leitor de diagramas e a falta so apareceria na mao do usuario. "
            "Rode `uv sync --frozen --extra dev --extra package --extra diagram-ocr` antes."
        )
elif importlib.util.find_spec("torch") is not None:
    raise SystemExit(
        "o ambiente que empacota tem o torch, e PGN_BUNDLE_DIAGRAM_OCR nao esta em 1: o exe "
        "leve sairia com 717 MiB em vez de 121 MiB. Declare PGN_BUNDLE_DIAGRAM_OCR=1 para "
        "construir o exe com o leitor de diagramas, ou empacote num ambiente sem o extra "
        "`diagram-ocr` (`uv sync --frozen --extra dev --extra package`)."
    )

# `substitutions.json` e `header_templates.json` sao lidos em tempo de execucao.
datas = collect_data_files("pgn_live_editor", includes=["data/*.json"])

# O classificador de pecas vai no exe, mas **nao** no wheel (R-807): os 8,8 MB de pesos
# nao tem por que viajar num pacote que a maioria instala so para o texto. Como ele saiu
# do `package-data`, o caminho aqui e o do repositorio, e nao o do pacote instalado: assim
# o exe leva o modelo mesmo que o ambiente que empacota tenha o programa instalado nao
# editavel. Em tempo de execucao o programa o procura pela pasta do pacote
# (`config.DEFAULT_MODEL_PATH`), que num bundle e `_internal/pgn_live_editor/models/`.
#
# Se o arquivo nao estiver ali, o build **para**. Um exe sem o modelo constroi, abre e so
# falha na mao do usuario, na primeira leitura de diagrama -- o pior momento para descobrir.
model_files = sorted((PROJECT_ROOT / "pgn_live_editor" / "models").glob("*.pt"))
if not model_files:
    raise SystemExit(
        f"nenhum *.pt em {PROJECT_ROOT / 'pgn_live_editor' / 'models'}: o exe sairia sem o "
        "classificador de pecas, e a falta so apareceria na primeira leitura de diagrama."
    )
datas += [(str(path), "pgn_live_editor/models") for path in model_files]

# O adapter importa o serviço nativo sob demanda; estes módulos precisam ser
# conhecidos pelo PyInstaller mesmo que a importação aconteça dentro de uma
# thread, depois da janela já estar aberta.
diagram_ocr_modules = [
    "pgn_live_editor.chess_diagram_ocr.service",
    "pgn_live_editor.chess_diagram_ocr.config",
    "pgn_live_editor.chess_diagram_ocr.board_detection",
    "pgn_live_editor.chess_diagram_ocr.fen_utils",
    "pgn_live_editor.chess_diagram_ocr.inference",
    "pgn_live_editor.chess_diagram_ocr.pdf_io",
    "pgn_live_editor.chess_diagram_ocr.pdf_text",
    "pgn_live_editor.chess_diagram_ocr.semantics",
    "pgn_live_editor.chess_diagram_ocr.checkpoint",
    "pgn_live_editor.chess_diagram_ocr.decode",
    "pgn_live_editor.chess_diagram_ocr.model",
    "pgn_live_editor.chess_diagram_ocr.orientation",
    "pgn_live_editor.chess_diagram_ocr.detection",
    "pgn_live_editor.chess_diagram_ocr.detection.embedded",
    "pgn_live_editor.chess_diagram_ocr.detection.hybrid",
]

# OCR de texto (extra `text-ocr`): `services/text_ocr.py` importa o winrt dentro
# das funcoes, e o analisador nao segue esse caminho. Entra so se estiver
# instalado no ambiente que empacota.
text_ocr_modules = [
    name
    for name in (
        "winrt.runtime",
        "winrt.windows.foundation",
        "winrt.windows.foundation.collections",
        "winrt.windows.globalization",
        "winrt.windows.graphics.imaging",
        "winrt.windows.media.ocr",
        "winrt.windows.storage.streams",
    )
    if importlib.util.find_spec(name.split(".")[0]) is not None
]

# Stockfish junto do programa, so quando pedido: sao ~100 MB, e distribuir o
# binario obriga a levar a licenca GPL dele junto (Copying.txt, AUTHORS,
# README com o endereco do codigo-fonte). O codigo-fonte em `engine/stockfish/src`
# nao vai. O programa procura `engine/` dentro do pacote (services/engine_service.py).
engine_datas = []
if os.environ.get("PGN_BUNDLE_ENGINE") == "1":
    engine_dir = PROJECT_ROOT / "engine"
    for executable_path in sorted(engine_dir.rglob("stockfish*.exe")):
        target = str(executable_path.parent.relative_to(PROJECT_ROOT))
        engine_datas.append((str(executable_path), target))
        for license_name in ("Copying.txt", "AUTHORS", "README.md"):
            license_path = executable_path.parent / license_name
            if license_path.is_file():
                engine_datas.append((str(license_path), target))
    if not engine_datas:
        raise SystemExit("PGN_BUNDLE_ENGINE=1, mas nenhum stockfish*.exe em engine/")

# O que o programa nao usa nao precisa viajar junto: sao ~40 MB de Qt a menos.
excluded_qt = [
    "PyQt6.QtQml",
    "PyQt6.QtQuick",
    "PyQt6.QtQuick3D",
    "PyQt6.QtMultimedia",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtBluetooth",
    "PyQt6.QtNfc",
    "PyQt6.QtPositioning",
    "PyQt6.QtSensors",
    "PyQt6.QtSerialPort",
    "PyQt6.QtTest",
    "PyQt6.QtCharts",
    "PyQt6.QtDataVisualization",
]

analysis = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas + engine_datas,
    # O painel de PDF importa QtPdf por caminho que o analisador nao segue.
    hiddenimports=[
        "PyQt6.QtPdf",
        "PyQt6.QtPdfWidgets",
        "PyQt6.QtSvg",
        "PyQt6.QtSvgWidgets",
        # Os subcomandos `--worker` (R-304) sao importados por nome.
        "pgn_live_editor.services.worker_commands",
        "pgn_live_editor.services.diagram_ocr_process",
        "pgn_live_editor.services.full_pdf_recognition_process",
        "pgn_live_editor.services.ocr_warm_up",
        *diagram_ocr_modules,
        *text_ocr_modules,
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest", *excluded_qt],
    noarchive=False,
)

pyz = PYZ(analysis.pure)

executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="PGN Live Editor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

collection = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="PGN Live Editor",
)
