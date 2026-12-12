import _isolation  # noqa: F401

from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.project_diff import compare_projects, format_project_diff
from pgn_live_editor.core.quality_report import format_quality_report, validate_book, validate_game
from pgn_live_editor.core.recognition_record import (
    RecognitionRecord,
    RecordSource,
    ReviewAction,
    build_recognition_records,
    reconcile_with_orphans,
)
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.project_service import Project, ProjectState


def _parse(text: str):
    return TolerantParser().parse(PGNTokenizer().tokenize(text))


def _summary(report: str) -> str:
    # Terceira linha: depois do titulo e da linha em branco.
    return report.splitlines()[2]


def _project(text: str, records: list[RecognitionRecord]) -> Project:
    return Project(raw_text=text, state=ProjectState(recognition_records=records))


def _edited(old: Project, text: str) -> Project:
    """O que a janela guarda depois de uma edicao: registros novos, reconciliados com os antigos."""
    records, _orphans = reconcile_with_orphans(build_recognition_records(text), old.state.recognition_records)
    return _project(text, records)


def _record(raw: str, source_id: str = "", **decision) -> RecognitionRecord:
    record = RecognitionRecord(source_id, raw, raw, "MOVE_CANDIDATE", "low", RecordSource(0, len(raw)))
    return record.decide(**decision) if decision else record


# ----------------------------------------------------------------------
# Relatorio de qualidade (L-12)
# ----------------------------------------------------------------------


def test_quality_report_detects_pending_or_invalid_moves():
    ast = _parse("1.e4 Xf6")
    findings = validate_game(ast, 2)
    assert findings
    assert all(item.game == 2 for item in findings)


def test_one_bad_move_and_two_ambiguous_are_one_error_and_two_warnings():
    # Os dois `N-B3` servem a dois cavalos; Kd5 nao tem leitura; o Nf6 depois dele e cascata.
    text = "1.e4 e5 2.N-B3 N-B3 3.Kd5 Nf6"

    findings = validate_book([(0, _parse(text))])

    assert _summary(format_quality_report(findings)) == "1 erro, 2 avisos"
    assert [text[item.start : item.end] for item in findings] == ["N-B3", "N-B3", "Kd5"]


def test_info_findings_are_counted_in_the_summary():
    ast = _parse("1.e4 e5 2.4Jf3 Cc6")

    report = format_quality_report(validate_book([(0, ast)]))

    assert _summary(report) == "2 informações"


# ----------------------------------------------------------------------
# Comparacao de projetos (L-11)
# ----------------------------------------------------------------------


def test_project_diff_reports_text_and_decision_changes():
    pending = RecognitionRecord("a", "e4", "e4", "SAN_MOVE", "high", RecordSource(0, 2))
    old = Project(raw_text="1.e4", state=ProjectState(recognition_records=[pending]))
    new = Project(
        raw_text="1.e4 e5",
        state=ProjectState(recognition_records=[pending.decide(ReviewAction.ACCEPTED, at=1.0)]),
    )
    diff = compare_projects(old, new)
    assert diff.changed
    assert diff.text_changed
    assert diff.decisions_added == 1


def test_editing_text_without_human_decision_adds_no_decision():
    old_text = "1.e4 e5 2.Nf3"
    old = _project(old_text, build_recognition_records(old_text))
    new = _edited(old, "1.e4 c5 2.Nf3 Nc6 3.d4")

    diff = compare_projects(old, new)

    assert diff.text_changed
    assert (diff.decisions_added, diff.decisions_removed) == (0, 0)
    assert "Decisões novas/alteradas: 0" in format_project_diff(diff)


def test_decision_follows_its_token_when_an_equal_token_is_inserted_before_it():
    # O `source_id` conta ocorrencias: inserir outro Cf3 antes muda o id dos
    # seguintes. A chave do diff e a da reconciliacao, nao o id.
    old_text = "1.e4 Cf3 2.d4 Cf3"
    records = build_recognition_records(old_text)
    records[-1] = records[-1].decide(ReviewAction.REJECTED, at=1.0)
    old = _project(old_text, records)
    new = _edited(old, "1.Cf3 e4 Cf3 2.d4 Cf3")

    diff = compare_projects(old, new)

    assert (diff.decisions_added, diff.decisions_removed) == (0, 0)


def test_new_decision_text_with_the_same_action_is_a_change():
    old = _project("Cf3", [_record("Cf3", "a", action=ReviewAction.ACCEPTED, decision="Nf3", at=1.0)])
    new = _project("Cf3", [_record("Cf3", "a", action=ReviewAction.ACCEPTED, decision="Nf6", at=2.0)])

    diff = compare_projects(old, new)

    assert diff.changed
    assert diff.decisions_added == 1


def test_records_without_id_are_counted_one_by_one():
    old = _project("Cf3 Bxe9", [_record("Cf3"), _record("Bxe9")])
    new = _project(
        "Cf3 Bxe9",
        [_record("Cf3", action=ReviewAction.REJECTED, at=1.0), _record("Bxe9", action=ReviewAction.REJECTED, at=1.0)],
    )

    assert compare_projects(old, new).decisions_added == 2
    assert compare_projects(new, old).decisions_removed == 2
