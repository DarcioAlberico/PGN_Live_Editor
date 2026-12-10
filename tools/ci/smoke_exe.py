"""Confere o executavel empacotado, de fora (R-702 do docs/ROADMAP_V3.md).

Rodar da raiz do projeto, com o `.exe` que o PyInstaller produziu:

    python tools/ci/smoke_exe.py "dist/PGN Live Editor/PGN Live Editor.exe"

Para o pacote completo, o que leva o leitor de diagramas (`PGN_BUNDLE_DIAGRAM_OCR=1`
no spec), acrescente `--com-ocr`:

    python tools/ci/smoke_exe.py --com-ocr "dist/PGN Live Editor/PGN Live Editor.exe"

Sao dois executaveis e **cada um tem a sua prova**. O leve nao le diagrama, e o que
se exige dele e que diga o que falta instalar; o completo le, e o que se exige dele e
a FEN certa. Por isso o pacote se declara na linha de comando em vez de o smoke
descobrir pelo resultado: um smoke que aceita os dois finais nao reprova nem o exe
leve que saiu com 717 MiB nem o completo que saiu sem o leitor.

O que se confere aqui nao da para conferir na suite: a suite roda **do
codigo-fonte**, e os tres defeitos que o empacotamento causa so existem no exe.

1. `--diagnostico` grava o relatorio e sai. E o unico jeito de ver o ambiente de
   um exe sem console (`console=False` no spec), e o que o suporte pede. E nele que
   esta a linha do leitor de diagramas, a unica em que os dois pacotes **tem de**
   dizer coisas diferentes: cada um confere a sua.
2. `--diagnostico` num caminho com acento e espaco: o produto e Windows-first e
   o CI so rodava em `ubuntu-latest` (Q-05).
3. `--worker diagram-ocr` e despachado antes do Qt e **termina por conta
   propria**. No exe `sys.executable` e o proprio programa: antes o filho abria
   uma segunda janela do editor e o OCR estourava o prazo (S-11).

O prazo de cada chamada e a parte que importa. Num exe `--windowed`, a excecao
que escapa do script nao vai so para o `stderr`: o bootloader do PyInstaller
abre uma caixa de dialogo modal ("Unhandled exception in script") e o processo
fica preso ali para sempre. O pai lanca o filho com `CREATE_NO_WINDOW`, entao
ninguem ve a caixa nem tem onde clicar. Um smoke sem prazo nao acusa isso: ele
*e* que trava.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# `tests/` nao e pacote; `pdf_fixture` escreve um PDF de verdade sem dependencia
# nova, e e o mesmo PDF que os testes do painel usam. A raiz entra tambem: o
# `BUNDLED_MODEL_SHA256` vem do codigo-fonte, e assim o smoke roda sem depender de
# como o pacote esta instalado no ambiente.
sys.path.insert(0, str(PROJECT_ROOT / "tests"))
sys.path.insert(0, str(PROJECT_ROOT))

from pdf_fixture import write_pdf  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256  # noqa: E402

# O rotulo da linha do `.qm` vem do proprio relatorio (`services/diagnostics.py`): dois
# literais iguais em dois arquivos calariam este portao no dia em que um dos dois mudasse.
from pgn_live_editor.services.diagnostics import QT_TRANSLATION_PREFIX  # noqa: E402

#: Uma conferencia: o exe, a pasta de trabalho e o perfil; devolve o detalhe do "ok".
Check = Callable[[Path, Path, Path], str]

#: Nenhuma destas chamadas faz trabalho de verdade; o que passar disto travou.
TIMEOUT_S = 90.0

#: Prazo das leituras de verdade, no pacote completo. Elas **fazem** trabalho: cada
#: chamada e um processo novo que carrega o torch e os 8,8 MB de pesos do disco frio,
#: detecta o tabuleiro e classifica 64 casas. Nao e um prazo que mede desempenho -- e o
#: teto que separa "demorou" de "travou na caixa de dialogo que ninguem ve".
OCR_TIMEOUT_S = 600.0

#: Pasta com acento, espaco e trema -- os tres jeitos de quebrar um caminho no
#: Windows (ANSI, aspas que faltam, normalizacao Unicode).
ACCENTED_DIR = "Análises Ü"

#: Abertura com peca em quase toda fila: qualquer casa trocada muda a FEN. E a posicao
#: que `tests/test_chess_diagram_ocr_service.py` usa, pelo mesmo motivo.
ITALIAN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR"
#: Final com poucas pecas: erra quem inventa peca onde nao ha.
ENDGAME = "8/8/3rk3/P7/8/1K6/8/R7"


class SmokeFailure(Exception):
    """O exe nao fez o que o usuario veria. A mensagem e o relatorio."""


def run_exe(
    executable: Path,
    *args: str,
    home: Path,
    extra_env: dict[str, str] | None = None,
    timeout_s: float = TIMEOUT_S,
) -> subprocess.CompletedProcess[str]:
    """Roda o exe como o programa roda o proprio filho: sem console, com prazo.

    `PGN_LIVE_EDITOR_HOME` desvia o perfil: o smoke nunca le nem escreve as
    preferencias de quem roda, e o relatorio sai igual em qualquer maquina.

    O `stderr` e lido como UTF-8, igual ao `worker_host.run_process` do programa:
    o que chega aqui e o que chegaria ao usuario.
    """
    environment = dict(os.environ)
    environment["PGN_LIVE_EDITOR_HOME"] = str(home)
    environment.update(extra_env or {})
    started = time.monotonic()
    try:
        return subprocess.run(
            [str(executable), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        raise SmokeFailure(
            f"`{' '.join(args)}` nao terminou em {timeout_s:g} s (morto depois de "
            f"{time.monotonic() - started:.1f} s). Num exe --windowed isto e quase sempre a caixa "
            f'"Unhandled exception in script" do PyInstaller, que ninguem ve e ninguem fecha.\n'
            f"stderr: {(expired.stderr or '')[-800:]}"
        ) from expired


def check_diagnostic(executable: Path, scratch: Path, home: Path, *, com_ocr: bool) -> str:
    """O relatorio sai, e **diz qual dos dois pacotes este exe e**.

    Os dois sao o mesmo spec e a mesma janela; a diferenca e o leitor de diagramas. Ate
    aqui ela aparecia so no tamanho da pasta (121 MiB contra 717 MiB), e quem manda o
    diagnostico ao suporte nao pesa pasta. Cada pacote confere a sua linha: um exe
    completo que saiu sem o leitor e um exe leve que saiu com ele falham aqui, do lado de
    fora, em vez de na primeira leitura na mao do usuario.
    """
    target = scratch / "diagnostico.txt"
    completed = run_exe(executable, "--diagnostico", str(target), home=home)
    if completed.returncode != 0:
        raise SmokeFailure(f"--diagnostico saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}")
    if not target.is_file():
        raise SmokeFailure(f"--diagnostico saiu com 0 mas nao gravou {target}")
    report = target.read_text(encoding="utf-8")
    for expected in ("PGN Live Editor", "Python:", "Sistema:", str(executable)):
        if expected not in report:
            raise SmokeFailure(f"o diagnostico nao traz {expected!r}:\n{report}")
    # "disponível" e sufixo de "indisponível": o prefixo inteiro e que decide.
    reader = f"Leitor de diagramas: {'disponível' if com_ocr else 'indisponível'}"
    if reader not in report:
        raise SmokeFailure(
            f"o diagnostico nao traz {reader!r}. E a linha que diz se este exe le diagrama, "
            f"e e esta chamada que declara qual pacote ele devia ser. Relatorio:\n{report}"
        )
    # O modelo saiu do `package-data` e entra no exe pelo spec (R-807). Este e o unico
    # lugar que confere, de fora, que o exe **levou** os pesos e que o programa os acha
    # dentro do bundle: o sha256 no relatorio e o dos bytes que ele leu do disco.
    if BUNDLED_MODEL_SHA256 not in report:
        raise SmokeFailure(
            "o diagnostico nao traz o sha256 do classificador de pecas "
            f"({BUNDLED_MODEL_SHA256[:16]}...): o exe nao levou o modelo, ou o programa "
            f"procurou no lugar errado. Relatorio:\n{report}"
        )
    # A traducao do Qt entra no pacote pelo gancho do PyInstaller, e o programa a procura
    # pela pasta de traducoes de dentro do bundle; as duas coisas so existem no exe, e a
    # suite roda do codigo-fonte. Sem o arquivo, o exe abre e cada caixa de dialogo sai
    # com "Cancel" -- e o relatorio diz "ausente" nesta linha.
    translations = [
        line.removeprefix(QT_TRANSLATION_PREFIX)
        for line in report.splitlines()
        if line.startswith(QT_TRANSLATION_PREFIX)
    ]
    translation = translations[0] if translations else ""
    if not translation.endswith(".qm"):
        raise SmokeFailure(
            f"o diagnostico nao traz um {QT_TRANSLATION_PREFIX!r} apontando um .qm: o exe nao levou "
            "a traducao do Qt, ou o programa a procurou fora do bundle, e os botoes padrao dos "
            f"dialogos sairiam em ingles. Relatorio:\n{report}"
        )
    return (
        f"{len(report.splitlines())} linhas, aponta para o proprio exe, modelo embutido conferido, "
        f"{reader.lower()}, {Path(translation).name} no pacote"
    )


def check_diagnostic_at_an_accented_path(executable: Path, scratch: Path, home: Path) -> str:
    target = scratch / ACCENTED_DIR / "Sem título — diagnóstico.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    completed = run_exe(executable, "--diagnostico", str(target), home=home)
    if completed.returncode != 0:
        raise SmokeFailure(
            f"--diagnostico num caminho com acento saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}"
        )
    if not target.is_file():
        raise SmokeFailure(f"--diagnostico saiu com 0 mas nao gravou {target}")
    # O conteudo tem acento tambem: grava em UTF-8, nao na pagina de codigo.
    if "diagnóstico" not in target.read_text(encoding="utf-8"):
        raise SmokeFailure(f"o diagnostico em {target} nao esta em UTF-8")
    return f"gravou em {target.parent.name}/"


def check_worker_is_dispatched_before_qt(executable: Path, scratch: Path, home: Path) -> str:
    """`--worker diagram-ocr --help`: o subcomando responde, o editor nao abre.

    Se o despacho de `__main__` falhasse, `sys.argv[1]` cairia na janela: o
    `QApplication` subiria, nada seria impresso e o prazo estouraria (S-11).
    """
    completed = run_exe(executable, "--worker", "diagram-ocr", "--help", home=home)
    if completed.returncode != 0:
        raise SmokeFailure(
            f"--worker diagram-ocr --help saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}"
        )
    for expected in ("pdf_path", "page_index", "--output"):
        if expected not in completed.stdout:
            raise SmokeFailure(f"o --help do worker nao traz {expected!r}:\n{completed.stdout}")
    return "o subcomando responde sem subir o Qt"


def check_unknown_worker_fails_cleanly(executable: Path, scratch: Path, home: Path) -> str:
    completed = run_exe(executable, "--worker", "nao-existe", home=home)
    if completed.returncode != 2:
        raise SmokeFailure(
            f"--worker nao-existe devia sair com 2, saiu com {completed.returncode}\n"
            f"stdout: {completed.stdout[-400:]}\nstderr: {completed.stderr[-400:]}"
        )
    if "nao-existe" not in completed.stderr:
        raise SmokeFailure(f"o erro nao nomeia o subcomando pedido:\n{completed.stderr}")
    return "saida 2 com o nome pedido no stderr"


def check_worker_says_what_is_missing(executable: Path, scratch: Path, home: Path) -> str:
    """So no pacote leve: pedir a leitura tem de dizer o que falta instalar.

    O pai guarda os ultimos 4 KB do `stderr` do filho, e e isso que o usuario le.
    Codigo de saida diferente de zero, e **o filho tem de morrer**: vivo, o usuario
    espera os 300 s do prazo do pai para nao receber explicacao nenhuma.

    Sair com 0 aqui nao e boa noticia, e sim o exe errado: alguem empacotou o leve
    num ambiente com o extra `diagram-ocr` e a pasta de 121 MiB virou 717 MiB.
    """
    pdf_path = scratch / ACCENTED_DIR / "Sem título.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    write_pdf(pdf_path, [["Diagrama de teste", "1.e4 c5 2.Nf3 d6"]])
    output = scratch / ACCENTED_DIR / "diagramas.json"

    completed = run_exe(executable, "--worker", "diagram-ocr", str(pdf_path), "0", "--output", str(output), home=home)
    if completed.returncode == 0:
        raise SmokeFailure(
            "o pacote leve leu o diagrama: ele levou o extra `diagram-ocr` junto. Confira o "
            "tamanho da pasta acima -- ou e o pacote completo, e falta o `--com-ocr` nesta chamada."
        )
    if "--extra diagram-ocr" not in completed.stderr:
        raise SmokeFailure(
            f"o worker falhou com {completed.returncode} sem dizer o que falta instalar; "
            f"e isto que chega ao usuario:\n{completed.stderr[-1500:]}"
        )
    return f"saiu com {completed.returncode} dizendo o que instalar"


def check_an_accented_message_arrives_readable(executable: Path, scratch: Path, home: Path) -> str:
    """So no pacote leve: a mensagem de erro do worker tem acento (R-702).

    E o que o usuario le, e no pacote leve e a unica resposta que a leitura da.

    `worker_host.run_process` le o `stderr` do filho como UTF-8 e mostra o fim
    dele; se o filho escrever na pagina de codigo ANSI do Windows, "Não foi
    possível" chega como "N?o foi poss?vel". A garantia esta no
    `_stderr_in_utf8()` de `worker_commands`, chamado no inicio do `run_worker`.

    A segunda rodada passa `PYTHONIOENCODING=cp1252`, a pagina de codigo padrao
    de fabrica do Windows. **Nao e uma simulacao de maquina cp1252**: o
    bootloader do PyInstaller usa `PyConfig_InitIsolatedConfig` e ignora as
    variaveis `PYTHON*` (conferido nos textos do `runw.exe`: ha `PyConfig`,
    `InitIsolatedConfig` e `configure_c_stdio`, e nenhum `PYTHONIOENCODING`).
    O que esta rodada fixa e que a variavel nao consegue piorar a mensagem. Numa
    maquina cuja pagina de codigo e cp1252 de verdade -- o runner do GitHub,
    nao esta aqui -- quem segura e a reconfiguracao do lado do filho.
    """
    pdf_path = scratch / ACCENTED_DIR / "Sem título.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    write_pdf(pdf_path, [["Diagrama de teste"]])
    expected = "Não foi possível carregar o OCR nativo de diagramas"

    for label, extra_env in (("ambiente herdado", {}), ("PYTHONIOENCODING=cp1252", {"PYTHONIOENCODING": "cp1252"})):
        output = scratch / ACCENTED_DIR / f"diagramas-{len(extra_env)}.json"
        completed = run_exe(
            executable,
            "--worker",
            "diagram-ocr",
            str(pdf_path),
            "0",
            "--output",
            str(output),
            home=home,
            extra_env=extra_env,
        )
        if completed.returncode == 0:
            raise SmokeFailure(
                "o pacote leve leu o diagrama em vez de recusar: ele levou o extra "
                "`diagram-ocr` junto, ou esta chamada devia ter o `--com-ocr`."
            )
        if expected not in completed.stderr:
            raise SmokeFailure(
                f"com {label}, a mensagem acentuada nao chegou inteira. "
                f"Esperado conter {expected!r}. Veio:\n{completed.stderr[-1200:]}"
            )
        if "�" in completed.stderr:
            raise SmokeFailure(
                f"com {label}, o stderr do filho tem caractere de substituicao (U+FFFD): "
                f"ele nao escreveu em UTF-8.\n{completed.stderr[-1200:]}"
            )
    return "acento inteiro no ambiente herdado e com PYTHONIOENCODING=cp1252"


def write_book(path: Path, placements: list[str | None]) -> Path:
    """Um PDF de verdade, uma pagina por entrada: `None` e pagina so de texto.

    O tabuleiro vem do `chess.svg` do python-chess rasterizado pelo PyMuPDF, pela mesma
    `tests/chess_diagram_fixture.py` que a suite do OCR usa -- a mesma entrada, e nenhum
    binario opaco no repositorio (que ninguem confere nem altera). Desenhar precisa dos
    extras, e por isso o import e aqui dentro: o pacote leve nunca chama esta funcao.

    Quem **le** e sempre o exe. Daqui sai so o papel.
    """
    import pymupdf
    from chess_diagram_fixture import board_png, new_page

    document = pymupdf.open()
    for number, placement in enumerate(placements, start=1):
        page = new_page(document)
        # Legenda sem acento de proposito: o que esta em prova aqui e o empacotamento, e
        # nao como o PyMuPDF embute a Helvetica. O acento do caminho ja vai no nome do
        # arquivo, e o acento do texto tem os testes do `pdf_text` para ele.
        page.insert_text((100, 120), f"Pagina {number} do livro de teste", fontsize=11)
        if placement is not None:
            page.insert_image(pymupdf.Rect(100, 200, 300, 400), stream=board_png(placement))
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(path))
    document.close()
    return path


def check_a_diagram_is_read_with_the_expected_fen(executable: Path, scratch: Path, home: Path) -> str:
    """So no pacote completo: o exe le um diagrama e devolve a FEN certa.

    E o ultimo criterio da Definicao de pronto v3 ("exe empacotado le diagrama ...") na
    metade dele, e a unica conferencia que prova o pacote inteiro de uma vez: o torch
    carregado de dentro do bundle, os pesos que o spec embutiu, a deteccao do tabuleiro
    pelo OpenCV e a pagina aberta pelo PyMuPDF. Qualquer peca que o PyInstaller tenha
    deixado para tras derruba aqui, e nenhum teste da suite derrubaria -- a suite roda
    do codigo-fonte, onde as quatro estao instaladas.

    Compara-se a FEN inteira, nao "veio algum diagrama": um pacote que carrega mas le
    errado e pior que um que nao carrega, porque o erro viaja para dentro do PGN.
    """
    pdf_path = write_book(scratch / ACCENTED_DIR / "Diagrama único.pdf", [ITALIAN])
    output = scratch / ACCENTED_DIR / "diagramas.json"

    completed = run_exe(
        executable,
        "--worker",
        "diagram-ocr",
        str(pdf_path),
        "0",
        "--output",
        str(output),
        home=home,
        timeout_s=OCR_TIMEOUT_S,
    )
    if completed.returncode != 0:
        raise SmokeFailure(
            f"o worker de diagrama saiu com {completed.returncode} num pacote que leva o leitor; "
            f"e isto que chegaria ao usuario:\n{completed.stderr[-2000:]}"
        )
    if not output.is_file():
        raise SmokeFailure("o worker saiu com 0 e nao gravou o JSON de resultado")
    records = json.loads(output.read_text(encoding="utf-8"))
    placements = [record.get("placement") for record in records]
    if placements != [ITALIAN]:
        raise SmokeFailure(f"esperava ler [{ITALIAN!r}] na pagina, veio {placements!r}")
    confidence = records[0].get("min_confidence")
    return f"FEN exata, confianca minima {confidence:.3f}" if isinstance(confidence, float) else "FEN exata"


def check_a_whole_book_is_read_page_by_page(executable: Path, scratch: Path, home: Path) -> str:
    """So no pacote completo: "ler PDF inteiro" do programa, acionado de fora.

    E o caminho do botao, nao um atalho montado para o smoke: o editor roda este mesmo
    `--worker full-pdf` e le as mesmas duas saidas que se conferem aqui -- o JSONL, uma
    linha gravada e sincronizada por pagina (R-109), e as linhas `PROGRESS` do `stderr`,
    que movem a barra. Tres paginas, e a do meio sem diagrama: um pacote que acha
    tabuleiro em pagina de texto nao da para distinguir de um que acerta se todas as
    paginas tiverem um.

    Fecha a segunda metade do ultimo criterio da Definicao de pronto v3 ("... e PDF
    inteiro numa maquina limpa").
    """
    pdf_path = write_book(scratch / ACCENTED_DIR / "Livro inteiro.pdf", [ITALIAN, None, ENDGAME])
    output = scratch / ACCENTED_DIR / "livro.jsonl"

    completed = run_exe(
        executable,
        "--worker",
        "full-pdf",
        str(pdf_path),
        "--output",
        str(output),
        home=home,
        timeout_s=OCR_TIMEOUT_S,
    )
    if completed.returncode != 0:
        raise SmokeFailure(
            f"o worker de PDF inteiro saiu com {completed.returncode}; "
            f"e isto que chegaria ao usuario:\n{completed.stderr[-2000:]}"
        )
    if not output.is_file():
        raise SmokeFailure("o worker saiu com 0 e nao gravou o JSONL do livro")
    pages = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    read = [(page.get("page"), [diagram.get("placement") for diagram in page.get("diagrams", [])]) for page in pages]
    expected = [(1, [ITALIAN]), (2, []), (3, [ENDGAME])]
    if read != expected:
        raise SmokeFailure(f"esperava {expected!r} no JSONL, veio {read!r}")
    # A pagina sem diagrama tem de sair vazia por nao ter tabuleiro, nao por o leitor ter
    # estourado nela: o worker engole a falha de uma pagina de proposito (uma pagina ruim
    # nao interrompe o livro) e a guarda em `ocr_error`. Sem conferir isto, um pacote em
    # que o OCR nem carrega passaria em duas das tres paginas.
    broken = [(page.get("page"), page.get("ocr_error")) for page in pages if page.get("ocr_error")]
    if broken:
        raise SmokeFailure(f"o leitor falhou em pagina do livro: {broken!r}")
    # O texto da pagina importa tanto quanto o diagrama: e dele que sai o comentario.
    middle = pages[1]
    if middle.get("text_method") != "text-layer" or "Pagina 2" not in str(middle.get("text", "")):
        raise SmokeFailure(
            "a pagina do meio nao trouxe o texto da camada de texto do PDF: "
            f"metodo {middle.get('text_method')!r}, texto {str(middle.get('text'))[:200]!r}"
        )
    # A barra de progresso do editor le estas linhas; sem elas ela nao sai do lugar.
    if "PROGRESS 3 3" not in completed.stderr:
        raise SmokeFailure(f"o worker nao relatou o progresso das 3 paginas:\n{completed.stderr[-1200:]}")
    return "3 paginas no JSONL, 2 diagramas nas paginas certas, texto e progresso"


#: So o pacote leve: ele nao le, e o que se exige e que explique.
LIGHT_CHECKS = (
    ("worker diz o que falta instalar", check_worker_says_what_is_missing),
    ("mensagem acentuada do filho chega legivel", check_an_accented_message_arrives_readable),
)

#: So o pacote completo: ele le, e o que se exige e a leitura certa.
OCR_CHECKS = (
    ("diagrama lido com a FEN esperada", check_a_diagram_is_read_with_the_expected_fen),
    ("PDF inteiro lido pagina a pagina", check_a_whole_book_is_read_page_by_page),
)


def checks_for(*, com_ocr: bool) -> tuple[tuple[str, Check], ...]:
    """As seis conferencias deste pacote: quatro dos dois, duas so dele.

    O diagnostico esta nas quatro comuns e ainda assim depende do pacote: ele e o
    unico lugar onde os dois exes **tem de dizer coisas diferentes**.
    """
    return (
        ("diagnostico", partial(check_diagnostic, com_ocr=com_ocr)),
        ("diagnostico em caminho com acento", check_diagnostic_at_an_accented_path),
        ("worker despachado antes do Qt", check_worker_is_dispatched_before_qt),
        ("worker desconhecido", check_unknown_worker_fails_cleanly),
        *(OCR_CHECKS if com_ocr else LIGHT_CHECKS),
    )


def resolve_executable(given: Path) -> Path:
    """Aceita o `.exe`, a pasta `dist/PGN Live Editor` ou a propria `dist`.

    Devolve sempre caminho absoluto: o job chama com `dist/...` relativo, e o
    `sys.executable` que o exe grava no diagnostico e absoluto.
    """
    if given.is_file():
        return given.resolve()
    for candidate in sorted(given.glob("**/PGN Live Editor.exe")):
        return candidate.resolve()
    raise SystemExit(f"nao achei o executavel em {given}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="o .exe, ou a pasta onde ele esta")
    parser.add_argument(
        "--com-ocr",
        action="store_true",
        help="o pacote completo (PGN_BUNDLE_DIAGRAM_OCR=1): exige que ele leia diagrama e PDF inteiro",
    )
    arguments = parser.parse_args(argv)

    checks = checks_for(com_ocr=arguments.com_ocr)
    executable = resolve_executable(arguments.executable)
    print(f"Exe: {executable}")
    print(f"Pacote: {'completo (le diagrama e PDF inteiro)' if arguments.com_ocr else 'leve (nao le diagrama)'}")
    print(f"Tamanho da pasta: {sum(f.stat().st_size for f in executable.parent.rglob('*') if f.is_file()) >> 20} MiB")

    failures = 0
    with tempfile.TemporaryDirectory(prefix="smoke-exe-") as temporary:
        scratch = Path(temporary) / "trabalho"
        scratch.mkdir()
        home = Path(temporary) / "perfil"
        home.mkdir()
        for name, check in checks:
            started = time.monotonic()
            try:
                detail = check(executable, scratch, home)
            except SmokeFailure as failure:
                failures += 1
                print(f"FALHOU {name} ({time.monotonic() - started:.1f} s)\n        {failure}")
            else:
                print(f"ok     {name} ({time.monotonic() - started:.1f} s) -- {detail}")

    print(f"\n{len(checks) - failures} de {len(checks)} conferencias passaram")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
