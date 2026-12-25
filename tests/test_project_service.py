"""Fase 1: o trabalho nao pode ser perdido."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from dataclasses import asdict
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.core.recognition_record import RecognitionRecord, RecordSource, ReviewAction
from pgn_live_editor.core.substitutions import SCOPE_PREFIX, Dictionary, Substitution
from pgn_live_editor.services import project_service
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.services.durable_io import DurableWriteError
from pgn_live_editor.services.project_service import (
    PROJECT_SUFFIX,
    Project,
    ProjectMeta,
    ProjectState,
    import_text_file,
    load_project,
    load_recent_files,
    remember_recent_file,
    save_project,
    validate_project_archive,
)
from pgn_live_editor.services.schemas import ProjectFormatError

BOOK_TEXT = (
    '[Event "XIV Campeonato Soviético"]\n'
    '[White "V. SMYSLOV"]\n\n'
    "{Defesa Siciliana} 1.e4 c5 2.Nf3 e6 3.d4 cxd4 (3... Nf6 4.e5) 4.Nxd4\n"
)


class ProjectRoundTripTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)

    def test_saved_project_reopens_with_everything_intact(self):
        project = Project(
            raw_text=BOOK_TEXT,
            meta=ProjectMeta(title="Smyslov", author="V. Smyslov", source="Livro X", locale="pt"),
            header_template={"Event": "Torneio", "Site": "Moscou"},
            dictionary=Dictionary([Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX)]),
            state=ProjectState(cursor_position=42, ignored_issue_tokens=["[D]"]),
        )

        path = save_project(project, self.tmp / "trabalho")
        reopened = load_project(path)

        self.assertEqual(PROJECT_SUFFIX, path.suffix)
        self.assertEqual(BOOK_TEXT, reopened.raw_text)
        self.assertEqual("Smyslov", reopened.meta.title)
        self.assertEqual("pt", reopened.meta.locale)
        self.assertEqual({"Event": "Torneio", "Site": "Moscou"}, reopened.header_template)
        self.assertEqual({"tD": "N"}, reopened.dictionary.prefix_map("pt"))
        self.assertEqual(SCOPE_PREFIX, list(reopened.dictionary)[0].scope)
        self.assertEqual(42, reopened.state.cursor_position)
        self.assertEqual(["[D]"], reopened.state.ignored_issue_tokens)
        self.assertGreater(reopened.meta.saved_at, 0.0)

    def test_diagram_ocr_records_survive_round_trip(self):
        project = Project(
            raw_text='[FEN "8/8/8/8/8/8/4K3/4k3 b - - 0 1"]',
            state=ProjectState(
                diagram_records=[
                    {
                        "pdf_path": "livro.pdf",
                        "page": 12,
                        "diagram": 2,
                        "fen": "8/8/8/8/8/8/4K3/4k3 b - - 0 1",
                        "review": "pending",
                    }
                ]
            ),
        )

        reopened = load_project(save_project(project, self.tmp / "diagramas"))

        self.assertEqual(1, len(reopened.state.diagram_records))
        self.assertEqual(12, reopened.state.diagram_records[0]["page"])
        self.assertEqual("pending", reopened.state.diagram_records[0]["review"])

    def test_the_saved_state_is_the_same_bytes_the_old_whole_asdict_produced(self):
        """A conta que autorizou tirar os registros do `asdict` do autosave.

        O `asdict` descia em cada registro tipado e no `RecordSource` de dentro,
        e a linha seguinte jogava tudo fora e gravava o `to_json`. Tirar os
        registros da frente nao muda **um byte** do que vai para o disco, e esta
        comparacao e o que prova isso -- ela passa antes e depois, de proposito.
        """
        project = Project(raw_text="1. e4", state=ProjectState(cursor_position=9, completed_games=[1]))
        project.state.recognition_records = [
            RecognitionRecord(
                source_id=f"t{index}",
                raw_text="Cf3",
                normalized_text="Nf3",
                interpretation="MOVE_CANDIDATE",
                confidence="low",
                source=RecordSource(start=index, end=index + 3, document_sha256="ab" * 32, page=index),
                action=ReviewAction.ACCEPTED,
                decision="Nf3",
                candidates=("Nf3", "Nf6"),
                game=index,
                decided_at=1.7e9 + index,
            )
            for index in range(3)
        ]
        whole_asdict = asdict(project.state) | {
            "recognition_records": [record.to_json() for record in project.state.recognition_records]
        }

        state = project_service.project_to_parts(project)["state"]

        self.assertEqual(whole_asdict, state)
        self.assertEqual(
            json.dumps(whole_asdict, ensure_ascii=False, indent=2),
            json.dumps(state, ensure_ascii=False, indent=2),
            "o texto gravado em state.json mudou",
        )
        reopened = load_project(save_project(project, self.tmp / "registros"))
        self.assertEqual(project.state.recognition_records, reopened.state.recognition_records)

    def test_the_diagram_provenance_survives_the_project_file(self):
        """R-504: o `.plez` guarda a proveniencia inteira, e a leitura volta igual."""
        provenance = DiagramProvenance.from_record(
            {
                "fen": "r3k2r/8/8/8/8/8/8/R3K2R b - - 0 23",
                "side_source": "caption-move",
                "side_conflicting": True,
                "castling": "KQkq",
                "castling_source": "inferred",
                "repaired_squares": ["e1"],
                "square_confidence": {"a8": 0.9871, "e1": 0.4123},
                "model_sha256": "a" * 64,
                "model_arch": "cnn-32-64-gap",
                "orientation_margin": -0.12,
                "detection_warnings": ["Imagens embutidas da página ilegíveis (x); detecção só por contorno."],
            }
        )
        reading = DiagramRecognition(
            index=2,
            provenance=provenance,
            min_confidence=0.97,
            mean_confidence=0.99,
            uncertain_squares=(),
            rotation=180,
            orientation_ambiguous=True,
            is_legal=True,
            problems=(),
            bbox_pdf=(1.0, 2.0, 3.0, 4.0),
            detection_source="contour",
            source_root="nativo",
        )
        project = Project(
            raw_text="1.e4",
            state=ProjectState(diagram_records=[reading.to_record(pdf_path="livro.pdf", page=12)]),
        )

        reopened = load_project(save_project(project, self.tmp / "proveniencia"))

        (record,) = reopened.state.diagram_records
        self.assertEqual(reading, DiagramRecognition.from_record(record))
        self.assertEqual(-0.12, record["orientation_margin"])

    def test_a_project_saved_before_the_scoped_dictionary_still_opens(self):
        """Formato antigo: `dictionary.json` era um mapa simples."""
        path = save_project(Project(raw_text="1.e4"), self.tmp / "antigo")
        with zipfile.ZipFile(path) as archive:
            kept = {name: archive.read(name) for name in archive.namelist()}
        kept["dictionary.json"] = b'{"Bh5": "Bb5"}'

        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, payload in kept.items():
                archive.writestr(name, payload)

        reopened = load_project(path)

        self.assertEqual({"Bh5": "Bb5"}, reopened.dictionary.token_map("pt"))

    def test_a_project_saved_with_the_dictionary_option_opens_quietly(self):
        """Fase 95: a opcao "Dicionario OCR" saiu; o `meta.json` antigo ainda a traz."""
        path = save_project(Project(raw_text="1.e4"), self.tmp / "opcao")
        with zipfile.ZipFile(path) as archive:
            kept = {name: archive.read(name) for name in archive.namelist()}
        kept["meta.json"] = json.dumps({**json.loads(kept["meta.json"]), "dictionary_locale": "fr"}).encode()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, payload in kept.items():
                archive.writestr(name, payload)

        reopened = load_project(path)

        self.assertEqual([], reopened.load_warnings)
        with zipfile.ZipFile(save_project(reopened, path)) as archive:
            self.assertNotIn("dictionary_locale", json.loads(archive.read("meta.json")))

    def test_accented_text_survives_the_zip(self):
        text = "{Excelente desenvolvimento das pretas. Ameaça mate.} 1.e4 e5"
        path = save_project(Project(raw_text=text), self.tmp / "acentos")

        self.assertEqual(text, load_project(path).raw_text)

    def test_saving_over_an_existing_project_is_atomic(self):
        path = save_project(Project(raw_text="versão 1"), self.tmp / "trabalho")
        save_project(Project(raw_text="versão 2"), path)

        self.assertEqual("versão 2", load_project(path).raw_text)
        self.assertEqual([], list(self.tmp.glob("*.tmp")), "sobrou arquivo temporario")
        self.assertEqual(1, len(list(self.tmp.glob(f"*{PROJECT_SUFFIX}"))))

    def test_project_backups_rotate_without_replacing_the_current_file(self):
        path = save_project(Project(raw_text="versão 0"), self.tmp / "rotativo")
        for version in range(1, 5):
            save_project(Project(raw_text=f"versão {version}"), path)

        self.assertEqual("versão 4", load_project(path).raw_text)
        self.assertEqual("versão 3", load_project(path.with_suffix(".plez.bak")).raw_text)
        self.assertEqual("versão 2", load_project(path.with_suffix(".plez.bak.1")).raw_text)
        self.assertEqual("versão 1", load_project(path.with_suffix(".plez.bak.2")).raw_text)

    def test_a_save_that_fails_at_the_last_step_keeps_the_project_on_disk(self):
        # S-02: antes, o projeto ia para `.bak` antes da troca final; se ela
        # falhasse (antivirus, OneDrive), nao sobrava projeto no caminho.
        path = save_project(Project(raw_text="versão 1"), self.tmp / "frágil")
        save_project(Project(raw_text="versão 2"), path)
        real_replace = os.replace

        def failing_final_swap(source, target):
            # `Path.replace` tambem passa por aqui; so a troca que poe o
            # arquivo novo no lugar do projeto falha.
            if Path(target) == path:
                raise OSError("disco cheio")
            return real_replace(source, target)

        with mock.patch("os.replace", failing_final_swap), self.assertRaises(OSError):
            save_project(Project(raw_text="versão 3"), path)

        self.assertEqual("versão 2", load_project(path).raw_text)
        self.assertEqual("versão 1", load_project(path.with_suffix(".plez.bak")).raw_text)

    def test_opening_a_file_that_is_not_a_project_fails_clearly(self):
        stray = self.tmp / "qualquer.plez"
        stray.write_text("isto não e um zip", encoding="utf-8")

        with self.assertRaises(ValueError):
            load_project(stray)

    def test_opening_a_zip_without_raw_text_fails_clearly(self):
        broken = self.tmp / "quebrado.plez"
        with zipfile.ZipFile(broken, "w") as archive:
            archive.writestr("meta.json", "{}")

        with self.assertRaises(ValueError):
            load_project(broken)

    def test_schema_validation_accepts_current_project_and_reports_missing_raw(self):
        path = save_project(Project(raw_text="1.e4"), self.tmp / "validado")
        self.assertEqual([], validate_project_archive(path))
        broken = self.tmp / "sem-raw.plez"
        with zipfile.ZipFile(broken, "w") as archive:
            archive.writestr("meta.json", "{}")
        self.assertTrue(any("raw.txt" in item for item in validate_project_archive(broken)))


class ProjectNameTests(unittest.TestCase):
    """O nome digitado vira sempre um `*.plez`, que e o que o dialogo de abrir mostra.

    A regra antiga era "se nao tem sufixo, poe `.plez`", e todo titulo de livro
    de xadrez tem ponto: "Yusupov vol.2", "Najdorf 6.Bg5". O arquivo era gravado
    sem extensao nenhuma e o filtro `*.plez` o escondia -- o trabalho estava no
    disco e a pessoa nao o achava por onde o procurasse.
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)

    def test_a_name_with_a_dot_gets_the_project_suffix_and_reopens(self):
        for typed in ("Yusupov vol.2", "Dvoretsky vol. 3", "Najdorf 6.Bg5", "Mastering endgames"):
            with self.subTest(typed=typed):
                saved = save_project(Project(raw_text="1. e4"), self.tmp / typed)

                self.assertEqual(typed + PROJECT_SUFFIX, saved.name)
                self.assertEqual("1. e4", load_project(saved).raw_text)

    def test_nothing_saved_falls_outside_the_open_dialog_filter(self):
        for typed in ("Yusupov vol.2", "Najdorf 6.Bg5", "livro.plez"):
            save_project(Project(raw_text="1. e4"), self.tmp / typed)

        hidden = [path.name for path in self.tmp.iterdir() if path.suffix.lower() != PROJECT_SUFFIX]

        self.assertEqual([], hidden)

    def test_a_name_that_already_ends_in_plez_keeps_one_suffix(self):
        for typed in ("livro.plez", "LIVRO.PLEZ", "Mastering minor piece endgames .plez"):
            with self.subTest(typed=typed):
                saved = save_project(Project(raw_text="1. e4"), self.tmp / typed)

                self.assertEqual(typed, saved.name)

    def test_the_pinned_original_still_recognizes_the_file_it_opened(self):
        """O `_pin_original` compara o caminho **ja** normalizado (`.plez` no nome)."""
        path = save_project(project_with_every_part(), self.tmp / "Yusupov vol.2")
        truncate_member(path, "state.json")
        original = path.read_bytes()
        project = load_project(path)
        self.assertTrue(project.load_warnings)

        save_project(project, path)

        self.assertEqual(original, project_service.pinned_original_path(path).read_bytes())

    def test_a_damaged_file_without_the_suffix_is_left_alone_instead_of_pinned(self):
        """Gravar põe `.plez` no nome, entao o arquivo de origem nao e sobrescrito.

        Nao sendo sobrescrito, nao ha original a guardar -- a mesma regra do
        "Salvar como" noutro caminho.
        """
        legacy = self.tmp / "Yusupov vol.2"
        save_project(project_with_every_part(), self.tmp / "fonte.plez").replace(legacy)
        truncate_member(legacy, "state.json")
        original = legacy.read_bytes()
        project = load_project(legacy)
        self.assertEqual(legacy, project.partial_source)

        saved = save_project(project, legacy)

        self.assertEqual("Yusupov vol.2.plez", saved.name)
        self.assertEqual(original, legacy.read_bytes(), "o arquivo de origem foi mexido")
        self.assertEqual([], list(self.tmp.glob(f"*{project_service.PINNED_ORIGINAL_SUFFIX}")))

    def test_the_window_save_as_puts_the_suffix_on_a_dotted_name(self):
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from window_driver import save_project_as, type_text

        from pgn_live_editor.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        type_text(window, "1. e4 c5")

        save_project_as(window, self.tmp / "Yusupov vol.2")

        self.assertEqual(["Yusupov vol.2.plez"], [path.name for path in self.tmp.iterdir()])
        self.assertEqual("1. e4 c5", load_project(self.tmp / "Yusupov vol.2.plez").raw_text)


def _members(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _rewrite(path: Path, members: dict[str, bytes], *, stored: bool = False) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def truncate_member(path: Path, member: str) -> None:
    """Corta a parte no meio: o ZIP fica intacto e o JSON acaba sem fechar."""
    members = _members(path)
    members[member] = members[member][: len(members[member]) // 2]
    _rewrite(path, members)


def drop_member(path: Path, member: str) -> None:
    members = _members(path)
    del members[member]
    _rewrite(path, members)


def break_member_checksum(path: Path, member: str) -> None:
    """Zera os bytes gravados da parte sem mudar o tamanho: o CRC do ZIP deixa de fechar.

    E o estrago de disco de verdade -- setor ruim, copia interrompida --,
    diferente do JSON cortado, que e um ZIP valido com texto incompleto.
    """
    members = _members(path)
    _rewrite(path, members, stored=True)
    data = bytearray(path.read_bytes())
    start = data.index(members[member])
    data[start : start + len(members[member])] = bytes(len(members[member]))
    path.write_bytes(bytes(data))


def project_with_every_part() -> Project:
    """Projeto com as cinco partes preenchidas, para medir o que uma parte ilegivel custa."""
    return Project(
        raw_text=BOOK_TEXT,
        meta=ProjectMeta(title="Smyslov", author="V. Smyslov", interface_locale="en", notation_locale="en"),
        header_template={"Event": "Torneio", "Site": "Moscou"},
        dictionary=Dictionary([Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX)]),
        state=ProjectState(cursor_position=42, completed_games=[0, 2, 5]),
    )


class UnreadableProjectPartTests(unittest.TestCase):
    """Parte do `.plez` presente e ilegivel avisa, em vez de voltar ao padrao calada (R-906).

    Antes, `_read_json_payload` devolvia `{}` para qualquer falha. `{}` e
    dicionario valido, entao `from_payload` entregava os padroes sem um aviso e
    `load_warnings` ficava vazio: titulo, idiomas, partidas concluidas,
    cabecalhos do livro e o dicionario do projeto voltavam ao padrao em
    silencio, e a janela abria dizendo so "Projeto aberto".
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)
        self.path = save_project(project_with_every_part(), self.tmp / "livro")

    def test_a_truncated_state_warns_and_names_what_went_back_to_default(self):
        truncate_member(self.path, "state.json")

        project = load_project(self.path)

        self.assertEqual(BOOK_TEXT, project.raw_text)
        self.assertEqual([], project.state.completed_games)
        self.assertEqual(0, project.state.cursor_position)
        (warning,) = project.load_warnings
        self.assertEqual("state.json", warning.source)
        self.assertIn("partidas concluídas", str(warning))

    def test_a_truncated_meta_warns_and_names_the_languages(self):
        truncate_member(self.path, "meta.json")

        project = load_project(self.path)

        self.assertEqual("", project.meta.title)
        self.assertEqual("pt", project.meta.interface_locale)
        (warning,) = project.load_warnings
        self.assertEqual("meta.json", warning.source)
        self.assertIn("idiomas", str(warning))

    def test_truncated_headers_warn_and_name_the_book_headers(self):
        truncate_member(self.path, "headers.json")

        project = load_project(self.path)

        self.assertEqual({}, project.header_template)
        (warning,) = project.load_warnings
        self.assertEqual("headers.json", warning.source)
        self.assertIn("cabeçalho", str(warning))

    def test_a_truncated_dictionary_warns_and_names_the_project_layer(self):
        truncate_member(self.path, "dictionary.json")

        project = load_project(self.path)

        self.assertEqual([], project.dictionary.to_list())
        (warning,) = project.load_warnings
        self.assertEqual("dictionary.json", warning.source)
        self.assertIn("dicionário", str(warning))

    def test_a_part_with_a_bad_checksum_warns_instead_of_escaping_as_a_zip_error(self):
        break_member_checksum(self.path, "state.json")

        project = load_project(self.path)

        self.assertEqual([], project.state.completed_games)
        self.assertEqual(["state.json"], [warning.source for warning in project.load_warnings])

    def test_a_part_that_is_simply_missing_opens_without_a_warning(self):
        """Ausente e o caso normal do arquivo antigo, como campo ausente em `schemas`: nada a dizer."""
        for member in ("meta.json", "state.json", "headers.json", "dictionary.json"):
            with self.subTest(member=member):
                path = save_project(project_with_every_part(), self.tmp / f"sem-{member}")
                drop_member(path, member)

                self.assertEqual([], load_project(path).load_warnings)

    def test_an_unreadable_raw_text_fails_with_the_error_the_window_catches(self):
        """A fonte da verdade ilegivel nao abre, e o erro e um `ValueError` -- o que a janela pega."""
        break_member_checksum(self.path, "raw.txt")

        with self.assertRaises(ProjectFormatError):
            load_project(self.path)

    def test_the_unreadable_file_survives_the_next_save_in_the_backup_chain(self):
        """A gravacao seguinte nao apaga a copia recuperavel: ela vai para o `.bak`.

        A cadeia de `.bak` so aguenta as tres gravacoes seguintes; o original
        fixo e que guarda este arquivo para sempre (`PinnedOriginalTests`).
        """
        truncate_member(self.path, "state.json")
        unreadable = self.path.read_bytes()

        save_project(load_project(self.path), self.path)

        self.assertEqual(unreadable, self.path.with_name(self.path.name + ".bak").read_bytes())


class PinnedOriginalTests(unittest.TestCase):
    """Quem abriu com avisos tem o original guardado fixo, fora da rotacao de `.bak`.

    O arquivo no disco e a unica copia completa do que o programa nao conseguiu
    ler. A rotacao guarda `MAX_PROJECT_BACKUPS` versoes, entao na quarta
    gravacao o original saia da cadeia e sobravam so copias do que foi lido --
    o estrago ficava definitivo sem ninguem tocar no arquivo de novo.
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)

    def damaged_project(self, name: str = "livro") -> tuple[Path, bytes]:
        """Um `.plez` com `state.json` cortado no disco, e os bytes dele."""
        path = save_project(project_with_every_part(), self.tmp / name)
        truncate_member(path, "state.json")
        return path, path.read_bytes()

    def pins(self) -> list[Path]:
        return sorted(self.tmp.glob(f"*{project_service.PINNED_ORIGINAL_SUFFIX}"))

    def test_the_original_bytes_survive_four_saves_over_the_file(self):
        path, original = self.damaged_project()
        project = load_project(path)

        for _ in range(4):
            save_project(project, path)

        pin = project_service.pinned_original_path(path)
        self.assertEqual(original, pin.read_bytes(), "o original nao ficou guardado")
        self.assertNotIn(
            original,
            [backup.read_bytes() for backup in self.tmp.glob("*.plez.bak*")],
            "a rotacao de .bak ja empurrou o original para fora da cadeia",
        )

    def test_a_pin_from_an_earlier_session_is_never_overwritten(self):
        path, _original = self.damaged_project()
        pin = project_service.pinned_original_path(path)
        pin.write_bytes(b"original de uma sessao anterior")

        save_project(load_project(path), path)
        save_project(load_project(path), path)

        self.assertEqual(b"original de uma sessao anterior", pin.read_bytes())
        # E a gravacao acontece: o original ja guardado nao a impede.
        self.assertEqual([], load_project(path).load_warnings)

    def test_a_project_that_opened_without_warnings_leaves_no_pinned_copy(self):
        path = save_project(project_with_every_part(), self.tmp / "inteiro")
        project = load_project(path)
        self.assertEqual([], project.load_warnings)

        for _ in range(5):
            save_project(project, path)

        self.assertEqual([], self.pins())

    def test_saving_as_to_another_path_leaves_no_pinned_copy(self):
        """O original nao e sobrescrito, entao nao ha o que guardar -- nem na gravacao seguinte."""
        path, original = self.damaged_project()
        project = load_project(path)

        other = save_project(project, self.tmp / "copia")
        save_project(project, other)

        self.assertEqual([], self.pins())
        self.assertEqual(original, path.read_bytes(), "o arquivo de origem foi mexido")

    def test_a_save_that_cannot_pin_the_original_writes_nothing(self):
        """O arquivo pesa mais que a gravacao: o trabalho continua no editor, o original nao.

        A copia que parou no meio tambem nao fica, e nao chega a existir nem
        **durante** a copia: ela pareceria o original, e a gravacao seguinte a
        aceitaria como tal e sobrescreveria o arquivo bom.
        """
        path, original = self.damaged_project()
        project = load_project(path)
        project.raw_text = "texto novo"
        pin = project_service.pinned_original_path(path)
        seen_mid_copy = []

        def half_copy(source, target, *_args, **_kwargs):
            target.write(source.read(10))
            seen_mid_copy.append(pin.exists())
            raise OSError(28, "disco cheio")

        def half_copy_by_name(source, target, *_args, **_kwargs):
            """O jeito antigo de copiar, que escrevia direto no nome do original."""
            Path(target).write_bytes(Path(source).read_bytes()[:10])
            seen_mid_copy.append(pin.exists())
            raise OSError(28, "disco cheio")

        with (
            mock.patch("shutil.copyfileobj", side_effect=half_copy),
            mock.patch("shutil.copy2", side_effect=half_copy_by_name),
            self.assertRaises(OSError),
        ):
            save_project(project, path)

        self.assertEqual([False], seen_mid_copy, "a copia pela metade estava no nome do original")
        self.assertEqual(original, path.read_bytes())
        self.assertEqual([], self.pins())
        self.assertEqual([], list(self.tmp.glob("*.tmp")))

        save_project(project, path)

        self.assertEqual(original, pin.read_bytes())
        self.assertEqual("texto novo", load_project(path).raw_text)

    def test_a_pin_of_zero_bytes_refuses_the_save_instead_of_passing_for_the_original(self):
        """Zero byte nao e copia de nada, e o programa nao apaga o que nao foi ele que pos ali."""
        path, original = self.damaged_project()
        project = load_project(path)
        project.raw_text = "texto novo"
        pin = project_service.pinned_original_path(path)
        pin.write_bytes(b"")

        with self.assertRaises(DurableWriteError) as raised:
            save_project(project, path)

        self.assertIn(pin.name, str(raised.exception))
        self.assertEqual(original, path.read_bytes(), "o arquivo foi sobrescrito")
        self.assertEqual(b"", pin.read_bytes(), "o programa mexeu no que estava ali")
        self.assertEqual(path, project.partial_source, "o projeto esqueceu que ainda falta guardar o original")

    def test_a_folder_in_the_place_of_the_pin_refuses_the_save(self):
        path, original = self.damaged_project()
        project = load_project(path)
        pin = project_service.pinned_original_path(path)
        pin.mkdir()

        with self.assertRaises(DurableWriteError):
            save_project(project, path)

        self.assertEqual(original, path.read_bytes())
        self.assertTrue(pin.is_dir())

    def test_the_window_pins_the_original_and_says_where_it_is(self):
        """Abrir e salvar pela janela: o caminho que a sessao grava e o que foi lido."""
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from window_driver import open_project, trigger

        from pgn_live_editor.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        path, original = self.damaged_project()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            window = MainWindow()
        self.addCleanup(window.deleteLater)

        open_project(window, path)
        avisos = [box for box in window.findChildren(QMessageBox) if "ilegíveis" in box.text()]
        trigger(window, "Salvar projeto")

        pin = project_service.pinned_original_path(path)
        self.assertEqual(original, pin.read_bytes())
        self.assertIn(pin.name, avisos[0].text())
        self.assertIn(pin.name, window.statusBar().currentMessage())

    def test_only_the_save_that_pins_says_so_in_the_status_bar(self):
        """A barra cita o original na gravacao que o guardou; nas seguintes, nao."""
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from window_driver import open_project, trigger

        from pgn_live_editor.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        path, _original = self.damaged_project()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        pin_name = project_service.pinned_original_path(path).name

        open_project(window, path)
        trigger(window, "Salvar projeto")
        first = window.statusBar().currentMessage()
        trigger(window, "Salvar projeto")
        second = window.statusBar().currentMessage()

        self.assertIn(pin_name, first)
        self.assertIn("Projeto salvo em", second)
        self.assertNotIn(pin_name, second)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)

    def test_import_reads_utf8_and_legacy_encodings(self):
        utf8_path = self.tmp / "utf8.pgn"
        utf8_path.write_text("{ameaça} 1.e4", encoding="utf-8")

        cp1252_path = self.tmp / "cp1252.pgn"
        cp1252_path.write_bytes("{ameaça} 1.e4".encode("cp1252"))

        self.assertEqual("{ameaça} 1.e4", import_text_file(utf8_path))
        self.assertEqual("{ameaça} 1.e4", import_text_file(cp1252_path))


class RecentFilesTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._temp.name)
        self.addCleanup(self._temp.cleanup)

        patcher = mock.patch.object(project_service, "app_data_dir", return_value=self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_recent_files_are_ordered_by_last_use_and_deduplicated(self):
        first = save_project(Project(raw_text="a"), self.tmp / "a")
        second = save_project(Project(raw_text="b"), self.tmp / "b")

        remember_recent_file(first)
        remember_recent_file(second)
        remember_recent_file(first)

        self.assertEqual([first, second], load_recent_files())

    def test_a_missing_file_stays_in_the_recent_list(self):
        # R-108: sumir do disco costuma ser passageiro (pasta de rede, OneDrive
        # ainda sincronizando, pendrive fora). Tirar da lista sem avisar fazia o
        # usuario achar que tinha perdido o projeto.
        path = save_project(Project(raw_text="a"), self.tmp / "sumiu")
        other = save_project(Project(raw_text="b"), self.tmp / "outro")
        remember_recent_file(path)
        path.unlink()

        remember_recent_file(other)

        self.assertEqual([other, path], load_recent_files())

    def test_the_window_shows_a_missing_recent_file_greyed_out(self):
        from PyQt6.QtWidgets import QApplication, QMessageBox

        from pgn_live_editor.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        path = save_project(Project(raw_text="a"), self.tmp / "na_rede")
        remember_recent_file(path)
        path.unlink()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            window = MainWindow()
        self.addCleanup(window.deleteLater)

        (action,) = [a for a in window.recent_menu.actions() if str(path) in a.statusTip()]

        self.assertFalse(action.isEnabled())
        self.assertIn("não encontrado", action.text())


if __name__ == "__main__":
    unittest.main()
