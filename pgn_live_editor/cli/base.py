"""Constantes e o erro comum aos comandos da linha de comando."""

from __future__ import annotations

from ..core.issues import ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN, ACTION_TO_COMMENT

#: Os comandos da linha de comando.
COMMANDS = ("converter", "verificar", "exportar", "motor", "ia", "consertar", "cabecalhos", "aplicar")


#: O pedido de ajuda, com as formas em portugues.
HELP_FLAGS = ("-h", "--help", "--ajuda", "ajuda")


EXIT_OK = 0


EXIT_PROBLEMS = 1


EXIT_USAGE = 2


#: O idioma quando o texto nao diz o dele: o mesmo padrao da janela.
DEFAULT_LOCALE = "pt"


AUTO_LOCALE = "auto"


#: Mesma lista de `services.preferences_service.LOCALES`, sem importar o modulo de preferencias.
LOCALE_CHOICES = ("pt", "en", "es", "de", "fr", "it")


#: Formato de saida do `exportar` pela extensao do arquivo.
FORMAT_BY_SUFFIX = {".pgn": "pgn", ".html": "html", ".htm": "html", ".json": "json", ".txt": "texto"}


FORMATS = ("pgn", "html", "json", "texto")


SUFFIX_BY_FORMAT = {"pgn": ".pgn", "html": ".html", "json": ".json", "texto": ".txt"}


SEVERITY_ORDER = ("error", "warning", "info")


#: Versao do contrato do `--json`: sobe so quando um campo some ou muda de sentido.
JSON_VERSION = 1


#: O nome de cada acao do alerta como o comando `aplicar` a recebe.
ACTION_NAMES = {
    ACTION_ACCEPT: "aceitar",
    ACTION_TO_COMMENT: "comentar",
    ACTION_IGNORE: "ignorar",
    ACTION_LEARN: "aprender",
}


#: Mesma lista de `services.ai_providers.PROVIDERS`, sem importar o modulo para montar a ajuda.
PROVIDER_CHOICES = ("ollama", "lmstudio", "claude")


class CliError(Exception):
    """Entrada ou opcao que o comando nao pode atender; a mensagem vai para a pessoa."""
