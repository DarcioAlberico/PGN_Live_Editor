"""O portao de duplicacao do CI (R-909): a allowlist e o veredito de `--fail`.

`tools/quality/dryer.py` roda no CI e barra par de funcoes com semelhanca >= 0,8.
Um erro de leitura da allowlist ou de comparacao de chave ali nao derruba teste
nenhum -- so deixa de barrar duplicacao, calado. Entao o veredito e testado aqui.
"""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
QUALITY = REPO_ROOT / "tools" / "quality"
# Como quando o CI roda `python tools/quality/dryer.py`: a pasta do script entra no
# caminho, e com ela o `allowlists.py` que os tres portoes importam.
if str(QUALITY) not in sys.path:
    sys.path.insert(0, str(QUALITY))
_SPEC = importlib.util.spec_from_file_location("dryer", QUALITY / "dryer.py")
assert _SPEC is not None and _SPEC.loader is not None
dryer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(dryer)


def _funcao(nome: str, mensagem: str) -> str:
    """Funcao de 47 tokens normalizados -- acima do piso de `--min-tokens`, que e 40."""
    return (
        f"def {nome}(valores, limite):\n"
        "    total = 0\n"
        "    vistos = []\n"
        "    for valor in valores:\n"
        "        if valor < 0:\n"
        "            continue\n"
        f"        if valor > limite:\n"
        f"            raise ValueError('{mensagem}')\n"
        "        vistos.append(valor)\n"
        "        total += valor\n"
        "    return total, vistos\n"
    )


#: Duas copias com nomes diferentes: o dryer apaga nomes e literais, entao casam em 1,00.
COPIA_A = _funcao("soma_a", "alto")
COPIA_B = _funcao("soma_b", "demais")

#: Funcao de forma diferente, acima do piso de tokens: nao casa com as copias acima.
OUTRA = (
    "def outra(mapa, chaves):\n"
    "    saida = {}\n"
    "    for chave in chaves:\n"
    "        valor = mapa.get(chave)\n"
    "        if valor is None:\n"
    "            saida[chave] = ''\n"
    "        elif isinstance(valor, str):\n"
    "            saida[chave] = valor.strip().lower()\n"
    "        else:\n"
    "            saida[chave] = repr(valor)\n"
    "    while len(saida) > 100:\n"
    "        saida.popitem()\n"
    "    return saida\n"
)


def _ajudante(nome: str) -> str:
    """Funcao de 69 tokens normalizados, para ser aninhada numa mae ou copiada solta."""
    return (
        f"def {nome}(valores, limite):\n"
        "    total = 0\n"
        "    vistos = []\n"
        "    for valor in valores:\n"
        "        if valor < 0:\n"
        "            continue\n"
        "        if valor > limite:\n"
        "            raise ValueError('alto')\n"
        "        vistos.append(valor)\n"
        "        total += valor\n"
        "    if not vistos:\n"
        "        return 0, []\n"
        "    media = total / len(vistos)\n"
        "    return media, sorted(vistos)\n"
    )


#: Mae feita quase so do ajudante aninhado nela: o `def`, o ajudante e um `return`
#: de uma linha, 15 tokens proprios. Medindo o ajudante tambem dentro da mae, a
#: unidade da mae tem 84 tokens e o par `mae <-> ajudante` sai em 0,90.
MAE_COM_AJUDANTE = (
    "def mae(valores, limite):\n"
    + textwrap.indent(_ajudante("ajudante"), "    ")
    + "    return ajudante(valores, limite)\n"
)
#: O mesmo ajudante solto noutro modulo, com outro nome: duplicacao de verdade.
COPIA_DO_AJUDANTE = _ajudante("copia")


def _com_lambdas(nome: str) -> str:
    """Funcao de 71 tokens, 38 deles nas duas `lambda` -- sem elas sobram 33, abaixo do piso."""
    return (
        f"def {nome}(valores, limite):\n"
        "    alta = lambda valor: valor * 2 + limite if valor > limite else valor - limite\n"
        "    baixa = lambda valor: (valor + limite) // 2 if valor < limite else valor * limite\n"
        "    return [alta(valor) if indice % 2 else baixa(valor) for indice, valor in enumerate(valores)]\n"
    )


class _RunsTheDryer:
    """Roda o `main` do dryer sobre `self.root`, como o CI o roda.

    Mora aqui para os dois casos de portao abaixo nao terem duas copias da mesma
    chamada -- o arquivo de teste do portao de duplicacao e o ultimo lugar onde
    uma copia dessas devia estar.
    """

    root: Path

    def _run(self, *extra: str) -> tuple[int, str, str]:
        argv = ["dryer.py", str(self.root), "--min-rank", "0.8", *extra]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = dryer.main()
        return code, out.getvalue(), err.getvalue()


class AllowlistTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="dryer-allowlist-"))

    def _write(self, text: str) -> Path:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_pair_with_a_justification_is_allowed(self):
        path = self._write("core/um.py:f <-> core/dois.py:g  # simetria legitima, R-999\n")

        self.assertEqual({(("core/dois.py", "g"), ("core/um.py", "f")): 1}, dryer.read_allowlist(path))

    def test_the_two_sides_can_come_in_either_order(self):
        # Quem copia a linha do relatorio nao sabe em que ordem o dryer achou o par.
        primeira = self._write("core/um.py:f <-> core/dois.py:g  # motivo\n")
        chave = dryer.read_allowlist(primeira)
        segunda = self._write("core/dois.py:g <-> core/um.py:f  # motivo\n")

        self.assertEqual(chave, dryer.read_allowlist(segunda))

    def test_two_functions_of_the_same_name_in_one_file_are_one_key(self):
        # O caso real: as duas estrategias `decide` de `orientation.py`.
        path = self._write("core/um.py:decide <-> core/um.py:decide  # duas regras do mesmo protocolo\n")

        self.assertEqual({(("core/um.py", "decide"), ("core/um.py", "decide")): 1}, dryer.read_allowlist(path))

    def test_an_entry_without_a_justification_is_an_error(self):
        path = self._write("core/um.py:f <-> core/dois.py:g\n")

        with self.assertRaises(dryer.AllowlistError) as caught:
            dryer.read_allowlist(path)

        self.assertIn("justificativa", str(caught.exception))
        self.assertIn(":1:", str(caught.exception), "o erro aponta a linha")

    def test_an_empty_justification_after_the_hash_is_an_error(self):
        # `g  #` passaria por "tem justificativa" numa leitura por presenca do `#`.
        path = self._write("core/um.py:f <-> core/dois.py:g  #   \n")

        with self.assertRaises(dryer.AllowlistError):
            dryer.read_allowlist(path)

    def test_an_entry_without_the_pair_separator_is_an_error(self):
        path = self._write("core/um.py:f  # falta o outro lado\n")

        with self.assertRaises(dryer.AllowlistError) as caught:
            dryer.read_allowlist(path)

        self.assertIn("<->", str(caught.exception))

    def test_a_side_without_a_function_name_is_an_error(self):
        path = self._write("core/um.py <-> core/dois.py:g  # falta o nome da funcao\n")

        with self.assertRaises(dryer.AllowlistError) as caught:
            dryer.read_allowlist(path)

        self.assertIn("caminho:funcao", str(caught.exception))

    def test_the_header_comment_and_blank_lines_are_ignored(self):
        path = self._write("# cabecalho que explica o formato\n\n   \n#\n")

        self.assertEqual({}, dryer.read_allowlist(path))

    def test_a_backslash_path_is_read_as_the_repository_path(self):
        path = self._write("core\\um.py:f <-> core\\dois.py:g  # motivo\n")

        self.assertEqual({(("core/dois.py", "g"), ("core/um.py", "f")): 1}, dryer.read_allowlist(path))

    # A linha repetida: duas entradas para a mesma chave desculpam o mesmo par, e o
    # portao de entrada velha so sabe apontar uma delas -- a outra fica no arquivo
    # para sempre, sem nada que a reprove.

    def test_a_repeated_entry_is_an_error(self):
        path = self._write(
            "core/um.py:f <-> core/dois.py:g  # simetria legitima, R-999\n"
            "core/um.py:f <-> core/dois.py:g  # a mesma excecao, outra vez\n"
        )

        with self.assertRaises(dryer.AllowlistError) as caught:
            dryer.read_allowlist(path)

        self.assertIn("repetida", str(caught.exception))
        self.assertIn(":2:", str(caught.exception), "o erro aponta a segunda ocorrencia")
        self.assertIn("linha 1", str(caught.exception), "e diz onde esta a primeira")

    def test_the_same_pair_with_the_sides_swapped_is_repeated(self):
        """O sutil: as duas linhas nao sao iguais, a chave e -- `A <-> B` e `B <-> A`."""
        path = self._write(
            "core/um.py:f <-> core/dois.py:g  # motivo\n"
            "core/dois.py:g <-> core/um.py:f  # o mesmo par na ordem do outro relatorio\n"
        )

        with self.assertRaises(dryer.AllowlistError) as caught:
            dryer.read_allowlist(path)

        self.assertIn("repetida", str(caught.exception))

    def test_two_entries_for_different_pairs_are_not_repeated(self):
        path = self._write(
            "core/um.py:f <-> core/dois.py:g  # motivo\ncore/um.py:f <-> core/tres.py:h  # outro motivo\n"
        )

        self.assertEqual(2, len(dryer.read_allowlist(path)))

    def test_the_repository_allowlist_is_readable(self):
        # O arquivo de verdade: uma linha torta nele quebraria o CI, nao a suite.
        allowlist = QUALITY / "dry_allowlist.txt"

        self.assertTrue(allowlist.is_file(), "o portao do CI aponta para este arquivo")
        for pair in dryer.read_allowlist(allowlist):
            for module, function in pair:
                with self.subTest(entry=f"{module}:{function}"):
                    self.assertTrue((REPO_ROOT / module).is_file(), "entrada de modulo que nao existe mais")


class GateTests(_RunsTheDryer, unittest.TestCase):
    """`--fail` sobre uma arvore de mentira com um par duplicado dentro."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="dryer-gate-"))
        self.root = self.directory / "pacote"
        self.root.mkdir()
        (self.root / "um.py").write_text(COPIA_A, encoding="utf-8")
        (self.root / "dois.py").write_text(COPIA_B, encoding="utf-8")

    def _allowlist(self, text: str) -> str:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def _entrada(self, primeira: str, segunda: str, motivo: str) -> str:
        um = f"{(self.root / 'um.py').as_posix()}:{primeira}"
        dois = f"{(self.root / 'dois.py').as_posix()}:{segunda}"
        return f"{um} <-> {dois}  # {motivo}\n"

    def test_a_duplicated_pair_fails_the_gate(self):
        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("soma_a", out)
        self.assertIn("1 fora da allowlist", out)

    def test_without_fail_the_same_pair_only_reports(self):
        code, out, _ = self._run()

        self.assertEqual(0, code, "sem --fail o dryer e relatorio, nao portao")
        self.assertIn("soma_a", out)

    def test_a_tree_with_nothing_over_the_rank_passes(self):
        (self.root / "dois.py").unlink()

        code, out, _ = self._run("--fail")

        self.assertEqual(0, code)
        self.assertIn("0 pares com nota >= 0.8", out)

    def test_an_allowlisted_pair_passes_the_gate(self):
        entry = self._entrada("soma_a", "soma_b", "simetria de dominio, sai na fase seguinte")

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry))

        self.assertEqual(0, code)
        self.assertIn("0 fora da allowlist", out)
        self.assertIn("0 velhas na allowlist", out, "a entrada que desculpa um par nao e velha")
        self.assertIn("(allowlist)", out, "o par desculpado continua no relatorio")

    def test_the_allowlisted_pair_passes_with_the_sides_swapped(self):
        um = f"{(self.root / 'um.py').as_posix()}:soma_a"
        dois = f"{(self.root / 'dois.py').as_posix()}:soma_b"

        code, _, _ = self._run("--fail", "--allowlist", self._allowlist(f"{dois} <-> {um}  # motivo\n"))

        self.assertEqual(0, code)

    def test_an_entry_with_the_line_numbers_from_the_report_does_not_excuse_the_pair(self):
        """`modulo.py:1` e o que se copia do relatorio sem pensar -- a chave nao e isso."""
        um = f"{(self.root / 'um.py').as_posix()}:1"
        dois = f"{(self.root / 'dois.py').as_posix()}:1"
        entry = f"{um} <-> {dois}  # copiado do relatorio com a linha no lugar do nome\n"

        code, _, _ = self._run("--fail", "--allowlist", self._allowlist(entry))

        self.assertEqual(1, code)

    def test_an_allowlist_entry_for_another_pair_does_not_excuse_this_one(self):
        entry = self._entrada("soma_a", "outra", "motivo")

        code, _, _ = self._run("--fail", "--allowlist", self._allowlist(entry))

        self.assertEqual(1, code)

    def test_an_allowlist_without_a_justification_stops_the_gate(self):
        entry = self._entrada("soma_a", "soma_b", "").rstrip(" #\n") + "\n"

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(entry))

        self.assertEqual(2, code, "allowlist ilegivel nao e portao verde")
        self.assertIn("justificativa", err)

    def test_a_repeated_allowlist_entry_stops_the_gate(self):
        entry = self._entrada("soma_a", "soma_b", "simetria de dominio")

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(entry + entry))

        self.assertEqual(2, code, "allowlist que diz a mesma coisa duas vezes nao e portao verde")
        self.assertIn("repetida", err)
        self.assertIn("allowlist.txt:2:", err, "o portao diz qual linha sobrou")
        self.assertIn("linha 1", err)

    def test_the_key_survives_a_line_added_above_the_pair(self):
        """A chave e caminho mais nome: mexer no arquivo nao expira a excecao."""
        entry = self._entrada("soma_a", "soma_b", "motivo")
        allowlist = self._allowlist(entry)
        (self.root / "um.py").write_text("CONSTANTE = 1\n\n\n" + COPIA_A, encoding="utf-8")

        code, out, _ = self._run("--fail", "--allowlist", allowlist)

        self.assertEqual(0, code)
        self.assertIn("um.py:4", out, "o par mudou de linha")

    # A entrada velha: a excecao sobrevive a duplicacao que a justificava. Sem
    # este portao a allowlist so cresce, e nada mais na suite reprova uma linha
    # que deixou de corresponder a algum par acima da nota.

    def test_an_entry_that_matches_no_measured_pair_fails_the_gate(self):
        # Um dos dois lados saiu do pacote; a linha ficaria listada para sempre.
        (self.root / "dois.py").unlink()
        entry = self._entrada("soma_a", "soma_b", "motivo que ja nao vale")

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry))

        self.assertEqual(1, code)
        self.assertIn("1 velhas na allowlist", out)
        self.assertIn("allowlist.txt:1:", out, "o portao diz qual linha sobrou")
        self.assertIn("entrada velha", out)

    def test_an_entry_for_a_pair_under_the_rank_is_stale(self):
        """O caso sutil: as duas funcoes continuam no pacote, o que caiu foi a semelhanca."""
        (self.root / "tres.py").write_text(OUTRA, encoding="utf-8")
        um = f"{(self.root / 'um.py').as_posix()}:soma_a"
        tres = f"{(self.root / 'tres.py').as_posix()}:outra"
        viva = self._entrada("soma_a", "soma_b", "simetria de dominio")
        paga = f"{um} <-> {tres}  # a uniao aconteceu e a semelhanca caiu\n"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(viva + paga))

        self.assertEqual(1, code, "a entrada viva nao salva a velha")
        self.assertIn("0 fora da allowlist", out, "nenhum par desculpado a mais")
        self.assertIn("1 velhas na allowlist", out)
        self.assertIn("allowlist.txt:2:", out, "o numero e a linha de verdade, nao uma constante")

    def test_without_fail_a_stale_entry_only_reports(self):
        (self.root / "dois.py").unlink()
        entry = self._entrada("soma_a", "soma_b", "motivo que ja nao vale")

        code, out, _ = self._run("--allowlist", self._allowlist(entry))

        self.assertEqual(0, code, "sem --fail o dryer e relatorio, nao portao")
        self.assertIn("entrada velha", out)

    def test_the_gate_passes_again_once_the_stale_line_goes(self):
        (self.root / "dois.py").unlink()
        velha = self._entrada("soma_a", "soma_b", "motivo que ja nao vale")
        self.assertEqual(1, self._run("--fail", "--allowlist", self._allowlist(velha))[0])

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist("# so o cabecalho\n"))

        self.assertEqual(0, code)
        self.assertIn("0 velhas na allowlist", out)


class NestedFunctionTests(_RunsTheDryer, unittest.TestCase):
    """Cada funcao aninhada conta uma vez, na unidade dela, nunca tambem na mae.

    O medidor rendia a aninhada como unidade propria **e** guardava o corpo dela
    dentro da unidade da mae, entao toda mae feita quase so do seu ajudante casava
    com o ajudante -- `definitions <-> visit` de `tools/quality/conf_tests.py` em
    0,90. Duplicacao que nao existe reprova o portao, e a saida era listar o par
    na allowlist em lugar de corrigir o medidor.
    """

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="dryer-aninhada-"))
        self.root = self.directory / "pacote"
        self.root.mkdir()

    def _write(self, nome: str, source: str) -> None:
        (self.root / nome).write_text(source, encoding="utf-8")

    def test_a_parent_made_mostly_of_its_nested_helper_is_not_a_pair(self):
        self._write("mae.py", MAE_COM_AJUDANTE)

        code, out, _ = self._run("--fail")

        self.assertEqual(0, code, "a mae nao duplica o ajudante que ela mesma contem")
        self.assertIn("0 pares com nota >= 0.8", out)

    def test_the_nested_helper_still_pairs_with_a_copy_elsewhere(self):
        """O outro lado: a aninhada sai da mae, nao da medicao."""
        self._write("mae.py", MAE_COM_AJUDANTE)
        self._write("copia.py", COPIA_DO_AJUDANTE)

        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("1 pares com nota >= 0.8", out)
        self.assertIn("ajudante @", out)
        self.assertIn("copia @", out)
        self.assertNotIn("mae @", out, "a mae nao entra em par nenhum: o corpo medido ali nao e dela")

    def test_a_lambda_stays_in_the_unit_of_the_function_that_holds_it(self):
        """A `lambda` nao e unidade de ninguem: tirando-a da mae ela sairia da medicao.

        As duas funcoes aqui tem 71 tokens, 38 deles dentro das `lambda`. Se as
        linhas delas saissem da unidade, sobrariam 33 em cada uma -- abaixo do piso
        de `--min-tokens` -- e o par de copias nao seria medido por ninguem.
        """
        self._write("um.py", _com_lambdas("regras"))
        self._write("dois.py", _com_lambdas("outras_regras"))

        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("1 pares com nota >= 0.8", out)
        self.assertIn("1.00", out, "duas copias com nomes diferentes casam em 1,00")


if __name__ == "__main__":
    unittest.main()
