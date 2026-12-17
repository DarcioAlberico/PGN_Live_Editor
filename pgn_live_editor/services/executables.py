"""Executavel pelo nome no PATH, sem o diretorio corrente (S-15).

O motor UCI e a CLI do Claude sao achados pelo nome; os dois passam por aqui, e
nenhum dos dois pode ser um arquivo deixado na pasta de onde o programa foi
aberto. Sem Qt: a linha de comando usa sem carregar a janela.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def path_directories() -> list[str]:
    """As pastas do PATH onde vale procurar um executavel: so as absolutas.

    Uma entrada vazia do PATH (`C:\\bin;;C:\\tools`) e uma relativa (`.`, `bin`)
    sao resolvidas a partir do diretorio corrente, nos dois sistemas. Quem abre
    um `.pgn` por duplo clique entrega ao programa a pasta do arquivo clicado,
    que pode ser uma pasta baixada.
    """
    entries = os.environ.get("PATH", "").split(os.pathsep)
    return [entry for entry in entries if entry and Path(entry).is_absolute()]


def which_executable(name: str) -> str:
    """`shutil.which` sem o diretorio corrente (S-15).

    Passar `path=` nao resolve: no Windows o `shutil.which` insere `os.curdir`
    no **inicio** da busca sempre que o nome pedido nao tem pasta, e faz isso
    mesmo com `path=` explicito (`_win_path_needs_curdir`, em 3.12). O unico
    freio e a variavel de ambiente `NoDefaultCurrentDirectoryInExePath`, que o
    programa nao controla -- ela vem do Git Bash, por exemplo, e nao de quem
    clica no `.pgn`. Um `stockfish.exe` deixado na pasta do arquivo aberto seria
    iniciado como motor UCI, com o programa esperando 30 s por ele.

    Com a pasta ja dentro do nome, `shutil.which` procura **so** ali -- e
    continua aplicando o PATHEXT do Windows, que e o que faz `stockfish` achar
    `stockfish.exe`.
    """
    for directory in path_directories():
        found = shutil.which(os.path.join(directory, name))
        if found:
            return found
    return ""
