"""O portao "achado CONF -> teste que o prova" (definicao de pronto v3): o veredito.

`tools/quality/conf_tests.py` roda no fim do job `test` e barra achado CONF da
auditoria sem teste nenhum, e tambem excecao velha. Um erro de leitura da lista de
excecoes ou de comparacao ali nao derruba teste nenhum -- so deixa de barrar achado
descoberto, calado. Entao o veredito e testado aqui: codigo de saida e saida.

Os ids das arvores de mentira ficam na faixa 90, que a auditoria de verdade nao
alcanca. O portao ainda assim ignora este arquivo por inteiro (`FILE_THAT_TESTS_THE_GATE`),
e um teste abaixo prova por que: um id citado aqui nao prova achado nenhum.
"""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
QUALITY = REPO_ROOT / "tools" / "quality"
# Como quando o CI roda `python tools/quality/conf_tests.py`: a pasta do script entra no
# caminho, e com ela o `allowlists.py` que os tres portoes importam.
if str(QUALITY) not in sys.path:
    sys.path.insert(0, str(QUALITY))
_SPEC = importlib.util.spec_from_file_location("conf_tests", QUALITY / "conf_tests.py")
assert _SPEC is not None and _SPEC.loader is not None
conf_tests = importlib.util.module_from_spec(_SPEC)
# No `sys.modules` antes de executar: o `@dataclass` resolve as anotacoes pelo modulo
# em que a classe diz morar, e um modulo carregado fora do `import` ainda nao esta la.
sys.modules["conf_tests"] = conf_tests
_SPEC.loader.exec_module(conf_tests)

REPO_ALLOWLIST = QUALITY / "conf_allowlist.txt"

#: Auditoria de mentira: um achado CONF que um teste cita, um que nenhum cita e uma
#: linha que nao e CONF, para o portao nao a contar.
AUDIT_TABLE = """\
| ID | Sev. | Ev. | Local | Defeito -> efeito |
|---|---|---|---|---|
| N-91 | critico | CONF | modulo.py:1 | o achado que um teste cita pelo id |
| N-92 | medio | CONF | modulo.py:2 | o achado que nenhum teste cita |
| N-93 | baixo | PROV | modulo.py:3 | nao e CONF: fica fora da conta |
"""

#: A mesma auditoria com um achado da serie `S`, que tem dois donos.
AUDIT_WITH_S = """\
| ID | Sev. | Ev. | Local | Defeito -> efeito |
|---|---|---|---|---|
| S-91 | medio | CONF | modulo.py:1 | o achado de services/ que o OCR nao prova |
"""

#: Cita `N-91` no corpo da funcao: nivel 1.
PROVEN = '''\
def test_the_quadratic_scan_is_gone():
    """N-91: o custo era quadratico no texto anterior."""
    assert True
'''

#: Nao cita id nenhum. O achado que ele prova so entra pela lista de excecoes.
UNLINKED = """\
def test_a_behaviour_that_names_no_finding():
    assert True
"""

#: Cita `S-91`, a numeracao do ChessVisionOFF, nao o achado da auditoria.
OCR_CITING_S = """\
def test_the_decoder_reads_the_board():
    # S-91 do ChessVisionOFF, outra serie de mesma sigla.
    assert True
"""


class AllowlistTests(unittest.TestCase):
    """A leitura da lista de excecoes, antes de qualquer medicao."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="conf-allowlist-"))

    def _write(self, text: str) -> Path:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_an_entry_that_names_the_test_that_proves_the_finding_is_read(self):
        path = self._write("N-91 -> test_modulo.py::test_nome  # prova sem citar o id\n")

        self.assertEqual(
            {"N-91": conf_tests.Excuse("test_modulo.py::test_nome", "prova sem citar o id", 1)},
            conf_tests.read_allowlist(path),
        )

    def test_an_entry_with_no_test_by_decision_is_read(self):
        path = self._write("N-92 -> nenhum  # estado de uma vez, nao um invariante\n")

        self.assertEqual(
            {"N-92": conf_tests.Excuse(None, "estado de uma vez, nao um invariante", 1)},
            conf_tests.read_allowlist(path),
        )

    def test_an_entry_without_a_justification_is_an_error(self):
        path = self._write("N-91 -> test_modulo.py::test_nome\n")

        with self.assertRaises(conf_tests.AllowlistError) as caught:
            conf_tests.read_allowlist(path)

        self.assertIn("justificativa", str(caught.exception))
        self.assertIn(":1:", str(caught.exception), "o erro aponta a linha")

    def test_an_empty_justification_after_the_hash_is_an_error(self):
        # `teste  #` passaria por "tem justificativa" numa leitura por presenca do
        # `#`; o que importa e haver texto depois dele.
        path = self._write("N-91 -> test_modulo.py::test_nome  #   \n")

        with self.assertRaises(conf_tests.AllowlistError):
            conf_tests.read_allowlist(path)

    def test_the_header_comment_and_blank_lines_are_ignored(self):
        path = self._write("# cabecalho que explica o formato\n\n   \n#\n")

        self.assertEqual({}, conf_tests.read_allowlist(path))

    def test_an_entry_without_the_arrow_is_an_error(self):
        path = self._write("N-91 test_modulo.py::test_nome  # falta a seta\n")

        with self.assertRaises(conf_tests.AllowlistError) as caught:
            conf_tests.read_allowlist(path)

        self.assertIn("->", str(caught.exception))

    def test_a_proof_that_is_not_a_test_reference_is_an_error(self):
        # So o arquivo nao diz qual teste cai: o portao nao tem o que conferir.
        path = self._write("N-91 -> test_modulo.py  # falta o nome do teste\n")

        with self.assertRaises(conf_tests.AllowlistError) as caught:
            conf_tests.read_allowlist(path)

        self.assertIn("arquivo.py::teste", str(caught.exception))

    def test_an_id_outside_the_audit_series_is_an_error(self):
        # `R-908` e requisito do roadmap, nao achado da auditoria.
        path = self._write("R-908 -> nenhum  # id de outra numeracao\n")

        with self.assertRaises(conf_tests.AllowlistError) as caught:
            conf_tests.read_allowlist(path)

        self.assertIn("R-908", str(caught.exception))

    # A linha repetida: duas entradas para o mesmo achado. Pior que contar uma vez, a
    # leitura por `dict` deixava a segunda apagar a primeira -- duas justificativas
    # diferentes no arquivo e so uma valendo, sem nada que apontasse a outra.

    def test_a_repeated_entry_is_an_error(self):
        path = self._write(
            "N-92 -> nenhum  # estado de uma vez, nao um invariante\n"
            "N-92 -> test_modulo.py::test_nome  # e tambem este teste prova\n"
        )

        with self.assertRaises(conf_tests.AllowlistError) as caught:
            conf_tests.read_allowlist(path)

        self.assertIn("repetida", str(caught.exception))
        self.assertIn(":2:", str(caught.exception), "o erro aponta a segunda ocorrencia")
        self.assertIn("linha 1", str(caught.exception), "e diz onde esta a primeira")

    def test_two_entries_for_different_findings_are_not_repeated(self):
        path = self._write("N-91 -> nenhum  # motivo\nN-92 -> nenhum  # outro motivo\n")

        self.assertEqual(["N-91", "N-92"], sorted(conf_tests.read_allowlist(path)))

    def test_the_repository_allowlist_is_readable_and_every_test_it_names_exists(self):
        # O arquivo de verdade: uma linha torta nele quebraria o CI, nao a suite.
        self.assertTrue(REPO_ALLOWLIST.is_file(), "o portao do CI aponta para este arquivo")

        excuses = conf_tests.read_allowlist(REPO_ALLOWLIST)

        self.assertTrue(excuses, "a lista nao esta vazia: ha achado sem teste por decisao")
        for ident, excuse in excuses.items():
            if excuse.test is None:
                continue
            with self.subTest(entry=ident):
                filename, _, qualified = excuse.test.partition("::")
                source = REPO_ROOT / "tests" / filename
                self.assertTrue(source.is_file(), "entrada que aponta arquivo que nao existe")
                name = qualified.rpartition(".")[2]
                self.assertIn(f"def {name}(", source.read_text(encoding="utf-8"))


class GateCase(unittest.TestCase):
    """Uma arvore de mentira com `docs/AUDITORIA_2026-11.md` e `tests/`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="conf-gate-"))
        (self.root / conf_tests.AUDIT).parent.mkdir(parents=True)
        (self.root / "tests").mkdir()
        self._write_audit(AUDIT_TABLE)
        self._write_test("test_proven.py", PROVEN)
        self._write_test("test_unlinked.py", UNLINKED)

    def _write_audit(self, table: str) -> None:
        (self.root / conf_tests.AUDIT).write_text(table, encoding="utf-8")

    def _write_test(self, name: str, source: str) -> None:
        (self.root / "tests" / name).write_text(source, encoding="utf-8")

    def _allowlist(self, text: str) -> str:
        path = self.root / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def _run(self, *extra: str) -> tuple[int, str, str]:
        argv = ["conf_tests.py", str(self.root), *extra]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = conf_tests.main()
        return code, out.getvalue(), err.getvalue()


class GateTests(GateCase):
    def test_a_finding_no_test_cites_fails_the_gate(self):
        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("1 sem teste fora da lista", out)
        self.assertIn("N-92", out)

    def test_without_fail_the_same_finding_only_reports(self):
        code, out, _ = self._run()

        self.assertEqual(0, code, "sem --fail o conf_tests e relatorio, nao portao")
        self.assertIn("1 sem teste fora da lista", out)

    def test_a_finding_a_test_cites_by_id_is_proven(self):
        _, out, _ = self._run()

        self.assertIn("test_proven.py::test_the_quadratic_scan_is_gone", out)
        self.assertIn("com um teste que os prova: 1 de 2", out, "o N-93 nao e CONF e nao entra na conta")

    def test_an_excused_finding_with_no_test_passes_the_gate(self):
        entry = "N-92 -> nenhum  # acao do dono do repositorio, nao um invariante"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(0, code)
        self.assertIn("0 sem teste fora da lista", out)
        self.assertIn("(lista de excecoes)", out, "o achado desculpado continua no relatorio")
        self.assertIn("com um teste que os prova: 1 de 2", out, "desculpado nao e provado")

    def test_an_excused_finding_whose_named_test_exists_passes_the_gate(self):
        entry = "N-92 -> test_unlinked.py::test_a_behaviour_that_names_no_finding  # prova sem citar o id"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(0, code)
        self.assertIn("0 velhas na lista", out)
        self.assertIn("com um teste que os prova: 2 de 2", out)
        self.assertIn("(nao cita o id)", out)

    # O caso que o dono pediu: um teste apagado tem de reprovar. Sem isto a excecao
    # continua desculpando o achado depois de o teste que a justificava sair da suite.

    def test_an_excused_finding_whose_named_test_is_gone_fails_the_gate(self):
        entry = "N-92 -> test_unlinked.py::test_a_behaviour_that_names_no_finding  # prova sem citar o id"
        allowlist = self._allowlist(entry + "\n")
        self.assertEqual(0, self._run("--fail", "--allowlist", allowlist)[0])

        self._write_test("test_unlinked.py", "def test_renamed_and_now_proving_nothing():\n    assert True\n")
        code, out, _ = self._run("--fail", "--allowlist", allowlist)

        self.assertEqual(1, code)
        self.assertIn("1 velhas na lista", out)
        self.assertIn("allowlist.txt:1:", out, "o portao diz qual linha tirar")
        self.assertIn("nao existe mais", out)
        self.assertIn("1 sem teste fora da lista", out, "o achado volta a ficar descoberto")

    def test_an_entry_for_a_finding_that_already_has_a_test_by_id_is_stale(self):
        entry = "N-91 -> test_unlinked.py::test_a_behaviour_that_names_no_finding  # motivo que ja nao vale"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(1, code)
        self.assertIn("1 velhas na lista", out)
        self.assertIn("ja tem teste que cita o id", out)
        self.assertIn("allowlist.txt:1:", out)

    def test_an_entry_for_an_id_the_audit_does_not_list_is_stale(self):
        entry = "U-95 -> nenhum  # achado que nunca existiu"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(1, code)
        self.assertIn("nao esta nas tabelas CONF", out)

    def test_an_entry_for_a_row_that_is_not_conf_is_stale(self):
        """O sutil: a linha existe na auditoria, mas a evidencia nao e CONF."""
        entry = "N-93 -> nenhum  # a linha existe, a evidencia nao e CONF"
        proven = "N-91 -> nenhum  # motivo"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(f"{entry}\n{proven}\n"))

        self.assertEqual(1, code)
        self.assertIn("allowlist.txt:1:", out, "o numero e a linha de verdade, nao uma constante")
        self.assertIn("nao esta nas tabelas CONF", out)

    def test_without_fail_a_stale_entry_only_reports(self):
        entry = "U-95 -> nenhum  # achado que nunca existiu"

        code, out, _ = self._run("--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(0, code, "sem --fail o conf_tests e relatorio, nao portao")
        self.assertIn("entrada velha", out)

    def test_the_gate_passes_again_once_the_stale_line_goes(self):
        velha = "U-95 -> nenhum  # achado que nunca existiu"
        boa = "N-92 -> nenhum  # acao do dono do repositorio, nao um invariante"
        self.assertEqual(1, self._run("--fail", "--allowlist", self._allowlist(f"{velha}\n{boa}\n"))[0])

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(boa + "\n"))

        self.assertEqual(0, code)
        self.assertIn("0 velhas na lista", out)

    def test_an_unreadable_allowlist_stops_the_gate(self):
        entry = "N-92 -> nenhum"

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(2, code, "lista ilegivel nao e portao verde")
        self.assertIn("justificativa", err)

    def test_a_repeated_allowlist_entry_stops_the_gate(self):
        entry = "N-92 -> nenhum  # acao do dono do repositorio, nao um invariante"

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(f"{entry}\n{entry}\n"))

        self.assertEqual(2, code, "lista que diz a mesma coisa duas vezes nao e portao verde")
        self.assertIn("repetida", err)
        self.assertIn("allowlist.txt:2:", err, "o portao diz qual linha sobrou")
        self.assertIn("linha 1", err)

    def test_an_audit_with_no_conf_row_stops_the_gate(self):
        """Senao a tabela que deixa de casar faz o portao passar sem medir nada."""
        self._write_audit("# auditoria reescrita, sem tabela nenhuma\n")

        code, _, err = self._run("--fail")

        self.assertEqual(2, code)
        self.assertIn("nao mediu nada", err)


class SeriesSTests(GateCase):
    """A serie `S` tem dois donos: a auditoria e a numeracao do ChessVisionOFF."""

    def setUp(self):
        super().setUp()
        self._write_audit(AUDIT_WITH_S)

    def test_the_diagram_ocr_numbering_does_not_credit_the_audit_finding(self):
        self._write_test("test_chess_diagram_ocr_decode.py", OCR_CITING_S)

        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("1 sem teste fora da lista", out)
        self.assertIn("S-91", out)

    def test_the_same_citation_in_any_other_file_does_credit_it(self):
        self._write_test("test_services_worker.py", OCR_CITING_S)

        code, out, _ = self._run("--fail")

        self.assertEqual(0, code, "fora de `chess_diagram_ocr` a serie S e a da auditoria")
        self.assertIn("test_services_worker.py::test_the_decoder_reads_the_board", out)


class RepositoryTests(unittest.TestCase):
    """O portao sobre o repositorio, com o comando exato do CI."""

    def _run(self, *extra: str) -> tuple[int, str, str]:
        argv = ["conf_tests.py", str(REPO_ROOT), "--allowlist", str(REPO_ALLOWLIST), *extra]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = conf_tests.main()
        return code, out.getvalue(), err.getvalue()

    def test_every_conf_finding_of_the_audit_has_a_test_or_a_justified_exception(self):
        """A medicao da definicao de pronto v3. Quem a mover atualiza a tabela do
        `docs/ROADMAP_V3.md` na mesma mao: os dois numeros sao o mesmo criterio."""
        code, out, err = self._run("--fail")

        self.assertEqual(0, code, err or out[-2000:])
        self.assertIn("79 achados CONF", out)
        self.assertIn("com um teste que os prova: 78 de 79", out)
        self.assertIn("0 velhas na lista", out)

    def test_an_id_cited_in_this_very_file_does_not_count_as_proof(self):
        """Este arquivo monta auditorias de mentira e cita ids de verdade (o L-06 desta
        linha). Se contassem, a excecao do L-06 viraria velha e o portao reprovaria
        por causa do proprio teste que o confere."""
        code, out, _ = self._run("--fail")

        self.assertEqual(0, code)
        linha = next(line for line in out.splitlines() if line.startswith("L-06 "))
        self.assertIn("excecao", linha)
        self.assertNotIn("test_conf_tests.py", out)


if __name__ == "__main__":
    unittest.main()
