"""Comparação segura entre duas versões de um projeto."""

from __future__ import annotations

from dataclasses import dataclass

from ..services.project_service import Project
from .recognition_record import RecognitionRecord, ReviewAction, align_records


@dataclass(frozen=True)
class ProjectDiff:
    text_changed: bool
    headers_changed: bool
    dictionary_changed: bool
    decisions_added: int
    decisions_removed: int
    old_characters: int
    new_characters: int

    @property
    def changed(self) -> bool:
        return any(
            (
                self.text_changed,
                self.headers_changed,
                self.dictionary_changed,
                self.decisions_added,
                self.decisions_removed,
            )
        )


def _verdict(record: RecognitionRecord) -> tuple[ReviewAction, str | None, str | None] | None:
    """O que um humano decidiu sobre o token; `None` se so o reconhecimento automatico passou por ele."""
    if not record.is_human_decision:
        return None
    return record.action, record.decision, record.comment_text


def _decision_changes(old: list[RecognitionRecord], new: list[RecognitionRecord]) -> tuple[int, int]:
    """Decisoes humanas novas ou alteradas, e decisoes humanas que sumiram.

    Os registros casam pelo alinhamento da reconciliacao (`align_records`), nao
    pelo `source_id`. Token novo sem decisao humana e edicao de texto, nao decisao.
    """
    old_verdicts = [_verdict(record) for record in old]
    new_verdicts = [_verdict(record) for record in new]
    pairs = align_records(old, new)
    before = {new_index: old_verdicts[old_index] for old_index, new_index in pairs}
    after = {old_index: new_verdicts[new_index] for old_index, new_index in pairs}
    added = sum(1 for index, verdict in enumerate(new_verdicts) if verdict is not None and verdict != before.get(index))
    removed = sum(1 for index, verdict in enumerate(old_verdicts) if verdict is not None and after.get(index) is None)
    return added, removed


def compare_projects(old: Project, new: Project) -> ProjectDiff:
    added, removed = _decision_changes(old.state.recognition_records, new.state.recognition_records)
    return ProjectDiff(
        text_changed=old.raw_text != new.raw_text,
        headers_changed=old.header_template != new.header_template,
        dictionary_changed=old.dictionary.as_config() != new.dictionary.as_config(),
        decisions_added=added,
        decisions_removed=removed,
        old_characters=len(old.raw_text),
        new_characters=len(new.raw_text),
    )


def format_project_diff(diff: ProjectDiff) -> str:
    lines = [
        "Comparação de projetos",
        "",
        f"Texto: {'alterado' if diff.text_changed else 'igual'} ({diff.old_characters} → {diff.new_characters} caracteres)",
        f"Headers: {'alterados' if diff.headers_changed else 'iguais'}",
        f"Dicionário: {'alterado' if diff.dictionary_changed else 'igual'}",
        f"Decisões novas/alteradas: {diff.decisions_added}",
        f"Decisões removidas: {diff.decisions_removed}",
    ]
    return "\n".join(lines)
