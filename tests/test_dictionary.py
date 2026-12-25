"""Fase 5: o dicionario de OCR com escopo e camadas (SPEC 5.2)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pgn_live_editor.core import substitutions  # noqa: E402
from pgn_live_editor.core.candidates import CandidateResolver  # noqa: E402
from pgn_live_editor.core.normalizer import LiveTextNormalizer  # noqa: E402
from pgn_live_editor.core.parser import TolerantParser  # noqa: E402
from pgn_live_editor.core.substitutions import (  # noqa: E402
    LAYER_GLOBAL,
    LAYER_PROJECT,
    SCOPE_FREE,
    SCOPE_PREFIX,
    SCOPE_TOKEN,
    Dictionary,
    Substitution,
    merge_layers,
)
from pgn_live_editor.core.tokenizer import PGNTokenizer  # noqa: E402
from pgn_live_editor.services.dictionary_service import (  # noqa: E402
    LEARN_AFTER_ACCEPTANCES,
    DictionaryService,
    notation_locales,
)
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline  # noqa: E402


def parse(text: str, dictionary: Dictionary | None = None, locale: str = "pt"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    tokens = PGNTokenizer().tokenize(normalized)
    return TolerantParser(locale=locale, dictionary=dictionary).parse(tokens)


class ScopeTests(unittest.TestCase):
    """O escopo diz **onde dentro do token** a regra pega."""

    def test_token_scope_matches_the_whole_token_only(self):
        entry = Substitution(pattern="Bh5", replacement="Bb5", scope=SCOPE_TOKEN)

        self.assertEqual("Bb5", entry.apply("Bh5"))
        self.assertIsNone(entry.apply("Bh5+"))
        self.assertIsNone(entry.apply("xBh5"))

    def test_prefix_scope_matches_the_start_and_keeps_the_rest(self):
        entry = Substitution(pattern="4J", replacement="N", scope=SCOPE_PREFIX)

        self.assertEqual("Nf3", entry.apply("4Jf3"))
        self.assertIsNone(entry.apply("x4Jf3"))
        # Prefixo sozinho nao vira lance: sobraria so a letra da peca.
        self.assertIsNone(entry.apply("4J"))

    def test_free_scope_matches_anywhere(self):
        entry = Substitution(pattern="1", replacement="l", scope=SCOPE_FREE)

        self.assertEqual("Bl5", entry.apply("B15"))
        self.assertIsNone(entry.apply("Bb5"))

    def test_free_scope_that_changes_nothing_does_not_match(self):
        entry = Substitution(pattern="1", replacement="1", scope=SCOPE_FREE)

        self.assertIsNone(entry.apply("B15"))

    def test_empty_pattern_or_unknown_scope_never_match(self):
        self.assertIsNone(Substitution(pattern="", replacement="N", scope=SCOPE_FREE).apply("Nf3"))
        self.assertIsNone(Substitution(pattern="N", replacement="B", scope="arquivo").apply("N"))


class LayerTests(unittest.TestCase):
    """Embutido -> meu -> deste projeto; a mais especifica vence."""

    def test_the_most_specific_layer_wins(self):
        base = Dictionary([Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX)])
        user = Dictionary([Substitution(pattern="tD", replacement="R", scope=SCOPE_PREFIX)])
        project = Dictionary([Substitution(pattern="tD", replacement="Q", scope=SCOPE_PREFIX)])

        merged = merge_layers(base, user, project)

        self.assertEqual(1, len(merged))
        self.assertEqual({"tD": "Q"}, merged.prefix_map("pt"))

    def test_the_same_pattern_in_two_scopes_are_two_rules(self):
        merged = merge_layers(
            Dictionary([Substitution(pattern="Cf3", replacement="Nf3", scope=SCOPE_TOKEN)]),
            Dictionary([Substitution(pattern="Cf3", replacement="Nf3!", scope=SCOPE_PREFIX)]),
        )

        self.assertEqual(2, len(merged))

    def test_the_same_pattern_in_two_locales_are_two_rules(self):
        king = Substitution(pattern="Rc7", replacement="Kc7", locale="pt")
        rook = Substitution(pattern="Rc7", replacement="Rc8", locale="en")

        dictionary = Dictionary([king]).with_entry(rook)

        self.assertEqual({"Rc7": "Kc7"}, dictionary.token_map("pt"))
        self.assertEqual({"Rc7": "Rc8"}, dictionary.token_map("en"))
        self.assertEqual({"Rc7": "Rc8"}, dictionary.without(king.key).token_map("en"))

    def test_a_rule_of_one_locale_beats_the_lower_layer_only_there(self):
        base = Dictionary([Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX)])
        project = Dictionary([Substitution(pattern="tD", replacement="Q", scope=SCOPE_PREFIX, locale="pt")])

        merged = merge_layers(base, project)

        self.assertEqual({"tD": "Q"}, merged.prefix_map("pt"))
        self.assertEqual({"tD": "N"}, merged.prefix_map("en"))

    def test_a_rule_of_another_locale_is_not_consulted(self):
        dictionary = Dictionary([Substitution(pattern="Sf3", replacement="Nf3", locale="de")])

        self.assertEqual({}, dictionary.token_map("pt"))
        self.assertEqual({"Sf3": "Nf3"}, dictionary.token_map("de"))

    def test_the_config_form_survives_a_round_trip(self):
        """E o que atravessa a fronteira de thread e entra na chave do cache."""
        dictionary = Dictionary(
            [
                Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX, locale="pt"),
                Substitution(pattern="Bh5", replacement="Bb5", scope=SCOPE_TOKEN, locale="pt"),
            ]
        )

        restored = Dictionary.from_config(dictionary.as_config())

        self.assertEqual(dictionary.prefix_map("pt"), restored.prefix_map("pt"))
        self.assertEqual(dictionary.token_map("pt"), restored.token_map("pt"))


class ResolverIntegrationTests(unittest.TestCase):
    def test_a_learned_token_is_applied_without_asking_again(self):
        dictionary = Dictionary([Substitution(pattern="Bh5", replacement="Bb5", locale="pt")])

        ast = parse("1.e4 e5 2.Nf3 Nc6 3.Bh5", dictionary)

        self.assertEqual("Bb5", ast.moves[-1].display_san)
        self.assertFalse(ast.moves[-1].needs_review)

    def test_a_free_substitution_is_tried_but_still_needs_a_legal_move(self):
        dictionary = Dictionary([Substitution(pattern="1", replacement="b", scope=SCOPE_FREE, locale="pt")])

        ast = parse("1.e4 e5 2.Nf3 Nc6 3.B15", dictionary)

        self.assertEqual("Bb5", ast.moves[-1].display_san)

    def test_a_substitution_that_gives_an_illegal_move_is_refused(self):
        dictionary = Dictionary([Substitution(pattern="Bh5", replacement="Qa8", locale="pt")])

        ast = parse("1.e4 e5 2.Nf3 Nc6 3.Bh5", dictionary)

        self.assertNotEqual("Qa8", ast.moves[-1].display_san)

    def test_learning_writes_the_narrowest_scope(self):
        resolver = CandidateResolver(locale="pt")
        resolver.learn("4)f3", "Nf3")

        entry = list(resolver.dictionary)[0]
        self.assertEqual(SCOPE_TOKEN, entry.scope)
        self.assertEqual("pt", entry.locale)
        self.assertEqual("Nf3", resolver.dictionary.token_map("pt")["4)f3"])

    def test_prose_still_survives_a_dictionary_full_of_rules(self):
        dictionary = Dictionary(
            [
                Substitution(pattern="C", replacement="N", scope=SCOPE_FREE, locale="pt"),
                Substitution(pattern="ch", replacement="+", scope=SCOPE_FREE, locale="pt"),
            ]
        )

        ast = parse("1.e4 e5 Cada lance conta e as chances crescem 2.Nf3", dictionary)

        self.assertEqual(["e4", "e5", "Nf3"], [move.display_san for move in ast.moves])
        self.assertIn("Cada lance conta e as chances crescem", " ".join(ast.moves[1].comments_after))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = mock.patch(
            "pgn_live_editor.services.dictionary_service.app_data_dir",
            return_value=Path(self._temp.name),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service = DictionaryService()

    def test_the_embedded_layer_is_there_from_the_start(self):
        self.assertIn("4J", self.service.base.prefix_map("pt"))
        self.assertEqual(0, len(self.service.project))

    def test_a_global_rule_survives_a_new_service(self):
        self.service.learn("4)", "Q", SCOPE_PREFIX, LAYER_GLOBAL, locales=("pt",))

        self.assertEqual("Q", DictionaryService().user.prefix_map("pt")["4)"])

    def test_a_project_rule_does_not_leak_into_the_global_layer(self):
        self.service.learn("Bh5", "Bb5", SCOPE_TOKEN, LAYER_PROJECT, locales=("pt",))

        self.assertEqual({}, DictionaryService().user.token_map("pt"))
        self.assertEqual({"Bh5": "Bb5"}, self.service.merged().token_map("pt"))

    def test_a_rule_is_written_once_per_language_asked_for(self):
        """Fase 95: o idioma vem de quem aprende -- a linha do alerta --, nao do servico."""
        entries = self.service.learn("Bz5", "Bb5", locales=("en", "", "en"))

        self.assertEqual(["en"], [entry.locale for entry in entries])
        self.assertEqual({"Bz5": "Bb5"}, self.service.project.token_map("en"))
        self.assertEqual({}, self.service.project.token_map("pt"))

    def test_promoting_a_rule_moves_it_between_layers(self):
        [entry] = self.service.learn("Bh5", "Bb5", SCOPE_TOKEN, LAYER_PROJECT, locales=("pt",))

        self.service.move_to_global(entry.key)

        self.assertEqual({}, self.service.project.token_map("pt"))
        self.assertEqual({"Bh5": "Bb5"}, self.service.user.token_map("pt"))
        self.assertEqual({"Bh5": "Bb5"}, DictionaryService().user.token_map("pt"))

    def test_the_project_languages_are_the_text_and_the_main_line_once_each(self):
        self.assertEqual(("pt", "en"), notation_locales("pt", "en"))
        self.assertEqual(("en",), notation_locales("en", "en"))
        self.assertEqual(("en",), notation_locales("en"))

    def test_a_rule_without_a_language_is_refused(self):
        with self.assertRaises(ValueError):
            self.service.learn("Bz5", "Bb5", locales=("",))

        self.assertEqual(0, len(self.service.project))

    def test_the_preview_counts_the_rules_of_every_project_language(self):
        self.service.learn("Bz5", "Bb5", locales=("en",))
        self.service.learn("Cz6", "Nf6", locales=("pt",))
        self.service.learn("Sz3", "Nf3", locales=("de",))

        uses = self.service.preview("1.e4 e5 2.Nf3 Nc6 3.Bz5 Cz6", ("pt", "en"))

        counted = {key[1]: use.count for key, use in uses.items() if key[0] == SCOPE_TOKEN}
        self.assertEqual({"Bz5": 1, "Cz6": 1}, counted)

    def test_promoting_a_rule_keeps_its_language(self):
        """Fase 95: antes a regra promovida ganhava o idioma do servico e parava de valer."""
        [entry] = self.service.learn("Bz5", "Bb5", locales=("en",))

        promoted = self.service.move_to_global(entry.key)

        self.assertEqual("en", promoted.locale if promoted else None)
        self.assertEqual({"Bz5": "Bb5"}, self.service.user.token_map("en"))
        self.assertEqual({}, self.service.user.token_map("pt"))

    def test_forgetting_a_project_rule_uncovers_the_embedded_one(self):
        [entry] = self.service.learn("4J", "Q", SCOPE_PREFIX, LAYER_PROJECT, locales=("pt",))
        self.assertEqual("Q", self.service.merged().prefix_map("pt")["4J"])

        self.service.forget(entry.key, LAYER_PROJECT)

        self.assertEqual("N", self.service.merged().prefix_map("pt")["4J"])

    def test_the_third_acceptance_is_the_one_that_offers_to_learn(self):
        counters: dict[str, int] = {}
        offers = []
        for _ in range(4):
            times = DictionaryService.register_acceptance(counters, "Bh5", "Bb5")
            offers.append(DictionaryService.should_offer_to_learn(times))

        self.assertEqual([False, False, True, False], offers)
        self.assertEqual(LEARN_AFTER_ACCEPTANCES, 3)

    def test_different_corrections_are_counted_apart(self):
        counters: dict[str, int] = {}
        DictionaryService.register_acceptance(counters, "Bh5", "Bb5")
        DictionaryService.register_acceptance(counters, "Bh5", "Bc4")

        self.assertEqual(2, len(counters))

    def test_the_live_preview_says_where_each_rule_touches_the_text(self):
        self.service.learn("Bh5", "Bb5", SCOPE_TOKEN, LAYER_PROJECT, locales=("pt",))
        self.service.learn("5", "4", SCOPE_FREE, LAYER_PROJECT, locales=("pt",))

        uses = self.service.preview("1.e4 e5 2.Nf3 Nc6 3.Bh5 Bh5 B15", ("pt",))

        self.assertEqual(2, uses[(SCOPE_TOKEN, "Bh5", "pt")].count)
        # A razao de existir a coluna "Alcance": a regra estreita pega dois
        # tokens, a livre pega o dobro -- e e isso que o dialogo mostra antes
        # de o usuario gravar.
        self.assertEqual(["e5", "Bh5", "Bh5", "B15"], uses[(SCOPE_FREE, "5", "pt")].tokens)

    def test_the_preview_never_counts_a_move_number(self):
        """`1.` e numero de lance, nao lance: dicionario nenhum chega ali."""
        self.service.learn("1", "l", SCOPE_FREE, LAYER_PROJECT, locales=("pt",))

        uses = self.service.preview("1.e4 e5 2.Nf3 B15", ("pt",))

        self.assertEqual(["B15"], uses[(SCOPE_FREE, "1", "pt")].tokens)

    def test_the_preview_of_an_empty_document_is_empty(self):
        self.service.learn("Bh5", "Bb5", SCOPE_TOKEN, LAYER_PROJECT, locales=("pt",))

        uses = self.service.preview("   ", ("pt",))

        self.assertEqual(0, uses[(SCOPE_TOKEN, "Bh5", "pt")].count)


MIXED = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bz5 {As brancas cravam.} (3. Bc4 Bc5 4. c3 Cz6) a6 *\n'


class LineLocaleTests(unittest.TestCase):
    """Fase 95: texto em portugues, linha principal em ingles (o fluxo das partidas Smyslov)."""

    @staticmethod
    def issues(dictionary: Dictionary | None = None) -> dict[str, tuple[str, str]]:
        config = ParseConfig.build(locale="pt", main_line_locale="en", dictionary=dictionary or Dictionary())
        [game] = ParsePipeline(config).analyze_all(MIXED)
        return {issue.raw_text: (issue.code, issue.locale) for issue in game.ast.issues}

    def test_each_alert_says_the_language_its_line_was_read_in(self):
        found = self.issues()

        self.assertEqual(("UNRECOGNIZED_MOVE", "en"), found["Bz5"])
        self.assertEqual(("UNRECOGNIZED_MOVE", "pt"), found["Cz6"])

    def test_a_rule_in_the_line_language_corrects_the_move(self):
        rules = Dictionary(
            [Substitution(pattern="Bz5", replacement="Bb5", locale="en"), Substitution("Cz6", "Nf6", locale="pt")]
        )

        found = self.issues(rules)

        self.assertEqual(("AUTO_CORRECTED", "en"), found["Bz5"])
        self.assertEqual(("AUTO_CORRECTED", "pt"), found["Cz6"])


class EmbeddedLayerLoadTests(unittest.TestCase):
    """`data/substitutions.json` quebrado nao pode sumir calado (R-906).

    O arquivo e parte do programa, nao configuracao do usuario: ausente ou
    truncado, a camada embutida cai para os prefixos codificados e o OCR passa
    a corrigir menos, sem nada que explique por que. O aviso sai de `core` como
    dado -- quem fala com a interface e o servico e o dialogo.
    """

    def _base_from(self, directory: Path):
        with mock.patch.object(substitutions, "DATA_DIR", directory):
            return substitutions.load_base_dictionary()

    def test_a_readable_file_adds_its_prefixes_and_warns_about_nothing(self):
        folder = Path(tempfile.mkdtemp(prefix="subs-ok-"))
        (folder / "substitutions.json").write_text(json.dumps({"4)": "Q"}), encoding="utf-8")

        base, warnings = self._base_from(folder)

        self.assertEqual("Q", base.prefix_map("pt")["4)"])
        self.assertEqual("N", base.prefix_map("pt")["4J"])
        self.assertEqual([], warnings)

    def test_a_truncated_file_keeps_the_built_in_prefixes_and_says_what_was_lost(self):
        folder = Path(tempfile.mkdtemp(prefix="subs-truncado-"))
        (folder / "substitutions.json").write_text('{"4)": "Q"', encoding="utf-8")

        base, warnings = self._base_from(folder)

        self.assertNotIn("4)", base.prefix_map("pt"))
        self.assertEqual("N", base.prefix_map("pt")["4J"])
        self.assertEqual(1, len(warnings))
        self.assertIn("substitutions.json", warnings[0])
        self.assertIn(str(len(substitutions.DEFAULT_OCR_PREFIXES)), warnings[0])

    def test_a_missing_file_is_also_a_loss_worth_saying(self):
        base, warnings = self._base_from(Path(tempfile.mkdtemp(prefix="subs-vazio-")))

        self.assertEqual(len(substitutions.DEFAULT_OCR_PREFIXES), len(base))
        self.assertEqual(1, len(warnings))
        self.assertIn("substitutions.json", warnings[0])

    def test_a_file_whose_root_is_not_an_object_is_reported_too(self):
        folder = Path(tempfile.mkdtemp(prefix="subs-lista-"))
        (folder / "substitutions.json").write_text("[1, 2]", encoding="utf-8")

        base, warnings = self._base_from(folder)

        self.assertEqual(len(substitutions.DEFAULT_OCR_PREFIXES), len(base))
        self.assertEqual(1, len(warnings))

    def test_the_service_logs_the_broken_embedded_layer_and_keeps_it_in_reach(self):
        folder = Path(tempfile.mkdtemp(prefix="subs-servico-"))
        (folder / "substitutions.json").write_text("nao e json", encoding="utf-8")

        with (
            mock.patch.object(substitutions, "DATA_DIR", folder),
            mock.patch(
                "pgn_live_editor.services.dictionary_service.app_data_dir",
                return_value=Path(tempfile.mkdtemp(prefix="dados-")),
            ),
            self.assertLogs("pgn_live_editor.services.dictionary_service", level="WARNING") as logs,
        ):
            service = DictionaryService()

        self.assertEqual(1, len(service.base_warnings))
        self.assertIn("substitutions.json", logs.output[0])

    def test_a_whole_embedded_layer_leaves_the_service_quiet(self):
        with (
            mock.patch(
                "pgn_live_editor.services.dictionary_service.app_data_dir",
                return_value=Path(tempfile.mkdtemp(prefix="dados-")),
            ),
            self.assertNoLogs("pgn_live_editor.services.dictionary_service", level="WARNING"),
        ):
            service = DictionaryService()

        self.assertEqual([], service.base_warnings)


class ChessSanityTests(unittest.TestCase):
    """Um lance so entra se for legal, venha de onde vier."""

    def test_the_dictionary_never_overrides_legality(self):
        board = chess.Board()
        resolver = CandidateResolver(
            locale="pt",
            dictionary=Dictionary([Substitution(pattern="xx", replacement="Qh8", locale="pt")]),
        )

        self.assertEqual([], resolver.resolve("xx", board))


if __name__ == "__main__":
    unittest.main()
