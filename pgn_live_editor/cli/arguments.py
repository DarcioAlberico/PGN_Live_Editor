"""Os argumentos da linha de comando: o leitor do argparse e as opcoes de cada comando."""

from __future__ import annotations

import argparse
import re
from collections.abc import Callable
from typing import NoReturn

from .. import __version__
from .base import AUTO_LOCALE, FORMATS, LOCALE_CHOICES, PROVIDER_CHOICES


class UsageError(Exception):
    """Argumento que o argparse recusa, com o leitor (do comando) cujo uso mostrar."""

    def __init__(self, parser: argparse.ArgumentParser, message: str) -> None:
        super().__init__(message)
        self.parser = parser


#: As mensagens do argparse, na ordem em que sao trocadas.
ARGPARSE_MESSAGES = (
    (r"^the following arguments are required: ", "faltam argumentos obrigatórios: "),
    (r"^argument ", "argumento "),
    (r"invalid choice: ", "opção inválida: "),
    (r"\(choose from ", "(escolha entre "),
    (r"invalid int value: ", "pede um número inteiro: "),
    (r"expected one argument$", "pede um valor"),
)


class _Parser(argparse.ArgumentParser):
    """Levanta `UsageError` em vez de imprimir em ingles e encerrar o processo."""

    def error(self, message: str) -> NoReturn:
        for pattern, replacement in ARGPARSE_MESSAGES:
            message = re.sub(pattern, replacement, message)
        raise UsageError(self, message)


def _integer_from(minimum: int) -> Callable[[str], int]:
    """Tipo do argparse: inteiro de `minimum` para cima."""

    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            number = minimum - 1
        if number < minimum:
            raise argparse.ArgumentTypeError(f"pede um inteiro a partir de {minimum}: {value!r}")
        return number

    return parse


def _locale_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--idioma",
        choices=(AUTO_LOCALE, *LOCALE_CHOICES),
        default=AUTO_LOCALE,
        help="idioma da notação; 'auto' detecta pelo texto (padrão), e o projeto usa o dele",
    )


def _json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="um objeto JSON na saída, para outro programa ler")


def _pattern_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--padrao-cabecalho", help="o padrão de cabeçalho do livro: um .json, ou um .plez que já tenha um gravado"
    )
    parser.add_argument(
        "--linha",
        dest="linhas",
        action="append",
        type=lambda text: (text, False),
        help="uma linha do padrão, como '{White} – {Black}'; repita, na ordem da página",
    )
    parser.add_argument(
        "--opcional",
        dest="linhas",
        action="append",
        type=lambda text: (text, True),
        help="uma linha do padrão que pode faltar na página",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="pgn-live-editor",
        description="Sem comando, abre a janela. Com um comando, trabalha sem janela.",
        epilog="Entrada: .plez (projeto), .pdf, .jsonl (páginas já reconhecidas), ou texto (.txt, .pgn).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="comando", required=True, metavar="comando")

    converter = commands.add_parser("converter", help="texto ou PDF do livro -> PGN, pelo conversor de livro")
    converter.add_argument("entrada")
    converter.add_argument("-o", "--saida", help="o PGN; padrão: a entrada com .pgn")
    converter.add_argument("--projeto", help="grava também o projeto .plez com o texto convertido")
    converter.add_argument("--titulo", help="título do projeto; padrão: o nome da entrada")
    _pattern_options(converter)
    _locale_option(converter)
    _json_option(converter)

    verificar = commands.add_parser("verificar", help="lista os alertas da análise; sai com 1 se houver erro")
    verificar.add_argument("entrada", help="o arquivo, ou '-' para ler o texto da entrada padrão")
    verificar.add_argument("--so-erros", action="store_true", help="só os alertas de severidade erro")
    verificar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    verificar.add_argument(
        "--sem-cascata", action="store_true", help="sem os alertas que só existem por causa de uma recusa antes"
    )
    _locale_option(verificar)
    _json_option(verificar)

    exportar = commands.add_parser("exportar", help="partidas em PGN, HTML, JSON estrutural ou texto")
    exportar.add_argument("entrada")
    exportar.add_argument("-o", "--saida", help="o arquivo de saída; o formato sai da extensão")
    exportar.add_argument("--formato", choices=FORMATS, help="força o formato, seja qual for a extensão")
    exportar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    _locale_option(exportar)
    _json_option(exportar)

    motor = commands.add_parser("motor", help="confere as partidas com o motor UCI (Stockfish)")
    motor.add_argument("entrada")
    motor.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    motor.add_argument("--tempo", type=_integer_from(1), help="milissegundos por posição")
    motor.add_argument("--profundidade", type=_integer_from(0), help="profundidade fixa em vez de tempo")
    motor.add_argument("--limiar", type=_integer_from(1), help="queda mínima, em centipeões, para suspeitar do lance")
    motor.add_argument("--sem-variantes", action="store_true", help="só a linha principal")
    motor.add_argument("--motor", dest="motor_caminho", help="caminho do executável UCI")
    _locale_option(motor)
    _json_option(motor)

    ia = commands.add_parser("ia", help="testa um provedor de IA ou lista os modelos dele")
    ia.add_argument("acao", choices=("testar", "modelos"))
    ia.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    ia.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    ia.add_argument("--salvar", action="store_true", help="se o teste passar, grava o provedor local como padrão")
    _json_option(ia)

    consertar = commands.add_parser("consertar", help="a IA propõe a leitura dos lances recusados")
    consertar.add_argument("entrada")
    consertar.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    consertar.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    consertar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    consertar.add_argument(
        "--limite", type=_integer_from(0), default=10, help="quantas recusas perguntar, no máximo (padrão 10)"
    )
    consertar.add_argument("--aplicar", action="store_true", help="grava as propostas num arquivo novo (-o)")
    consertar.add_argument("-o", "--saida", help="o arquivo consertado; nunca a própria entrada")
    _locale_option(consertar)
    _json_option(consertar)

    cabecalhos = commands.add_parser(
        "cabecalhos",
        help="mostra os cabeçalhos que um padrão lê no livro, sem converter nada",
        epilog="Exemplo: cabecalhos livro.txt --linha '{Round}' --linha '{White} – {Black}' "
        "--linha '{Event}, {Site} {Date}' --opcional '{Opening} [{ECO}]'",
    )
    cabecalhos.add_argument("entrada")
    _pattern_options(cabecalhos)
    cabecalhos.add_argument(
        "--exemplo", help="as linhas (N-M, contadas de 1) do cabeçalho de uma partida: o padrão é sugerido por elas"
    )
    cabecalhos.add_argument("--ia", action="store_true", help="com --exemplo, a IA melhora a sugestão")
    cabecalhos.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    cabecalhos.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    cabecalhos.add_argument("--gravar", help="grava o padrão neste projeto .plez, para a janela usar na conversão")
    _json_option(cabecalhos)

    aplicar = commands.add_parser("aplicar", help="faz as ações de uma lista JSON nos alertas (para agentes)")
    aplicar.add_argument("entrada")
    aplicar.add_argument("-o", "--saida", required=True, help="o arquivo novo; nunca a própria entrada")
    aplicar.add_argument(
        "--acoes", default="-", help="o arquivo com a lista JSON de ações; '-' lê da entrada padrão (padrão)"
    )
    _locale_option(aplicar)
    _json_option(aplicar)
    for command in commands.choices.values():
        command.set_defaults(parser=command)
    return parser
