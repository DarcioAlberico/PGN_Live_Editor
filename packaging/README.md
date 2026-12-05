# Empacotamento

O público-alvo não instala Python. O que ele quer é um `.exe` que abre.

```powershell
uv sync --extra dev --extra package
uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
```

O resultado sai em `dist/PGN Live Editor/`. A pasta inteira é o programa —
copiar só o `.exe` não funciona.

## Dois executáveis, um spec

São dois pacotes, e a diferença entre eles é o leitor de diagramas (o extra
`diagram-ocr`: torch, torchvision, OpenCV, PyMuPDF, numpy).

| Pacote | Como | Tamanho medido | O que faz |
|---|---|---|---|
| leve | `uv sync --frozen --extra dev --extra package` | 121 MiB | edita PGN, abre PDF, confere com o motor. Pedir leitura de diagrama responde dizendo o que instalar. |
| completo | o mesmo, com `--extra diagram-ocr` e `PGN_BUNDLE_DIAGRAM_OCR=1` | 717 MiB | o mesmo, e lê diagrama e PDF inteiro sem nada instalado na máquina. |

```powershell
uv sync --frozen --extra dev --extra package --extra diagram-ocr
$env:PGN_BUNDLE_DIAGRAM_OCR = "1"
uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
```

A variável **não escolhe o que entra** no pacote: quem escolhe é o ambiente que
empacota, como já acontece com o `text-ocr` mais abaixo. Ela declara qual dos
dois se está construindo, e o spec para se o ambiente discordar. Sem essa
declaração os dois jeitos de errar passam calados:

- `uv sync` com o extra e sem a variável: o pacote "leve" sai com 717 MiB.
  Ninguém pesa uma pasta antes de publicar, e são seis vezes o download
  prometido.
- a variável sem o extra: sai um pacote "completo" que abre, deixa escolher o
  PDF, e só na leitura diz que falta instalar coisa — num pacote que existe para
  ler.

As duas paradas não são simétricas. Com a variável em 1 exigem-se os cinco
pacotes do extra: faltando um, não há leitura. Sem a variável basta o `torch`
estar ausente — o peso é ele (365 MiB dos 717) e é o único que ninguém
tem instalado por outro motivo. O PyMuPDF sozinho vale o botão "Ordenar colunas"
do painel de PDF, e por isso não obriga a declarar nada.

Os dois pacotes têm o mesmo nome de executável, de propósito: é o mesmo programa.
Para construir os dois lado a lado, separe a saída com `--distpath dist/completo`.

### Qual dos dois é este `.exe`

As duas pastas têm o mesmo nome, o mesmo ícone e a mesma janela. Até aqui a única
diferença visível era o tamanho — 121 MiB contra 717 MiB — e quem manda o
diagnóstico ao suporte não pesa pasta nenhuma. O relatório tem uma linha para isso:

```
Leitor de diagramas: disponível
```

```
Leitor de diagramas: indisponível — faltam torch, torchvision, cv2, numpy, pymupdf
  Este .exe é o pacote leve. O leitor vem dentro do pacote completo; instalar pacotes aqui não o acrescenta.
```

A segunda linha é diferente fora de um `.exe`: num checkout ou numa instalação por
wheel ela manda rodar `uv sync --extra diagram-ocr`. Num executável congelado não há
o que instalar — ele só importa do próprio pacote, e a saída é o outro download.

A procura é por `importlib.util.find_spec`, que acha os pacotes **sem importar
nenhum**: carregar o torch custa segundos e 365 MiB de DLL, e o diagnóstico é
justamente o que se pede quando o ambiente está incompleto. A lista dos cinco mora em
`pgn_live_editor/services/diagnostics.py`, e é a mesma que o spec lê para conferir o
ambiente que empacota: duas listas dariam um pacote aprovado no portão do build cujo
relatório mente na mão do suporte.

### Duas coisas que o pacote completo precisa e o leve não

Nenhuma das duas aparece no código-fonte: a suíte roda com torch instalado no
sistema, e as duas só existem dentro do `.exe`. O smoke `--com-ocr` achou as
duas na primeira construção.

**O `unittest` tem de entrar.** O `torch.utils.data.dataloader` o importa no
topo. Ele está nos `excludes` do pacote leve, onde não serve para nada; no
completo, sem ele, a primeira leitura morre com `ModuleNotFoundError: No module
named 'unittest'` — depois de carregar 365 MiB de torch, e só na mão do usuário.

**O runtime do Visual C++ vem do sistema, não das rodas.** Cada roda traz a sua
cópia, e elas não têm a mesma idade: a do PyQt6 (`PyQt6/Qt6/bin/MSVCP140.dll`) é
a **14.26, de 2019**, e a que o numpy traz é a 14.40. O PyInstaller junta as duas
no mesmo pacote, com o mesmo nome em pastas diferentes, e quem carrega depois usa
a que o Windows achar primeiro. Para o editor de texto isso nunca importou. Para
o torch importa: com a pasta do Qt na busca de DLL, o `c10.dll` casa com a 14.26
e falha com `WinError 1114` ("uma rotina de inicialização da biblioteca falhou").
Isolado a um arquivo: tirar `PyQt6/Qt6/bin/MSVCP140.dll` da busca faz o `c10.dll`
carregar; devolver, falhar.

O conserto não é escolher entre as cópias das rodas, é parar de distribuir cópia
de roda. O runtime do Visual C++ é componente do sistema, atualizado pelo Windows
Update, e a cópia do `System32` é a mais nova por construção (14.51 na máquina
onde isto foi medido). O spec troca a origem de todos eles, e **para o build** se
a máquina que empacota não tiver o runtime instalado, dizendo o que instalar — um
pacote montado com a cópia de 2019 constrói, abre, e só não lê diagrama.

O `MSVCP140_1.dll` e o `MSVCP140_2.dll` continuam no pacote: o `Qt6Core.dll` e o
`Qt6Gui.dll` os importam, e só a roda do PyQt6 os traz. Deixá-los de fora
obrigaria o usuário a instalar o redistribuível à mão.

### O portão: um nome de DLL, duas origens

Aquele defeito não se parecia com um defeito. O pacote construía, o exe abria, e só o
`c10.dll` não carregava. O sinal que o teria mostrado na primeira olhada está na lista
de binários do PyInstaller: duas entradas com o mesmo nome de arquivo e conteúdos
diferentes. Depois da troca pelo System32, o spec confere isso e **para o build** se
achar, dizendo quais nomes e de onde vem cada cópia.

Só `.dll`. Um `.pyd` é carregado pelo caminho completo do pacote que o contém, e nome
repetido ali é normal — o `mypy` do ambiente de desenvolvimento tem onze
`__init__.cp312-win_amd64.pyd` diferentes. A ambiguidade que derruba o torch é a do
carregador do Windows, que resolve dependência **por nome**.

**Só no pacote completo, e isso foi medido antes de ligar o portão.** O pacote leve
sai hoje com 88 `.dll` em 85 nomes, e os três nomes que repetem entram com conteúdos
diferentes:

| Nome | As duas origens |
|---|---|
| `msvcp140.dll` | `PyQt6/Qt6/bin/` e `winrt/` (roda do extra `text-ocr`) |
| `vcruntime140.dll` | `PyQt6/Qt6/bin/` e a raiz do pacote (a cópia que vem com o Python) |
| `vcruntime140_1.dll` | as mesmas duas |

São exatamente os arquivos que a troca pelo System32 conserta — e ela só acontece no
pacote completo. Ligar o portão no leve exigiria fazer a mesma troca lá, e a decisão é
manter aquele executável como está: ele não carrega torch e não tem o defeito. Uma
lista de exceções com esses três nomes seria pior que portão nenhum, porque cegaria
justamente para o único defeito que ele existe para pegar. (No CI o job do pacote leve
não instala o extra `text-ocr`, então lá a primeira linha da tabela não aparece.)

## Duas decisões que estão no spec

**Pasta única, não arquivo único.** O `--onefile` descompacta o Qt inteiro numa
pasta temporária *a cada abertura*: são alguns segundos de espera antes da
janela aparecer, e é o padrão que mais aciona antivírus. Uma pasta de 121 MiB que
abre na hora vale mais que um arquivo de 60 MB que demora. No pacote completo a
conta é a mesma seis vezes maior: são 717 MiB para descompactar a cada abertura.

**Sem os módulos Qt que o programa não usa.** QML, Quick, Multimedia e
WebEngine somam cerca de 40 MB e não entram em nada aqui. Já `QtPdf`, `QtSvg` e
os widgets deles precisam ser declarados à mão em `hiddenimports`: o analisador
do PyInstaller não os encontra sozinho, porque o painel de PDF e o tabuleiro os
importam por caminho que ele não segue. Sem isso o executável constrói, abre, e
quebra na primeira vez que se abre um PDF — que é o pior tipo de falha, porque
só aparece na mão do usuário.

## O modelo de diagramas vai junto

O `piece_classifier.pt` (8,8 MB) entra nos **dois** pacotes, e é o único jeito de
um `.exe` ler diagrama. No completo é ele que faz a leitura acontecer sem arquivo
nenhum de fora. No leve ele viaja sem o torch que o usa — 8,8 MB que ninguém lá
vai abrir, e que ficam porque é no exe leve que o `--diagnostico` do CI prova, de
fora, que o spec embutiu os pesos e que o programa os acha dentro do pacote
(R-807). Ele vem de `pgn_live_editor/models/` no repositório, e não do
pacote instalado: ele saiu do `package-data` para não pesar em todo wheel
(R-807), então um ambiente com o programa instalado não editável não o teria.
Se o arquivo não estiver lá, o build para com uma mensagem — um `.exe` sem o
modelo constrói, abre, e só falha na primeira leitura de diagrama.

Para conferir no executável pronto: `"PGN Live Editor.exe" --diagnostico d.txt`
traz o nome do modelo e o sha256 dele. É o que o `tools/ci/smoke_exe.py` checa.

Ao construir um wheel no próprio checkout, apague antes `pgn_live_editor.egg-info/`:
o setuptools relê o `SOURCES.txt` da construção anterior, e um `.pt` que entrou uma
vez volta em todo wheel seguinte, mesmo com o `package-data` limpo (medido na R-807).
No CI a pasta não existe e o problema não aparece.

## Stockfish junto (opcional)

Por padrão o motor **não** vai no pacote: o executável já tem 121 MiB e o programa
funciona sem ele. Para levar o Stockfish que está em `engine/`:

```powershell
$env:PGN_BUNDLE_ENGINE = "1"
uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
```

Entram o `stockfish*.exe` e, ao lado dele, `Copying.txt`, `AUTHORS` e o `README.md`
do Stockfish. Não é enfeite: o Stockfish é GPLv3, e distribuir o binário obriga a
levar a licença junto e a indicar onde está o código-fonte (o README dele aponta o
repositório oficial). O código-fonte em `engine/stockfish/src` não entra no pacote.

O programa acha o motor sozinho dentro do pacote; ninguém precisa configurar nada.

## OCR de texto

Se o ambiente que empacota tiver o extra `text-ocr` (`uv sync --extra text-ocr`),
os módulos `winrt` entram no pacote e o executável lê PDFs escaneados. Sem o
extra, o executável funciona igual, só sem o botão de OCR.

## Conferência

O `tools/ci/smoke_exe.py` aciona o executável de fora, como o usuário o aciona, e
cada pacote tem a sua prova:

```powershell
uv run python tools/ci/smoke_exe.py "dist/PGN Live Editor/PGN Live Editor.exe"
uv run python tools/ci/smoke_exe.py --com-ocr "dist/PGN Live Editor/PGN Live Editor.exe"
```

São seis conferências para cada pacote: quatro iguais e duas próprias. O
`--diagnostico` está entre as quatro e ainda assim depende do pacote — é a única
coisa que os dois exes **têm de dizer diferente**: o leve, que não tem o leitor de
diagramas; o completo, que tem.

Sem `--com-ocr` exige-se que a leitura **recuse dizendo o que instalar**; com
`--com-ocr`, que ela **aconteça**: a FEN exata de um diagrama de verdade
(desenhado na hora pela mesma `tests/chess_diagram_fixture.py` da suíte) e um PDF
de três páginas lido pelo caminho do botão, o `--worker full-pdf`, conferindo o
JSONL página a página, o texto da camada de texto e as linhas de progresso. O
pacote se declara na linha de comando em vez de o smoke descobrir pelo resultado:
um smoke que aceita os dois finais não reprova nem o leve que saiu com 717 MiB nem
o completo que saiu sem o leitor.

É o que o CI roda nos jobs `windows` e `windows-diagram-ocr`. Lá a máquina é
nova a cada execução e o pacote sai do lock, sem nada da máquina de quem
desenvolve. O venv que empacota continua ao lado, mas o `.exe` congelado só
importa do próprio pacote. É o último critério da Definição de pronto v3.

Ainda assim vale abrir o executável à mão antes de distribuir e passar por: abrir
um PDF, exportar um PGN, conferir com o motor. São os três caminhos que dependem
de arquivo externo, e nenhum smoke abre a janela.
