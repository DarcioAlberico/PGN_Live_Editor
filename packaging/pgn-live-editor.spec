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

import hashlib
import importlib.util
import os
import sys
from pathlib import Path, PureWindowsPath

from PyInstaller.utils.hooks import collect_data_files

PROJECT_ROOT = Path(SPECPATH).parent

# Os cinco pacotes do extra `diagram-ocr` vem do codigo-fonte, e nao de uma copia aqui:
# e a mesma lista que o `--diagnostico` do exe le para dizer se **este** pacote tem o
# leitor de diagramas. Duas listas divergindo dariam um exe aprovado no portao abaixo
# cujo relatorio mente na mao do suporte. A raiz entra na frente do `sys.path`, como o
# `tools/ci/smoke_exe.py` faz: a lista e a do repositorio mesmo que o ambiente que
# empacota tenha o programa instalado nao editavel.
sys.path.insert(0, str(PROJECT_ROOT))
from pgn_live_editor.services.diagnostics import DIAGRAM_OCR_PACKAGES  # noqa: E402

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

# O `unittest` nao serve a um programa de desktop e sai do pacote leve. No completo ele
# **entra**: o `torch.utils.data.dataloader` o importa no topo, e sem ele a primeira
# leitura de diagrama morre com `ModuleNotFoundError: No module named 'unittest'` --
# depois de carregar 365 MiB de torch, e so na mao do usuario. Medido no exe completo.
excluded_stdlib = ["tkinter", "pytest"] if BUNDLE_DIAGRAM_OCR else ["tkinter", "unittest", "pytest"]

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
    excludes=[*excluded_stdlib, *excluded_qt],
    noarchive=False,
)

# Um runtime do Visual C++ so no pacote, e o da maquina que empacota.
#
# As rodas trazem cada uma a sua copia do runtime, e elas nao sao da mesma idade: a do
# PyQt6 (`PyQt6/Qt6/bin/MSVCP140.dll`) e a 14.26, de 2019, e a que o numpy traz e a
# 14.40. O PyInstaller junta as duas no mesmo pacote com o mesmo nome de arquivo em
# pastas diferentes, e ai quem carrega depois usa a que o Windows achar primeiro.
#
# Para o editor de texto isso nunca importou. Para o leitor de diagramas importa: com a
# pasta do Qt na busca de DLL, o `c10.dll` do torch casa com a 14.26 e a inicializacao
# dele falha com WinError 1114 ("uma rotina de inicializacao da biblioteca falhou").
# Medido no exe completo, e isolado a um arquivo: tirar `PyQt6/Qt6/bin/MSVCP140.dll` da
# busca faz o `c10.dll` carregar; devolver, falhar.
#
# O conserto nao e escolher entre as copias das rodas, e sim parar de distribuir copia de
# roda: o runtime do Visual C++ e componente do sistema, atualizado pelo Windows Update,
# e a copia do `System32` e a mais nova por construcao. As duas da roda ficam datadas no
# dia em que a roda foi publicada. `MSVCP140_1.dll` e `MSVCP140_2.dll` entram tambem, e
# nao podem sair do pacote: o `Qt6Core.dll` e o `Qt6Gui.dll` os importam, e so a roda do
# PyQt6 os traz -- deixa-los de fora obrigaria o usuario a instalar o redistribuivel.
#
# So no pacote completo, de proposito. O leve nao carrega torch, nao tem o defeito, e a
# decisao do dono e manter aquele exe como esta.
VC_RUNTIME_NAMES = {
    "concrt140.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll",
    "msvcp140_codecvt_ids.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
}


def conflicting_dll_names(binaries):
    """`{nome: [origens]}` para cada nome de DLL que entra no pacote com dois conteudos.

    O defeito do runtime acima nao se parecia com um defeito: o pacote construia, o exe
    abria, e so o `c10.dll` nao carregava. O sinal que o teria mostrado na primeira
    olhada e este: duas entradas com o mesmo nome de arquivo e conteudos diferentes. O
    carregador do Windows resolve dependencia **por nome**, e com as duas no pacote quem
    carrega leva a que ele achar primeiro -- e qual das duas nao esta escrito em lugar
    nenhum.

    So `.dll`, de proposito. Um `.pyd` e carregado pelo caminho completo do pacote que o
    contem, e nome repetido ali e normal (o `mypy` do ambiente de desenvolvimento tem
    onze `__init__.cp312-win_amd64.pyd` diferentes, medidos): a ambiguidade que derruba
    o torch nao existe para eles.

    Agrupa pelo nome em minusculas (o carregador nao distingue caixa) e le o conteudo so
    dos nomes repetidos: assim o portao nao passa o sha256 nos 717 MiB do pacote completo
    para conferir o que nao repete.
    """
    by_name = {}
    for destination, source, _kind in binaries:
        name = PureWindowsPath(destination).name.lower()
        if name.endswith(".dll"):
            by_name.setdefault(name, []).append(source)
    conflicting = {}
    for name, sources in sorted(by_name.items()):
        if len(sources) < 2:
            continue
        if len({hashlib.sha256(Path(source).read_bytes()).hexdigest() for source in sources}) > 1:
            conflicting[name] = sources
    return conflicting


if BUNDLE_DIAGRAM_OCR:
    # `PureWindowsPath`: o destino na lista do PyInstaller vem com `\`, e este spec so
    # roda no Windows (o produto e um `.exe`).
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    from_the_system = []
    rebuilt = []
    for destination, source, kind in analysis.binaries:
        name = PureWindowsPath(destination).name
        system_copy = system32 / name
        if name.lower() in VC_RUNTIME_NAMES and system_copy.is_file():
            source = str(system_copy)
            from_the_system.append(name)
        rebuilt.append((destination, source, kind))
    analysis.binaries = rebuilt
    if not from_the_system:
        # Nenhum arquivo trocado quer dizer que o `System32` desta maquina nao tem o
        # runtime, e nao que o pacote esta bom: seguir daqui empacota a copia de 2019 do
        # Qt e o exe sai sem ler diagrama. Para o build e diz o que instalar.
        raise SystemExit(
            f"nenhum runtime do Visual C++ encontrado em {system32}: o pacote sairia com a copia "
            "que o PyQt6 traz (14.26, de 2019) e o torch nao carregaria nela (WinError 1114 no "
            "c10.dll). Instale o Microsoft Visual C++ Redistributable x64 (https://aka.ms/vs/17/"
            "release/vc_redist.x64.exe) na maquina que empacota."
        )
    print(f"spec: {len(from_the_system)} arquivos do runtime do Visual C++ vindos de {system32}")

    # O portao vem **depois** da troca: antes dela ele acusaria justamente o que a troca
    # consegue consertar. Ele vale so para o pacote completo, e isso foi medido, nao
    # suposto: o pacote leve sai hoje com 88 `.dll` em 85 nomes, e os tres nomes que
    # repetem entram com conteudos diferentes (`msvcp140.dll`, `vcruntime140.dll` e
    # `vcruntime140_1.dll` -- a copia da roda do PyQt6 contra a do winrt e a que vem com
    # o Python). Sao exatamente os arquivos que a troca acima conserta. Ligar o portao no
    # leve exigiria fazer a mesma troca lado a lado, e a decisao do dono mantem aquele
    # exe como esta; e uma lista de excecoes com esses tres nomes cegaria o portao para o
    # unico defeito que ele existe para pegar.
    conflicting = conflicting_dll_names(analysis.binaries)
    if conflicting:
        where = "\n".join(f"  {name}\n    " + "\n    ".join(sources) for name, sources in conflicting.items())
        raise SystemExit(
            "o mesmo nome de DLL entra no pacote por duas origens, com conteudos diferentes:\n"
            f"{where}\n"
            "O carregador do Windows resolve por nome e usa a que achar primeiro, entao qual "
            "delas o torch (ou o Qt) vai carregar nao esta decidido em lugar nenhum. Foi "
            "assim que a copia de 2019 do MSVCP140 da roda do PyQt6 derrubou o c10.dll, sem "
            "o build reclamar de nada. Troque a origem pela do System32 (ver VC_RUNTIME_NAMES "
            "acima) ou deixe uma das duas copias fora do pacote."
        )
    print(f"spec: nenhum nome de DLL repetido com conteudo diferente em {len(analysis.binaries)} binarios")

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
