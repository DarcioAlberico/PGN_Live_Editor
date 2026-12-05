"""Os achados CONF da auditoria que ainda nao tinham teste nenhum (Q-02, Q-04, Q-06).

Uma medicao de 2026-12-05 cruzou os 79 achados **CONF** de
[docs/AUDITORIA_2026-11.md](../docs/AUDITORIA_2026-11.md) com os testes da suite. Quatro
achados nao tinham teste: Q-01, Q-02, Q-04 e Q-06. Os tres deste arquivo sao os que dao
teste; o quarto, nao:

- **Q-01** (tres meses de trabalho fora do git) e acao do dono do repositorio: o aceite da
  R-001 e "`git status` limpo e `git log` com >= 6 commits novos", um estado de uma vez, nao
  um invariante. Uma suite que exigisse arvore limpa reprovaria todo trabalho em andamento.
  Fica sem teste de proposito.

Outros cinco -- L-06, L-07, L-08, L-13 e S-10 -- *tinham* teste, mas nenhum que citasse o
id, e por isso a medicao ingenua (procurar `L-06` nos testes) os dava por descobertos. Sao
`test_search_rules.py::test_pawn_capture_query_does_not_find_the_bishop_move` (L-06),
`::test_text_hit_span_cuts_the_query_out_of_the_original_text` (L-07),
`::test_interrupted_walk_does_not_repeat_the_position_as_final` (L-08),
`test_game_splitter_rules.py::test_a_blank_line_before_the_first_separator_does_not_open_an_empty_game`
(L-13) e `test_worker_host.py::test_a_child_flooding_stdout_does_not_hang` (S-10).

Os tres achados deste arquivo nao sao defeito de codigo: sao do repositorio, do CI e da
documentacao. O que se afirma aqui e o aceite escrito na
[matriz do roadmap v3](../docs/ROADMAP_V3.md): R-002 para o Q-02, R-701 para o Q-04 e
R-007 para o Q-06.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import _isolation  # noqa: F401
import pytest

RAIZ = Path(__file__).resolve().parents[1]
WORKFLOW = RAIZ / ".github" / "workflows" / "ci.yml"


def _texto(caminho: Path) -> str:
    return caminho.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- Q-02
# Higiene do repositorio (R-002): relatorio e material local grande ficam fora do
# versionamento, e a raiz nao carrega copia orfa de modulo nem diretorio vazio.


@pytest.mark.parametrize("pattern", [".coverage", "/pdf/", "/engine/", "*.plez.bak*"])
def test_q02_the_gitignore_covers_what_the_audit_found_in_the_index(pattern):
    linhas = {linha.strip() for linha in _texto(RAIZ / ".gitignore").splitlines()}

    assert pattern in linhas


def test_q02_a_coverage_run_leaves_nothing_the_index_would_pick_up():
    """`.coverage` e `coverage.json` nascem na raiz a cada medicao; nenhum e fonte."""
    linhas = {linha.strip() for linha in _texto(RAIZ / ".gitignore").splitlines()}

    assert {"coverage.json", "crap.txt", "dry.txt", "mutation.txt"} <= linhas


@pytest.mark.parametrize("orphan", ["ui", "core", "models"])
def test_q02_the_repository_root_has_no_orphan_package_directory(orphan):
    """Havia na raiz uma copia identica de `ui/search_dialog.py` e `core/`, `models/` vazios."""
    assert not (RAIZ / orphan).exists()


def test_q02_search_dialog_lives_only_inside_the_package():
    copias = sorted(path.relative_to(RAIZ).as_posix() for path in RAIZ.rglob("search_dialog.py"))

    assert copias == ["pgn_live_editor/ui/search_dialog.py"]


# --------------------------------------------------------------------------- Q-04
# O subsistema de OCR de diagramas nunca rodava nos testes, porque nenhum ambiente
# instalava os extras. O aceite da R-701 e cobertura >= 60 % no job com extras.


def test_q04_the_diagram_ocr_extra_declares_what_the_subsystem_imports():
    with (RAIZ / "pyproject.toml").open("rb") as arquivo:
        pyproject = tomllib.load(arquivo)
    extra = pyproject["project"]["optional-dependencies"]["diagram-ocr"]
    pacotes = {re.split(r"[<>=!~ \[]", item, maxsplit=1)[0].lower() for item in extra}

    assert {"numpy", "opencv-python", "pymupdf", "torch"} <= pacotes


def test_q04_the_ci_installs_the_extra_and_floors_the_coverage_of_the_subsystem():
    workflow = _texto(WORKFLOW)

    assert "--extra diagram-ocr" in workflow
    assert "--source=pgn_live_editor/chess_diagram_ocr" in workflow
    assert "--fail-under=60" in workflow


def test_q04_every_diagram_ocr_test_file_is_in_the_paths_that_job_runs():
    """Um arquivo fora do glob do job se pula em **todos** os ambientes, em silencio.

    E o caso de um teste de `chess_diagram_ocr/` batizado fora do padrao
    `tests/test_chess_diagram_ocr_*.py`: o job `test` nao tem os extras e o pula, o job
    `diagram-ocr` nao o coleta, e a cobertura do subsistema conta como se ele nao
    existisse.
    """
    workflow = _texto(WORKFLOW)
    globs = set(re.findall(r"tests/test_[A-Za-z0-9_*]+\.py", workflow))
    arquivos = sorted(path.name for path in (RAIZ / "tests").glob("test_chess_diagram_ocr_*.py"))

    assert arquivos, "nenhum teste de chess_diagram_ocr encontrado"
    assert "tests/test_chess_diagram_ocr_*.py" in globs


# --------------------------------------------------------------------------- Q-06
# O `ROADMAP.md` dava fases por concluidas cujos aceites a auditoria derrubou. Desde
# 2026-11-09, "concluida" quer dizer "aceite verificado por teste", e a coluna "Prova"
# diz qual -- o aceite da R-007.

LINHA_DE_FASE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(✅|⚠️)([^|]*)\|\s*(.*?)\s*\|$")
MODULO_DE_TESTE = re.compile(r"`(test_[a-z0-9_]+)`")


def _linhas_da_tabela_de_status() -> list[str]:
    """As linhas de dados da tabela de status, sem cabecalho nem separador."""
    linhas = _texto(RAIZ / "docs" / "ROADMAP.md").splitlines()
    inicio = next(numero for numero, linha in enumerate(linhas) if linha.startswith("## Status"))
    dados = []
    for linha in linhas[inicio + 1 :]:
        nua = linha.strip()
        if nua.startswith("## "):
            break
        if not nua.startswith("|") or set(nua) <= set("|-: "):
            continue
        if nua.startswith("| Fase "):
            continue
        dados.append(nua)
    return dados


def _quadro_de_status() -> list[tuple[str, str, str]]:
    """(fase, sinal, prova) de cada linha da tabela de status do `ROADMAP.md`."""
    quadro = []
    for linha in _linhas_da_tabela_de_status():
        casa = LINHA_DE_FASE.match(linha)
        if casa:
            quadro.append((casa.group(1), casa.group(2), casa.group(4)))
    return quadro


def test_q06_every_row_of_the_status_table_carries_one_of_the_two_signs():
    """Sem isto os dois testes abaixo passam de graca: uma fase que o `match` nao casa
    simplesmente desaparece da conta. "Concluida" e "reaberta" sao os dois estados; nao ha
    terceiro, e nenhuma linha da tabela pode ficar fora."""
    dados = _linhas_da_tabela_de_status()

    assert len(dados) >= 14
    assert len(_quadro_de_status()) == len(dados)
    assert [fase for fase, _sinal, _prova in _quadro_de_status() if fase.startswith("9 ")]


def test_q06_every_phase_called_done_names_a_test_that_exists():
    faltando = []
    for fase, sinal, prova in _quadro_de_status():
        if sinal != "✅":
            continue
        modulos = MODULO_DE_TESTE.findall(prova)
        ausentes = [nome for nome in modulos if not (RAIZ / "tests" / f"{nome}.py").exists()]
        if not modulos or ausentes:
            faltando.append((fase, modulos, ausentes))

    assert not faltando


def test_q06_a_phase_the_audit_reopened_is_marked_and_points_at_the_finding():
    reabertas = [(fase, prova) for fase, sinal, prova in _quadro_de_status() if sinal == "⚠️"]

    assert reabertas
    for fase, prova in reabertas:
        assert re.search(r"[NLSUOQ]-\d{2}", prova), fase
        assert re.search(r"R-\d{3}", prova), fase
