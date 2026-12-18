"""Persistencia do trabalho: projeto `.plez`, autosave e recuperacao de sessao.

Principio do projeto (SPEC 0): **o texto bruto e o trabalho**. O PGN e apenas
uma saida derivada. Por isso o que se salva aqui e o texto bruto integral, mais
o estado necessario para retomar exatamente de onde se parou.

Formato `.plez` (ZIP):
    meta.json        versao, titulo, autor, fonte, idioma
    raw.txt          texto bruto completo (fonte da verdade)
    headers.json     template de cabecalho do livro
    dictionary.json  substituicoes OCR aprendidas neste projeto
    state.json       cursor, alertas ignorados, layout
"""

from __future__ import annotations

import errno
import json
import logging
import os
import shutil
import time
import zipfile
import zlib
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import BinaryIO

from ..core.header_patterns import HeaderPattern, HeaderPatternError, pattern_from_json
from ..core.recognition_record import RecognitionRecord, records_from_json
from ..core.substitutions import LAYER_PROJECT, Dictionary
from .durable_io import DurableWriteError, write_durable_text, write_durable_with
from .schemas import LoadWarning, ProjectFormatError, from_payload

logger = logging.getLogger(__name__)

PROJECT_SUFFIX = ".plez"
FORMAT_VERSION = 3
MAX_RECENT_FILES = 10
MAX_PROJECT_BACKUPS = 3

#: Sufixo do **original fixo**: a copia do `.plez` como ele estava no disco
#: quando o projeto abriu com avisos (R-103). A rotacao de `.bak` nao serve de
#: rede para ele, porque guarda so `MAX_PROJECT_BACKUPS` versoes -- na quarta
#: gravacao o original cairia fora da cadeia e sobrariam apenas copias do que o
#: programa conseguiu ler. Este nome fica fora da rotacao (`.bak`, `.bak.1`...)
#: e nao casa com o `*.plez` dos dialogos de abrir nem da lista de recentes.
PINNED_ORIGINAL_SUFFIX = ".original"


#: Sobrescreve o diretorio de dados. Serve a tres coisas, nesta ordem de
#: importancia: **teste** (sem isto a suite le as preferencias reais da maquina
#: -- um `locale` gravado num dia falha um teste no outro, e falha so ali),
#: instalacao portatil em pendrive, e diagnostico com um perfil limpo.
DATA_DIR_ENV_VAR = "PGN_LIVE_EDITOR_HOME"


def app_data_dir() -> Path:
    """Diretorio de dados do aplicativo, criado sob demanda."""
    override = os.environ.get(DATA_DIR_ENV_VAR, "").strip()
    if override:
        directory = Path(override)
    else:
        base = Path(os.environ.get("APPDATA") or Path.home())
        directory = base / "PGN Live Editor"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def recovery_dir() -> Path:
    directory = app_data_dir() / "recovery"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


@dataclass
class ProjectMeta:
    version: int = FORMAT_VERSION
    title: str = ""
    author: str = ""
    source: str = ""
    locale: str = "pt"
    # Kept separate from the legacy `locale` field so interface, chess
    # notation and OCR dictionary can evolve independently.
    interface_locale: str = "pt"
    notation_locale: str = "pt"
    #: Idioma so da linha principal (PGN ingles com comentarios em descritiva
    #: portuguesa); vazio e o mesmo de `notation_locale`.
    main_line_locale: str = ""
    dictionary_locale: str = "pt"
    saved_at: float = 0.0


@dataclass
class ProjectState:
    cursor_position: int = 0
    ignored_issue_tokens: list[str] = field(default_factory=list)
    # Indices das partidas ja conferidas. E o "12/64" da barra de status, e a
    # unica informacao do livro que o programa nao consegue deduzir do texto.
    completed_games: list[int] = field(default_factory=list)
    # Quantas vezes cada correcao ja foi aceita. Na terceira, o programa oferece
    # grava-la no dicionario -- e a parte "aprendiz" da SPEC 5.2.
    accepted_corrections: dict[str, int] = field(default_factory=dict)
    # Pagina do PDF que acompanha este trabalho, para reabrir onde parou.
    pdf_path: str = ""
    pdf_page: int = 0
    pdf_sha256: str = ""
    # Leituras de diagramas feitas pelo OCR, para revisão e auditoria após
    # reabrir o projeto. O dicionário é intencionalmente tolerante a futuras
    # versões do schema.
    diagram_records: list[dict[str, object]] = field(default_factory=list)
    # Tipados (R-302a); o JSON cru so existe em `project_to_parts`/`project_from_parts`.
    recognition_records: list[RecognitionRecord] = field(default_factory=list)
    # O padrao de cabecalho do livro (`core/header_patterns`), no JSON de
    # `pattern_to_json`: as linhas com que a pagina abre cada partida. Fica cru
    # aqui, como os registros de diagrama, para que um padrao que esta versao nao
    # entenda nao derrube a abertura do projeto; `header_patterns_of` o le.
    header_patterns: list[dict[str, object]] = field(default_factory=list)


@dataclass
class Project:
    """Um trabalho de transcricao em andamento."""

    raw_text: str = ""
    meta: ProjectMeta = field(default_factory=ProjectMeta)
    header_template: dict[str, str] = field(default_factory=dict)
    dictionary: Dictionary = field(default_factory=Dictionary)
    state: ProjectState = field(default_factory=ProjectState)
    path: Path | None = None
    # O que veio estragado no arquivo e voltou ao padrao (R-103). Nao e gravado.
    load_warnings: list[LoadWarning] = field(default_factory=list, compare=False)
    # O arquivo de onde este projeto veio quando parte dele nao deu para ler. O
    # disco ainda tem o que o programa nao leu, entao a primeira gravacao sobre
    # **este** caminho guarda o original fixo antes de sobrescrever
    # (`_pin_original`), e o campo volta a `None`. E `None` desde o comeco em
    # projeto novo, em texto importado e em quem abriu sem aviso nenhum; o
    # "Salvar como" noutro caminho nao o toca, porque la o original nao e
    # sobrescrito.
    partial_source: Path | None = field(default=None, compare=False)

    @property
    def display_name(self) -> str:
        if self.path:
            return self.path.stem
        return self.meta.title or "Sem título"


#: As quatro partes de configuracao do `.plez` e o que o usuario perde quando
#: uma delas esta la e nao da para ler. A frase vai dentro do aviso, entao fala
#: do trabalho que voltou ao padrao, nao do nome do campo (R-906).
LOST_WITHOUT_PART = {
    "meta.json": "título, autor, fonte e idiomas voltaram ao padrão",
    "state.json": "cursor, partidas concluídas e PDF voltaram ao padrão",
    "headers.json": "os cabeçalhos do livro ficaram vazios",
    "dictionary.json": "o dicionário deste projeto ficou vazio",
}

#: Parte presente que nao da para ler. Em `ValueError` entram os dois estragos
#: mais comuns, o JSON cortado (`JSONDecodeError`) e os bytes que nao sao UTF-8
#: (`UnicodeDecodeError`); depois vem o ZIP estragado, de CRC que nao fecha a
#: fluxo comprimido que acaba no meio. O `RecursionError` e o JSON aninhado
#: fundo demais: o decodificador desce um nivel de pilha por nivel de lista ou
#: objeto, e isso escapava da fronteira de carga como defeito do programa em vez
#: de parte ilegivel (SPEC_V3 §2.2).
UNREADABLE_PART_ERRORS = (ValueError, OSError, EOFError, zlib.error, zipfile.BadZipFile, RecursionError)


def _read_json_payload(archive: zipfile.ZipFile, name: str) -> tuple[object, list[LoadWarning]]:
    """O JSON como veio (qualquer tipo), mais o que impediu de ler a parte (R-906).

    Quem valida o **conteudo** continua sendo o `from_payload`. Aqui se separam
    dois casos que antes davam o mesmo `{}` calado -- e `{}` e dicionario
    valido, entao o `from_payload` entregava os padroes sem um aviso:

    - parte **ausente**: padrao, sem aviso. E o arquivo antigo abrindo, a mesma
      regra do campo ausente em `schemas`;
    - parte **presente e ilegivel**: padrao + aviso dizendo qual parte e o que
      voltou ao padrao. Era por aqui que o trabalho sumia sem uma palavra.
    """
    try:
        data = archive.read(name)
    except KeyError:
        return {}, []
    except UNREADABLE_PART_ERRORS as exc:
        return {}, [_unreadable_part(name, exc)]
    try:
        return json.loads(data.decode("utf-8")), []
    except UNREADABLE_PART_ERRORS as exc:
        return {}, [_unreadable_part(name, exc)]


def _unreadable_part(name: str, exc: Exception) -> LoadWarning:
    return LoadWarning(name, "*", str(exc)[:60], f"não deu para ler; {LOST_WITHOUT_PART[name]}")


def _read_json(archive: zipfile.ZipFile, name: str, fallback: dict) -> dict:
    # O aviso de parte ilegivel morre aqui de proposito: quem chama so quer a
    # versao do formato, e o `load_project` relata a mesma parte ao abrir.
    payload, _unreadable = _read_json_payload(archive, name)
    return payload if isinstance(payload, dict) else dict(fallback)


def validate_project_archive(path: Path) -> list[str]:
    """O que impede abrir o projeto, em frases para o usuario (nunca le o texto).

    So tres coisas impedem: nao ser ZIP, faltar `raw.txt` (a fonte da verdade) e
    ser de um formato mais novo. `meta.json`/`state.json` estragados nao
    impedem: o projeto abre com o texto e avisos (`Project.load_warnings`).
    """
    if not zipfile.is_zipfile(path):
        return ["O arquivo não é um ZIP de projeto válido."]
    problems: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as archive:
            if "raw.txt" not in set(archive.namelist()):
                problems.append("Falta raw.txt, a fonte de verdade do projeto.")
            meta, _ = from_payload(ProjectMeta, _read_json(archive, "meta.json", {}), source="meta.json")
            if meta.version > FORMAT_VERSION:
                problems.append(f"Projeto usa o formato {meta.version}, mas esta versão entende até {FORMAT_VERSION}.")
    except (OSError, zipfile.BadZipFile) as exc:
        problems.append(f"Não foi possível ler o projeto: {exc}")
    return problems


def _with_project_suffix(path: Path) -> Path:
    """O caminho com `.plez` no fim, o unico lugar que decide isso.

    Antes a regra era "se nao tem sufixo, poe `.plez`" -- e o sufixo de "Yusupov
    vol.2" e ".2". Todo titulo de livro de xadrez tem ponto (volume, numero de
    lance, `6.Bg5`): o arquivo era gravado sem extensao nenhuma e o filtro
    `*.plez` do dialogo de abrir o escondia, com o trabalho dentro. Comparacao
    sem caixa porque no Windows `Livro.PLEZ` e o mesmo arquivo, e um segundo
    sufixo deixaria `Livro.PLEZ.plez`.
    """
    if path.suffix.lower() == PROJECT_SUFFIX:
        return path
    return path.with_name(path.name + PROJECT_SUFFIX)


def pinned_original_path(path: Path) -> Path:
    """`x.plez.original` -- onde fica o original de um `x.plez` que abriu com avisos."""
    return path.with_name(path.name + PINNED_ORIGINAL_SUFFIX)


def _usable_pin(pin: Path) -> bool:
    """O original fixo que ja esta no disco vale como original?

    So duas coisas o desqualificam, e nenhuma delas julga o **conteudo**: nao
    ser arquivo comum (uma pasta com esse nome) e ter zero byte. O programa nao
    tem como saber se um `.plez` cortado foi cortado -- ele abre com avisos de
    proposito --, entao a garantia de copia inteira vem de o pin ser gravado de
    uma vez (`write_durable_with`), nao de uma conferencia depois.
    """
    try:
        return pin.is_file() and pin.stat().st_size > 0
    except OSError:
        return False


def _copy_bytes(source: Path, stream: BinaryIO) -> None:
    """Copia `source` para `stream` em pedacos: um livro inteiro nao cabe na memoria de graca."""
    with source.open("rb") as handle:
        shutil.copyfileobj(handle, stream)


def _pin_original(project: Project, path: Path) -> None:
    """Guarda o original fixo antes da primeira gravacao sobre um arquivo lido em parte.

    Sobrescrever um `.plez` que abriu com avisos apaga o que o programa nao
    conseguiu ler, e o arquivo no disco e a unica copia completa daquilo. A
    copia vai para um nome proprio, feita **uma vez** e nunca sobrescrita --
    inclusive a que ficou de uma sessao anterior, que e mais original ainda.

    A copia passa pelo `durable_io`: temporario, `fsync`, troca. Um `copy2` nao
    e atomico, e uma queda de energia no meio dele deixava no lugar do original
    um arquivo cortado -- que a gravacao seguinte aceitava como original, e dai
    o arquivo bom caia da cadeia de `.bak` e nao sobrava copia nenhuma.

    Nao da para copiar? A gravacao nao acontece. Entre o trabalho que esta no
    editor (que continua la, no snapshot de recuperacao, e cabe noutro caminho
    por "Salvar como") e o que so existe dentro deste arquivo, o arquivo pesa
    mais: perde-lo e definitivo. Pela mesma razao, um nome de original ocupado
    por algo que nao e arquivo com conteudo (pasta, arquivo de zero byte)
    **recusa** a gravacao: o programa nao sabe o que e aquilo, e apagar ou
    escrever por cima do que ele nao escreveu seria apagar o que a pessoa pos
    ali. Quem decide e ela, tirando aquilo do caminho.
    """
    if project.partial_source != path or not path.is_file():
        return
    pin = pinned_original_path(path)
    if pin.exists():
        if not _usable_pin(pin):
            raise DurableWriteError(
                errno.EEXIST,
                f"Já existe {pin.name} ao lado do projeto, e não é um arquivo com conteúdo "
                "(está vazio ou é uma pasta). Nada foi gravado: é esse nome que guarda a única "
                "cópia completa do que este arquivo tem e o programa não leu, e o programa não "
                "apaga nem escreve por cima do que não foi ele que pôs ali. Tire-o do caminho e "
                'salve de novo, ou use "Salvar como" noutro arquivo.',
                str(path),
            )
        project.partial_source = None
        return
    try:
        write_durable_with(pin, lambda stream: _copy_bytes(path, stream), backups=0)
    except OSError as exc:
        raise DurableWriteError(
            exc.errno,
            f"Não foi possível guardar o original de {path.name} em {pin.name} ({exc}). "
            "Nada foi gravado, para não perder o que esse arquivo tem e o programa não leu.",
            str(path),
        ) from exc
    # O original esta a salvo: daqui em diante o arquivo e so mais um projeto,
    # e quem gravou sabe, pelo campo vazio, que esta gravacao o guardou.
    project.partial_source = None
    logger.info("Original de %s guardado em %s", path.name, pin)


def save_project(project: Project, path: Path) -> Path:
    """Grava o projeto pelo `durable_io`: falhar no meio nunca tira o projeto do disco."""
    path = _with_project_suffix(path)
    _pin_original(project, path)

    project.meta.version = FORMAT_VERSION
    project.meta.saved_at = time.time()

    parts = project_to_parts(project)

    def write_archive(stream) -> None:
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("meta.json", json.dumps(parts["meta"], ensure_ascii=False, indent=2))
            archive.writestr("raw.txt", project.raw_text)
            archive.writestr("headers.json", json.dumps(parts["headers"], ensure_ascii=False, indent=2))
            archive.writestr("dictionary.json", json.dumps(parts["dictionary"], ensure_ascii=False, indent=2))
            archive.writestr("state.json", json.dumps(parts["state"], ensure_ascii=False, indent=2))

    write_durable_with(path, write_archive, backups=MAX_PROJECT_BACKUPS)
    project.path = path
    return path


def load_project(path: Path) -> Project:
    """Le um `.plez`. Levanta ValueError se o arquivo nao for um projeto valido."""
    schema_problems = validate_project_archive(path)
    if schema_problems:
        raise ProjectFormatError("Projeto inválido: " + " ".join(schema_problems))

    with zipfile.ZipFile(path, "r") as archive:
        names = set(archive.namelist())
        if "raw.txt" not in names:
            raise ProjectFormatError("Projeto inválido: não contem o texto bruto (raw.txt).")

        try:
            raw_bytes = archive.read("raw.txt")
        except UNREADABLE_PART_ERRORS as exc:
            # A fonte da verdade nao tem padrao a que voltar, entao isto e
            # recusa, nao aviso. Sai como `ProjectFormatError` porque e o
            # `ValueError` que a janela pega: um `zipfile.BadZipFile` escapava
            # dela e chegava ao usuario como traceback.
            raise ProjectFormatError(f"Projeto inválido: não deu para ler o texto bruto (raw.txt): {exc}") from exc
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        text_warnings = []
        if "�" in raw_text and "�".encode() not in raw_bytes:
            text_warnings.append(LoadWarning("raw.txt", "texto", "UTF-8", "tinha bytes inválidos, trocados por �"))
        payloads: dict[str, object] = {}
        unreadable: list[LoadWarning] = []
        for name in LOST_WITHOUT_PART:
            payloads[name], part_warnings = _read_json_payload(archive, name)
            unreadable.extend(part_warnings)
        project = project_from_parts(
            raw_text=raw_text,
            meta_payload=payloads["meta.json"],
            state_payload=payloads["state.json"],
            headers_payload=payloads["headers.json"],
            dictionary_payload=payloads["dictionary.json"],
            path=path,
            warnings=[*text_warnings, *unreadable],
        )
    if project.load_warnings:
        # Este arquivo tem no disco o que nao foi lido, e so ele. A gravacao
        # sobre ele guarda o original fixo antes (ver `_pin_original`).
        project.partial_source = path
    return project


def project_to_parts(project: Project) -> dict[str, object]:
    """As cinco partes de um projeto, como JSON. O `.plez` e o snapshot de recuperacao gravam isto."""
    records = project.state.recognition_records
    return {
        "meta": asdict(project.meta),
        "raw_text": project.raw_text,
        "headers": dict(project.header_template),
        "dictionary": {"entries": project.dictionary.to_list()},
        # Os registros saem daqui por `to_json`, nao pelo `asdict`. Sem o
        # `replace` que os tira da frente, o `asdict` descia em cada um deles e
        # no `RecordSource` de dentro -- num livro de 76 mil registros, 152 mil
        # dicionarios construidos para serem jogados fora na linha seguinte, a
        # cada autosave. O `replace` nao copia o resto: so monta outro
        # `ProjectState` apontando para as mesmas listas.
        "state": asdict(replace(project.state, recognition_records=[]))
        | {"recognition_records": [record.to_json() for record in records]},
    }


def project_from_parts(
    *,
    raw_text: str,
    meta_payload: object,
    state_payload: object,
    headers_payload: object,
    dictionary_payload: object,
    path: Path | None,
    warnings: list[LoadWarning] | None = None,
) -> Project:
    """O inverso de `project_to_parts`, tolerante campo a campo (R-103).

    Levanta `ProjectFormatError` so para formato mais novo que esta versao.
    """
    meta, meta_warnings = from_payload(ProjectMeta, meta_payload, source="meta.json")
    stored_version = meta.version if isinstance(meta_payload, dict) and "version" in meta_payload else 1
    if stored_version > FORMAT_VERSION:
        raise ProjectFormatError(
            f"Projeto usa o formato {stored_version}, mas esta versão entende até {FORMAT_VERSION}."
        )
    # Formato 1 guardava um `locale` so para tres coisas independentes.
    for name in ("interface_locale", "notation_locale", "dictionary_locale"):
        if not isinstance(meta_payload, dict) or name not in meta_payload:
            setattr(meta, name, meta.locale)
    meta.version = FORMAT_VERSION
    records_payload: object = []
    if isinstance(state_payload, dict):
        state_payload = dict(state_payload)
        records_payload = state_payload.pop("recognition_records", [])
    state, state_warnings = from_payload(ProjectState, state_payload, source="state.json")
    state.recognition_records, dropped = records_from_json(records_payload)
    if dropped:
        state_warnings.append(
            LoadWarning("state.json", "recognition_records", "", f"{dropped} registro(s) inválido(s) descartado(s)")
        )
    headers, header_warnings = _parse_headers(headers_payload)
    return Project(
        raw_text=raw_text,
        meta=meta,
        header_template=headers,
        # `from_payload` le tanto o formato novo (lista com escopo) quanto
        # o antigo (mapa simples) -- projeto salvo antes da fase 5 abre.
        dictionary=Dictionary.from_payload(
            dictionary_payload if isinstance(dictionary_payload, dict) else {}, LAYER_PROJECT
        ),
        state=state,
        path=path,
        load_warnings=[*(warnings or []), *meta_warnings, *state_warnings, *header_warnings],
    )


def header_patterns_of(state: ProjectState) -> tuple[list[HeaderPattern], list[str]]:
    """Os padroes de cabecalho do projeto que dao para ler, e o problema de cada um que nao da."""
    patterns: list[HeaderPattern] = []
    problems: list[str] = []
    for number, payload in enumerate(state.header_patterns, start=1):
        try:
            patterns.append(pattern_from_json(payload))
        except HeaderPatternError as exc:
            problems.append(f"Padrão de cabeçalho {number} do projeto: {exc}")
    return patterns, problems


def _parse_headers(payload: object) -> tuple[dict[str, str], list[LoadWarning]]:
    if not isinstance(payload, dict):
        return {}, [LoadWarning("headers.json", "*", repr(payload)[:40], "não é um objeto; cabeçalhos vazios")]
    headers = {key: value for key, value in payload.items() if isinstance(key, str) and isinstance(value, str)}
    if len(headers) == len(payload):
        return headers, []
    return headers, [
        LoadWarning("headers.json", "*", "", f"{len(payload) - len(headers)} cabeçalho(s) inválido(s) descartado(s)")
    ]


def import_text_file(path: Path) -> str:
    """Le .pgn/.txt tolerando codificacoes comuns de material digitalizado."""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------
# Autosave / recuperacao
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Arquivos recentes
# --------------------------------------------------------------------------


def _recent_file() -> Path:
    return app_data_dir() / "recent.json"


def load_recent_files() -> list[Path]:
    target = _recent_file()
    if not target.is_file():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    # Arquivo que sumiu **fica** na lista (R-108): quase sempre e passageiro --
    # pasta de rede, OneDrive sincronizando, pendrive fora. Quem mostra decide
    # como avisar; so `MAX_RECENT_FILES` limita o tamanho.
    return [Path(entry) for entry in payload if isinstance(entry, str) and entry]


def remember_recent_file(path: Path) -> list[Path]:
    entries = [entry for entry in load_recent_files() if entry != path]
    entries.insert(0, path)
    entries = entries[:MAX_RECENT_FILES]
    try:
        write_durable_text(_recent_file(), json.dumps([str(entry) for entry in entries], ensure_ascii=False, indent=2))
    except OSError:
        # A lista de recentes e conveniencia: perde-la nao custa trabalho.
        logger.warning("Lista de recentes nao gravada", exc_info=True)
    return entries
