# PGN Live Editor

Editor de texto assistido para transformar texto de livro de xadrez em PGN confiável.
Cole o texto do PDF, vá marcando comentários, variantes e linha principal, é o programa
reconhece a estrutura em tempo real com tabuleiro sincronizado.

Documentação do projeto: [análise técnica](docs/ANALISE.md) - [específicação](docs/SPEC.md) - [roadmap](docs/ROADMAP.md) - [notação descritiva e Stockfish](docs/ANALISE_DESCRITIVA.md).

## Requisitos

- `uv` instalado
- Python 3.12 disponível localmente

## Uso com uv

Entre na pasta do projeto:

```powershell
cd pgn_live_editor
```

Se existir um `.venv` antigo apontando para um Python removido, recrie o ambiente:

```powershell
Remove-Item -Recurse -Force .venv
uv sync
```

Executar a aplicação:

```powershell
uv run pgn-live-editor
```

Para ativar a leitura nativa de diagramas baseada no `ChessVisionOFF_Puro`,
instale o extra opcional (o código e o modelo padrão já fazem parte deste
projeto — o modelo fica em `pgn_live_editor/models/` e não vai no pacote que o
`pip` instala, só no repositório e dentro do `.exe`; o `--diagnostico` mostra
qual arquivo o programa achou e o sha256 dele; um modelo alternativo pode ser
indicado por `PGN_DIAGRAM_OCR_MODEL`,
e só carrega depois que você confirma o conteúdo dele com o sha256 em
`PGN_DIAGRAM_OCR_MODEL_SHA256`; sem isso o programa recusa o arquivo e mostra o
valor a conferir):

```powershell
uv sync --extra diagram-ocr
uv run pgn-live-editor
```

Para ler o **texto** de PDFs escaneados (livro que é só imagem), o programa usa o OCR que
já vem no Windows 10/11. Basta o extra `text-ocr` -- ele pode ir junto com o outro:

```powershell
uv sync --extra text-ocr --extra diagram-ocr
```

Compatibilidade com o launcher antigo:

```powershell
uv run python main.py
```

## Linha de comando

Com um comando o programa trabalha sem abrir janela; um comando desconhecido sai com erro, e a
janela só abre sem argumento (ou com um arquivo que existe). Cada comando passa pelo mesmo caminho
da janela: o conversor de livro, a análise, a exportação e a conferência do motor.

```powershell
uv run pgn-live-editor converter livro.pdf --projeto livro.plez   # PDF, .jsonl ou texto -> PGN
uv run pgn-live-editor verificar livro.plez                       # um alerta por linha (ou `-`: entrada padrão)
uv run pgn-live-editor exportar livro.plez -o livro.html          # PGN, HTML, JSON ou texto
uv run pgn-live-editor motor partida.pgn --partida 3 --tempo 200  # conferência com o Stockfish
uv run pgn-live-editor ia testar                                  # a IA local responde?
uv run pgn-live-editor consertar livro.plez --limite 20           # a IA propõe leituras de recusas
uv run pgn-live-editor cabecalhos livro.txt --padrao-cabecalho p.json  # o que o padrão de cabeçalho lê
uv run pgn-live-editor aplicar livro.plez -o livro-2.plez --acoes acoes.json  # ações de um agente
uv run pgn-live-editor ajuda exportar                             # as opções de um comando
uv run pgn-live-editor --ajuda
uv run pgn-live-editor --version
```

- **Entrada:** projeto `.plez` (lido com o idioma, o dicionário e os alertas silenciados
  dele), `.pdf` (reconhecido como na janela, com o extra `diagram-ocr`), `.jsonl` (as páginas
  já reconhecidas) ou texto (`.txt`, `.pgn`).
- **Idioma:** `--idioma auto` (o padrão) detecta a notação pelo texto; `pt`, `en`, `es`, `de`,
  `fr` e `it` forçam um.
- **Saída:** um alerta por linha, no formato `arquivo:linha:coluna: severidade CÓDIGO: mensagem`.
  Com `--json` sai um objeto só, para outro programa ler.
- **Código de saída:** 0 sem problema; 1 quando o `verificar` acha erro, a IA não responde ou
  o padrão de cabeçalho não lê bloco nenhum ou o `aplicar` recusa uma ação; 2 para entrada ou
  opção inválida.

### IA

A IA é **local por padrão**: o Ollama, com o modelo `gemma4:e2b-it-qat`. O LM Studio também
serve (`--provedor lmstudio --modelo <nome>`). O Claude só entra quando `--provedor claude`
está escrito na linha de comando. Ele roda pela CLI `claude` já instalada, na sua assinatura,
sem chave de API, e usa o modelo `sonnet` por padrão. Antes de mandar algo para a nuvem, a
linha de comando avisa no `stderr`.

```powershell
uv run pgn-live-editor ia testar                                   # o provedor local padrão
uv run pgn-live-editor ia modelos --provedor lmstudio              # os modelos que ele tem
uv run pgn-live-editor ia testar --provedor lmstudio --modelo google/gemma-3-4b --salvar
uv run pgn-live-editor ia testar --provedor claude                 # nuvem, só a pergunta de teste
```

`--salvar` grava o provedor local que passou no teste como padrão, em `ia.json`, na pasta de
dados do programa. Esse arquivo também guarda os endereços dos servidores locais, o tempo
limite e o teto de tokens da resposta. Ele guarda também o `local_reasoning`: com o padrão
`none`, o modelo local responde sem raciocinar antes; vazio deixa o servidor decidir. A nuvem nunca vira padrão: um `ia.json` editado à mão
com `claude` volta para o padrão local.

### Consertar recusas

`consertar` pergunta à IA pela leitura de cada lance recusado. A pergunta vai só para a
primeira recusa de cada cadeia, porque as seguintes são consequência dela. A IA recebe o
trecho da linha em volta da recusa, até três lances antes e três depois, com a posição antes
do trecho. Ela devolve o trecho reescrito. Essa reescrita só vira **proposta** se passar por
duas regras:

- **Parece erro de leitura.** Ela troca um lance só, em até duas letras (`Ng6` → `Ng5`,
  `Nd7` → `Nbd7`), ou apaga um lance que aparece de novo no trecho. Lance novo, vários lances
  trocados ou mudança nos comentários são descartados.
- **A linha fica legal.** Na partida reanalisada, não sobra lance ilegal do trecho até o fim
  da linha, e a partida fica com menos erros. Por isso a recusa precisa ter pelo menos dois
  lances depois dela na mesma linha, que confirmam a correção. Recusa sem esses lances não é
  perguntada.

```powershell
uv run pgn-live-editor consertar livro.plez --limite 20                      # só mostra
uv run pgn-live-editor consertar livro.plez --aplicar -o livro-consertado.plez
uv run pgn-live-editor consertar livro.plez --provedor claude --partida 12   # nuvem, uma partida
```

Nada é gravado sem `--aplicar`, que exige um arquivo novo em `-o` e nunca escreve na
entrada. Com `--provedor claude`, o texto que sai da máquina são esses trechos, um por recusa
perguntada, e a linha de comando avisa no `stderr` antes de mandar. `--limite` (10 por
padrão) diz quantas recusas perguntar.

Na medição com 24 recusas dos livros de teste, o Claude Sonnet deu 3 propostas, todas com
cara de leitura de verdade, e o modelo local não deu nenhuma.

### Padrão de cabeçalho

O conversor reconhece sozinho o cabeçalho de quatro livros (`Game # 9`, `GAME 3`,
`Partida 17`, `FINAL 4`). Para um livro que imprime o cabeçalho de outro jeito, você
descreve o padrão: uma linha do padrão por linha impressa, com cada tag entre chaves.

```
12                                     {Round}
Kasparov,G – Karpov,A                  {White} – {Black}
World Championship, Moscow 1985 (16)   {Event}, {Site} {Date} ({_})
Sicilian Defence [B44]                 {Opening} [{ECO}]        (opcional)
```

- **Folgas:** qualquer espaço casa com qualquer espaço, a pontuação aceita espaço dos dois
  lados, qualquer traço (`-`, `–`, `—`) casa com outro, e as letras não olham maiúscula.
- **Cada tag lê o que ela pode ser:** `{Date}` lê uma data ou um ano (`1985` vira
  `1985.??.??`), `{WhiteElo}` e `{BlackElo}` três ou quatro dígitos, `{ECO}` o código,
  `{Round}` um número, `{White}` e `{Black}` texto que começa por letra. Tag desconhecida lê
  qualquer texto. `{_}` lê um trecho e o descarta; sozinho numa linha, aceita qualquer linha
  ali (menos na primeira, que é a que abre a partida).
- **Entre as linhas do padrão** pode haver linha em branco, marcador de página e número de
  página. Linha com lance numerado (`1.e4`) nunca é lida como cabeçalho.

**Na janela:** selecione no editor o cabeçalho de uma partida e use **Estrutura > Ensinar
padrão de cabeçalho pela seleção...** (Ctrl+Shift+H, também no botão direito). O diálogo
mostra cada linha impressa ao lado do padrão que ele sugere, e a coluna **Lê** diz o que cada
linha do padrão lê ali. Corrija o que a sugestão errou: embaixo, a prévia conta os blocos que
o padrão lê no livro inteiro e lista os que **quase** casaram. Duplo clique leva o editor até
o bloco. **Gravar no projeto** guarda o padrão (somado aos que o projeto já tem, ou no lugar
deles) e troca as linhas selecionadas pelas tags que ele lê; um Ctrl+Z desfaz a troca. No resto
do livro, a conversão de livro (Ctrl+Shift+L) passa a usá-lo.

Para mexer num padrão já gravado, sem selecionar nada, use **Estrutura > Padrões de cabeçalho do
projeto...**: edite as linhas e o nome, apague um deles ou mude a ordem (o primeiro que lê um
bloco fica com ele). A prévia conta com todos os padrões, e nada muda no projeto até **Gravar no
projeto**.

**Com a IA:** com um modelo local gravado (`ia testar --salvar`), o diálogo ganha
**Sugerir com a IA**. Ela recebe o exemplo e alguns cabeçalhos do livro que o padrão quase
leu, e propõe as linhas que a sugestão chutou (a primeira linha copiada como está, `{Opening}`
opcional, `{_}`, número sozinho fora do padrão). As linhas que a sugestão reconheceu ficam:
um modelo pequeno trocava `{White} – {Black}` por `{White},G – {Black},A`, que só lê aquele
jogo. Cada linha da IA só entra se ler a sua linha impressa, e só onde você ainda não mexeu;
linha recusada vai de volta para ela uma vez, com o motivo. A pergunta roda em segundo plano
e vai só ao provedor local: pela janela, o texto do livro não sai da máquina. Confira na
coluna **Lê**: o modelo pequeno (gemma4 de 2B) acerta pouco e pode ler um ano como
`{Round}`.

**Na linha de comando:**

```powershell
uv run pgn-live-editor cabecalhos livro.txt --linha "{Round}" --linha "{White} – {Black}" --linha "{Event}, {Site} {Date} ({_})" --opcional "{Opening} [{ECO}]"
uv run pgn-live-editor cabecalhos livro.txt --padrao-cabecalho padrao.json --gravar livro.plez
uv run pgn-live-editor converter livro.txt --padrao-cabecalho padrao.json --projeto livro.plez
uv run pgn-live-editor cabecalhos livro.txt --exemplo 12-15          # o padrão sugerido pelas linhas 12 a 15
uv run pgn-live-editor cabecalhos livro.txt --exemplo 12-15 --ia     # a IA local melhora a sugestão
```

`cabecalhos` não converte nada. Ele lista cada bloco que o padrão leu, com as tags, e os
blocos que **quase** casaram, apontando a linha que o padrão não leu. É por aí que se ajusta
o padrão. Com `--gravar`, o padrão vai para o projeto, e a conversão da janela
(Ctrl+Shift+L) passa a usá-lo. O `converter --projeto` também o grava. O `.json` traz um
padrão ou uma lista deles, para o livro que muda de formato:

```json
{"nome": "Livro X", "linhas": ["{Round}", "{White} – {Black}", "{Event}, {Site} {Date} ({_})",
  {"padrao": "{Opening} [{ECO}]", "opcional": true}]}
```

`--padrao-cabecalho` também aceita um `.plez` que já tenha um padrão gravado.

### Modo agente

O Claude Code, o Codex ou outro agente dirigem o programa pela linha de comando. Eles leem os
alertas com `verificar --json`, decidem o que fazer e mandam as decisões ao `aplicar`, que
faz os mesmos gestos do painel de alertas da janela.

```powershell
uv run pgn-live-editor verificar livro.plez --json --so-erros --sem-cascata --partida 12
uv run pgn-live-editor aplicar livro.plez -o livro-2.plez --acoes acoes.json --json
```

Cada alerta do `--json` traz:

- `id` (`inicio:fim:codigo`): o nome do alerta para o `aplicar`;
- `inicio` e `fim`: a posição no texto, em caracteres contados de 0, com o `\r` das quebras
  de linha do arquivo;
- `trecho`: o texto como está no arquivo (o `texto` pode vir normalizado: `Qz7#` por `Qz7++`);
- `cascata`: verdadeiro quando o alerta só existe por causa de uma recusa antes dele. Ele
  some quando essa recusa é consertada;
- `acoes`: o que o `aplicar` aceita para esse alerta;
- `sugestoes`: os lances que a análise propõe, cada um com o texto que o aceitar grava, a
  confiança e a fonte;
- `fen` e `legais`: a posição antes do lance e os lances legais nela. Vêm vazios na cascata,
  que não conhece a posição.

Todo objeto do `--json` leva `versao: 1`. A versão sobe se um campo sumir ou mudar de
sentido. Com `--json`, o erro de uso também sai como objeto, com `ok: false` e `erro`.
`--partida` (repetível) e `--sem-cascata` encurtam a lista: no livro maior, o `--json`
inteiro tem 3 MB.

As ações do `aplicar` são uma lista JSON, num arquivo (`--acoes`) ou na entrada padrão:

```json
[
  {"acao": "aceitar", "id": "1234:1237:UNRECOGNIZED_MOVE"},
  {"acao": "aceitar", "id": "2040:2043:UNRECOGNIZED_MOVE", "lance": "Nbd7"},
  {"acao": "comentar", "id": "3100:3112:UNRECOGNIZED_MOVE"},
  {"acao": "ignorar", "id": "4200:4203:UNRECOGNIZED_MOVE"},
  {"acao": "aprender", "id": "5010:5013:AUTO_CORRECTED"},
  {"acao": "trocar", "inicio": 6000, "fim": 6003, "trecho": "Ng6", "texto": "Ng5"}
]
```

- `aceitar` grava a primeira sugestão, ou o `lance` pedido entre as sugestões. Para qualquer
  outro texto, use `trocar`.
- `comentar` envolve o trecho em chaves.
- `ignorar` e `aprender` gravam no projeto e por isso só valem com `.plez`.
- `trocar` põe `texto` no lugar do trecho de `inicio` a `fim`, se lá estiver o `trecho`
  esperado.

Uma ação só vale se o alerta ainda existe na análise da entrada e oferece essa ação. Se duas
ações mexem no mesmo trecho, a segunda é recusada. Cada recusa volta com o número da ação e o
motivo. O resultado vai sempre para um arquivo novo do mesmo tipo (`-o`), nunca para a
entrada. Assim o agente trabalha em rodadas, de arquivo em arquivo, e confere cada uma com o
`verificar`. O `aplicar` sai com 1 se recusou alguma ação; se recusou todas, não grava nada.

Num `.plez`, o `aplicar` guarda o que a janela guarda: cada aceitação conta para o
"Aprender", e o trecho ignorado fica decidido na fila de revisão. Na terceira aceitação da
mesma correção, a saída avisa (`aprender_sugeridos` no `--json`), mas nada entra no
dicionário sem uma ação `aprender`. Se a aceitação levou a última ocorrência, não sobra
alerta: o `aprender` vai então sem `id`, com o `texto` e o `lance`
(`{"acao": "aprender", "texto": "Qz7", "lance": "Qd7"}`, como o aviso já mostra), e só vale
para uma correção já aceita no projeto ou antes, na mesma lista. Com `id`, a regra vale no
idioma da linha do alerta; sem `id`, nos idiomas do projeto, como a regra digitada na janela.

Nos quatro livros de teste, um agente que só aceita a primeira sugestão de cada recusa fora da
cascata levou o Hansen de 351 para 184 erros em três rodadas, e o Stonewall de 1 689 para 960.
Aceitar sem olhar não garante que a leitura está certa: quem decide é o agente.

**Privacidade.** O `verificar --json` traz trechos do livro. Com um agente na nuvem (Claude
Code, Codex), esses trechos saem da máquina, como qualquer arquivo que ele leia. Com um
modelo local, ficam nela.

A skill pronta para o Claude Code está em `docs/agente/pgn-live-editor/SKILL.md`. Copie a pasta
`pgn-live-editor` para `~/.claude/skills/`, ou para `.claude/skills/` na pasta dos livros. No
Codex, o mesmo texto serve de `AGENTS.md` na pasta dos livros.

A linha de comando é a do programa instalado pelo `uv` ou pelo `pip`. O `.exe` empacotado não
tem console, e por isso não mostra o que ela escreve.

## Fluxo de trabalho

1. **Colar** o texto do PDF (ou **importar** um `.pgn`/`.txt` com `Ctrl+I`).
2. **Limpar a colagem** com `Ctrl+Shift+V`: remonta palavras cortadas no fim da linha,
   junta linhas quebradas, tira números de página e cabeçalhos repetidos. Tem prévia.
3. Ir marcando a estrutura **sem digitar delimitador nenhum**:
   selecionar a prosa e `Ctrl+K`, selecionar os lances alternativos e `Ctrl+9`.
4. **Renumerar** com `Ctrl+R` para o programa acertar todos os números de lance
   a partir do tabuleiro.
5. Conferir os alertas (`F8`) e o tabuleiro.
6. **Salvar o projeto** (`Ctrl+S`) em `.plez` - guarda o **texto bruto**, que é o trabalho de verdade.
7. **Exportar PGN** (`Ctrl+Shift+E`) quando a partida estiver pronta.

### Um capitulo inteiro, não uma partida

Um documento pode conter o livro todo. O programa corta em partidas sozinho no
início de cada bloco `[Tag "..."]` precedido de linha em branco; em texto que
ainda não tem cabeçalho, uma linha `=== Partida 2 ===` faz o mesmo serviço.

A lista da esquerda aparece a partir da segunda partida: título tirado dos
cabeçalhos (`13. Smyslov - Rudakovsky, Moscou 1945`), número de lances, alertas
e a marca de **concluida**. Clicar leva o cursor ate la; `Ctrl+Shift+P` e
`Ctrl+Shift+O` andam entre partidas e `Ctrl+Shift+D` marca a atual como pronta.

O tabuleiro, o preview e o painel de alertas seguem sempre a partida que contem
o cursor. Cada uma tem a **sua** posição inicial: um exercício que parte de um
diagrama só precisa do `[FEN]`, e o botão *Posição inicial* grava no cabeçalho
a posição que estiver no tabuleiro, com `[SetUp "1"]` junto. Marcadores de
diagrama do livro (`[D]`, `(diagrama)`) viram o comentário padrão `{[#]}`.

`Ctrl+H` abre os cabeçalhos da partida sob o cursor. O que se repete no livro
inteiro -- evento, local, data, rodada, comentarista -- pode ser guardado como
**template do livro** e reaproveitado nas partidas seguintes com um clique.

Para exportar PGN ha três caminhos: **esta partida** (`Ctrl+Shift+E`), **o livro
num arquivo so** ou **uma partida por arquivo** (`01_Smyslov-Rudakovsky.pgn`,
`02_...`). Nos três, cada partida passa pela conferência de round-trip antes de
ser gravada, é o relatório diz quais não conferiram. Os três também perguntam antes de
gravar quando há lance lido sem certeza (o amarelo do editor): corrigido abaixo do limiar,
ou deduzido pelos lances seguintes. O aviso diz quais são e em que partida, e o arquivo sai
igual. O `exportar` da linha de comando diz o mesmo no resumo, e no `--json` o número vem em
`leituras_por_conferir`.

Ha ainda duas saídas que não são PGN. O **`.json` estrutural** é a única que não
perde nada: guarda o trecho de origem no texto bruto, a confiança de cada lance e
o que o programa leu antes de corrigir -- é dissó que precisa quem for conferir o
trabalho com outro programa. Todo lance lido sem certeza (o amarelo) traz
`"uncertain_reading": true`. O **`.txt` normalizado** é o oposto: so número e
lance, sem chave nem parentese, para passar o olho ao lado da página impressa.

Digitar num capitulo grande não trava: só a partida que está sendo editada e
reanalisada, é isso acontece fora da thread da interface. Abrir um livro de 64
partidas custa cerca de meio segundo, uma vez; cada tecla depois disso custa uma
partida.

O texto bruto é a fonte da verdade; o PGN é uma saída derivada. Por isso *Salvar projeto*
e *Exportar PGN* são ações diferentes.

### Marcar a estrutura sem digitar chaves

| Gesto | Atalho | O que faz |
|---|---|---|
| Envolver em comentário | `Ctrl+K` | a seleção vira `{...}` |
| Envolver em variante | `Ctrl+9` | a seleção vira `(...)` **já com o número de lance certo**, é o lance seguinte da linha principal recupera o dele |
| Desenvolver | `Ctrl+Shift+K` | tira o `{}` ou `()` em volta do cursor |
| Paragrafo vira comentário | `Ctrl+Shift+C` | pega a prosa solta sob o cursor é a envolve em chaves |
| Colar comentário antes do lance | `Ctrl+Alt+A` | a área de transferência vira `{...}` antes do lance escolhido |
| Colar comentário depois do lance | `Ctrl+Alt+D` | a área de transferência vira `{...}` depois do lance escolhido |
| Renumerar documento | `Ctrl+R` | recalcula todos os números a partir do tabuleiro |
| Promover variante | `Ctrl+Shift+Up` | a variante vira linha principal e vice-versa |
| Conferir delimitadores | `Ctrl+Shift+B` | lista `{` e `(` sem fechamento |

Digitar `{` ou `(` com texto selecionado também envolve a seleção; sem seleção, o
delimitador já entra fechado. Cada gesto é **um único Ctrl+Z**.

O lance que recebe o comentário é o que está selecionado na **árvore do PGN**,
sob o editor — o botão direito nela oferece os dois lados com o nome do lance no
menu, e há dois botões na barra dela. É o caminho do fluxo de livro: escolhe-se o
lance na árvore, copia-se o parágrafo do PDF ao lado e ele entra do lado certo,
numa linha só, sem digitar chave nenhuma. Se o lance já tem comentário depois
dele, a prosa nova é juntada ao que estava lá.

### Copiar trechos

O menu **Copiar** e o botão direito sobre a árvore de lances oferecem: esta linha entre
parênteses, daqui ate o fim, sem comentários, a FEN da posição, a linha principal, ou
um PGN completo com `[FEN]`/`[SetUp]` a partir da posição atual.

### Nada e corrigido em segredo

O painel de alertas na parte de baixo mostra tudo que o parser fez com o texto:

| Marca no editor | Significado |
|---|---|
| azul | lance entendido sem nenhuma dúvida |
| verde sublinhado | corrigido com alta confiança (ex.: `Cf3` -> `Nf3`, `4Jf3` -> `Nf3`) |
| amarelo pontilhado | corrigido **em caráter provisorio**, ou deduzido pelos lances seguintes em vez do que está escrito (o livro diz `Bc4`, a partida leva `Bb5`) -- precisa de conferência |
| vermelho ondulado | não reconhecido; nenhum lance foi aplicado |

Cada alerta tem quatro ações: **Aceitar correção** (grava no texto bruto), **Virar comentário**,
**Aprender** (guarda a correção no dicionário do projeto) e **Ignorar**.
`F8` percorre os alertas, `F4` aceita o selecionado, `F9` mostra/oculta o painel.

Na fila de revisão fica pendente só o que o programa recusou (vermelho) ou leu sem certeza
(amarelo). O lance recusado por causa de uma recusa anterior aparece como **Aguardando**:
ele costuma se resolver quando a primeira é corrigida, e entra como pendente se não se resolver.

A coluna **Proposta** traz o lance que o alerta sugere, quando há um. **Aceitar idênticos** grava
essa proposta no texto; **Dispensar** tira da fila só os itens selecionados e não mexe no texto.
Para desfazer, escolha o estado **Dispensado**, selecione os itens e use **Devolver à fila**.
Os filtros ficam como você deixou até abrir outro projeto.

O lance amarelo fica pendente com o motivo **Leitura incerta**, que serve de filtro,
e o alerta dele é aviso, mesmo quando a leitura saiu dos lances seguintes.
Aceitar o item grava a leitura do programa no texto (`Bc4` vira `Bb5`), e o amarelo some.
O lance em descritiva lido sem certeza entra do mesmo jeito, e aceitar grava descritiva
(`P4C` vira `P4CR`).

Prosa nunca e alterada: `chances`, `Cada`, `Chega` e `mate` continuam exatamente como você
escreveu. A troca de letra de peça so acontece sobre um token com cara de lance **e** so se o
resultado for legal na posição.

O programa também descobre sozinho em que idioma o livro está escrito. Achando um `Cf3`
ou um `Dc7` -- letras que não existem na notação inglesa -- ele passa a ler `Rh1` como
**Rei**, e não como Torre. Num final de torre as duas leituras costumam ser legais na
mesma posição, e escolher errado estraga a partida inteira dali para frente. Num PGN
inglês importado nada disso acontece: sem a prova, `Re1` continua sendo a torre.

Também é possível misturar lances algébricos com notação descritiva antiga nos
comentários e variantes. Em português, exemplos como `P4R`, `PXP`, `C3BD`,
`B5CR` e `D2D` são resolvidos pela posição do tabuleiro; abreviações como
`PXP` priorizam a captura da peça recém-movida quando essa leitura é legal.
Em inglês são aceitas formas como `P-K4` e `N-KB3`. O texto descritivo precisa
manter a letra da peça em maiúscula, para `d4` algébrico continuar sendo um
lance de peão. Quando a posição permite mais de uma leitura, as alternativas
permanecem como pendência de revisão.
Aceitar um lance lido de descritiva grava descritiva, no idioma do lance, e não o SAN: `P4C`
com os dois peões podendo ir vira `P4CR`, `CXP` vira `CXPB`, e o `!` e o `+` do livro ficam.
O lance que a descritiva já diz com certeza continua como está; aceitar só registra a decisão.

### O dicionário aprende com você

`Ctrl+Shift+I` abre o dicionário de OCR. Ele tem três camadas, na ordem em que são
consultadas: **embutido** (o que é verdade em qualquer digitalização), **meu**
(o ruído do seu scanner, que vale para todos os seus livros) e **deste projeto**
(a leitura errada de uma fonte específica, que não deve contaminar os outros).
A camada mais específica vence.

Cada regra tem **escopo**: o token inteiro (`Bh5` -> `Bb5`), o início do lance
(`4J` -> `N`, e `4Jf3` vira `Nf3`) ou qualquer trecho. O último é o mais perigoso,
e por isso a tabela mostra a coluna **Alcance** -- quantos lances do texto aberto
agora cada regra pega, antes de você grava-la.

Você não precisa abrir esse dialogo para o programa aprender: **na terceira vez**
que você aceitar a mesma correção a mao, ele oferece grava-la. Uma vez é acaso,
duas é coincidência, três é o scanner fazendo sempre a mesma coisa.

Cada regra também tem **idioma** (a coluna **Idioma**), porque o mesmo `Rc7` é Rei em
português e Torre em inglês. A regra aprendida de um alerta vale no idioma em que o lance
foi lido: num projeto com o texto em português e a partida em inglês, a correção de um
lance da partida vale na notação inglesa, e a de uma variante, na portuguesa. A regra
digitada no diálogo vale nos idiomas do projeto: o do texto e o da linha principal.

### O PDF do livro ao lado do editor

`F11` mostra o painel de PDF: a página em cima, o texto extraido dela embaixo.
Selecione o trecho e mande para o cursor com `Ctrl+Enter`; o botao *Próxima
página e anexar* percorre um capitulo sem sair do teclado. A página em que você
parou fica guardada no projeto.

Página escaneada não tem texto para extrair. Nela o painel lê a imagem sozinho, com o
OCR do Windows (extra `text-ocr`), e o texto lido aparece no mesmo lugar -- o resto do
fluxo não muda. *Ler texto (OCR)* relê uma página.

Para um capítulo escaneado inteiro, *Ler intervalo (OCR)* lê as páginas de `de` até
`até` e manda tudo ao cursor, com `{ PDF livro.pdf - página N }` antes de cada página (clique de novo
para cancelar). Em livro misto, a página que tem texto usa o texto e só a escaneada passa
pelo OCR. O *Reconhecer PDF inteiro* faz o mesmo nas páginas sem texto.

### Idioma do texto

A caixa **Idioma do texto**, no alto do editor, diz em que notação o livro está:
português (`Cf3`, `P4R`, `C3BR`), inglês (`Nf3`, `P-K4`, `N-KB3`), espanhol (`Cf3`,
`P4R`, `C3AR`, `A5C`), alemão, francês ou italiano -- algébrica e descritiva. A escolha
vale para o documento e fica gravada no projeto. Quando o texto colado parece estar em
outro idioma, aparece ao lado o botão *Parece Espanhol — usar*; o programa nunca troca
sozinho.

Ao lado, **Idioma da linha principal** separa a partida dos comentários e variantes. O
caso típico: a partida colada de um PGN em inglês (`Nf3`, `Rf1`) num livro em
descritiva portuguesa. Os `C3BR` dos comentários provam que o texto é português, e sem
essa caixa o `Rf1` da partida era lido como Rei. Com *Inglês* na linha principal, `R` é
Torre na partida e Rei nas variantes. *Igual ao texto* (o padrão) lê tudo no idioma do
texto. A escolha também fica gravada no projeto.

### Só o que foi mexido

`F12` liga a **dupla visao**: o realce apaga tudo que o programa apenas confirmou
e deixa acesó o que ele corrigiu, aplicou em caráter provisorio ou não entendeu.
Numa partida de 80 lances com três correções, são as três que saltam -- que é a
única revisão que vale a pena fazer. A barra de status mostra a conta separada.

### O motor desconfia por você

`Ctrl+E` manda o motor conferir a linha principal **e as variantes** da partida sob o
cursor (as variantes podem ser desligadas nas Preferências). Ele não está
ali para analisar a partida -- está para **desconfiar do OCR**. Um lance mal lido também
é um lance legal, e por isso passa por todas as outras verificações; o que o entrega é a
avaliação despencar sem o livro ter marcado com `?`. Se fosse erro do mestre, o livro
teria comentado.

Quando existe um lance legal a um caractere do que foi lido, e so ele não perde material,
o alerta já vem com o conserto pronto para gravar. Havendo mais de um, o alerta lista e
**não aplica**.

Numa combinação o livro mostra o erro do perdedor sem `?` e segue com a punição. Quando
a resposta do próprio livro aproveita a queda, o alerta vira informação: é erro do
jogador, não de leitura. E quando um lance em descritiva ficou ambíguo (`N-B3` com os dois
cavalos podendo ir), o motor diz qual das leituras é a única que não perde material.

O motor é opcional: sem Stockfish instalado o programa segue inteiro. Ele e procurado no
caminho que você apontar em *Revisão - Motor de xadrez...*, na variavel
`PGN_LIVE_EDITOR_ENGINE`, na pasta `engine/` que acompanha o programa (basta pôr o
`stockfish*.exe` ali dentro) ou no `PATH`.

### O tabuleiro

Coordenadas, inversao (`Ctrl+F`), arrastar-e-soltar com peça fantasma e
clique-clique -- os dois funcionam. Ao promover, o programa **pergunta** qual
peça; soltar com `Shift` promove a dama direto.

O botao *Setas* liga o modo anotação: arrastar com o botao direito desenha uma
seta, clicar marca a casa, e `Alt`, `Ctrl` e `Shift` trocam a cor. Sai como
`[%cal]` e `[%csl]` no comentário do lance -- o formato que todo programa de
xadrez le. O contrario também vale, e é a metade mais útil: **o que o livro
desenhou aparece no tabuleiro**.

### Preferencias

`Ctrl+,` guarda o que vale para todos os trabalhos: idioma da notação, tema
(escuro ou claro), fonte do editor, caminho do motor e auto-fechamento de
delimitadores. O tamanho da janela e a divisão dos paineis voltam como estavam.

Cabeçalho, dicionário do projeto e PDF pertencem ao **livro**, não ao programa:
ficam no `.plez`.

### Diagnóstico

*Ajuda - Salvar diagnóstico* grava versão, sistema, métricas de tempo e o que está
disponível das peças opcionais (motor de xadrez, OCR de texto), nunca o texto do
documento. Sem abrir a janela:

```powershell
uv run pgn-live-editor --diagnostico diagnostico.txt
"PGN Live Editor.exe" --diagnostico diagnostico.txt
```

### Segurança do trabalho

- **Autosave** a cada 30 s ou a cada 200 caracteres digitados.
- **Recuperação de sessão**: se o programa fechar sem salvar, ao reabrir ele oferece o texto de volta.
- **Conferência na exportação**: todo PGN gerado e relido pelo `python-chess` e comparado
  com a análise antes de ser gravado. Divergencia gera aviso, nunca um arquivo silenciosamente errado.

### Busca e exportação para leitura

`Ctrl+Shift+F` busca texto bruto, uma sequência SAN ou uma posição FEN. Ao abrir um
resultado, o editor seleciona exatamente o trecho correspondente. O menu *Arquivo*
também exporta uma página HTML navegável, mantendo comentários, variantes e NAGs.
O relatório de qualidade pode ser exibido na tela ou salvo em `.txt` para arquivar
as pendências de uma revisão.

### Atalhos

| Atalho | Acao |
|---|---|
| `Ctrl+N` / `Ctrl+O` / `Ctrl+S` | novo / abrir / salvar projeto |
| `Ctrl+I` | importar PGN ou texto |
| `Ctrl+Shift+V` | limpar texto colado do PDF |
| `Ctrl+K` / `Ctrl+9` | envolver em comentário / variante |
| `Ctrl+Shift+K` / `Ctrl+Shift+C` | desenvolver / paragrafo vira comentário |
| `Ctrl+R` | renumerar o documento inteiro |
| `Ctrl+Shift+E` | exportar esta partida |
| `Ctrl+Shift+P` / `Ctrl+Shift+O` | próxima / anterior partida do livro |
| `Ctrl+H` | cabeçalhos da partida |
| `Ctrl+Shift+H` | ensinar o padrão de cabeçalho do livro pela seleção |
| `Ctrl+Shift+D` | marcar a partida como concluida |
| `Ctrl+Left` / `Ctrl+Right` | lance anterior / próximo |
| `Ctrl+F` | inverter tabuleiro |
| `F8` / `Shift+F8` | próximo / anterior alerta |
| `F4` | aceitar a correção do alerta selecionado |
| `Ctrl+E` | conferir a partida com o motor |
| `Ctrl+Shift+I` | dicionário de OCR |
| `Ctrl+,` | preferencias |
| `Ctrl+Space` | listar os lances legais neste ponto |
| `Ctrl+D` | paleta de símbolos |
| `Ctrl+Home` / `Ctrl+End` | primeiro / último lance |
| `Ctrl+Shift+Up` / `Ctrl+Shift+Down` | promover variante / rebaixar a linha principal |
| `Alt+Up` / `Alt+Down` | subir / descer a variante entre as irmas |
| `Ctrl+Shift+A` | reancorar a variante no lance sob o cursor |
| `F11` / `F12` | painel de PDF / dupla visao |
| `F9` / `F10` | mostrar/ocultar o painel de alertas / a lista de partidas |
| `Ctrl+Z` | desfazer (funciona também em *Join Lines* e *Inserir Headers*) |

## Desenvolvimento

Executar os testes:

```powershell
uv run pytest
```

Use o `pytest`: é o único runner suportado. O `conftest.py` purga as janelas
de cada teste de interface, e sem isso a suíte pode morrer com corrupção de
heap. Todo arquivo de teste importa `tests/_isolation.py`, que desvia o
diretório de dados para uma pasta temporária, então nenhum runner toca as suas
preferências, o dicionário global ou os recentes.

### Ferramentas de qualidade

Quatro medidas que a suíte sozinha não dá, em `tools/quality/` (R-004 do
[roadmap v3](docs/ROADMAP_V3.md)):

```powershell
# CRAP por função: complexidade que nenhum teste cobre
uv run coverage run -m pytest -q
uv run coverage json -o coverage.json
uv run python tools/quality/crapper.py coverage.json pgn_live_editor/core --threshold 10

# Funções duplicadas (nota >= 0,8 em tokens normalizados)
uv run python tools/quality/dryer.py pgn_live_editor

# Mutação: regras que nenhum teste segura (roda numa cópia, nunca no projeto)
uv run python tools/quality/mutator.py pgn_live_editor/core/candidates.py --tests tests/test_regressions.py tests/test_historic_guards.py

# Achado CONF da auditoria -> teste que o prova (hoje 78 de 79)
uv run python tools/quality/conf_tests.py . --allowlist tools/quality/conf_allowlist.txt
```

Três medidas são **portão** do CI, no job `test` (R-908, R-909 e a definição de
pronto v3):

* **CRAP**: nenhuma função de `pgn_live_editor/core/` com CRAP >= 10;
* **duplicação**: nenhum par de funções do pacote com nota >= 0,8;
* **achado → teste**: todo achado CONF da auditoria tem o teste que o prova.

Cada um lê as exceções de uma lista em `tools/quality/`, onde a justificativa é
obrigatória: entrada ali é dívida registrada, e uma lista ilegível reprova com
código 2 em vez de passar calada. Entrada que ficou velha também reprova, dizendo
a linha a tirar: sem isso a lista só cresce. Os portões ficam no job `test` de
propósito — o job `quality` é `continue-on-error`, e um portão que não reprova
não é portão.

A **mutação** também é portão, mas no workflow `Mutacao`, de madrugada: são 7
módulos × 40 mutantes, e cada mutante roda um subconjunto da suíte, então por
push custaria mais do que mede. O `mutator` reprova abaixo de 80 % com
`--min-score 0.8 --fail`; sem o `--fail` ele só relata, como sempre fez. Com
`--importers`, o mutante que escapa da lista de `--tests` ainda enfrenta os
outros testes que importam o módulo.

Os orçamentos de desempenho ficam no `quality`, que é `continue-on-error`: não
bloqueiam, e o CI publica os relatórios como artefato. As metas estão na SPEC
v3, §9.

### Intermitência

A Definição de pronto pede a suíte **verde 20 vezes seguidas** em Linux e
Windows. Uma passada verde não prova isso: o programa tem thread de trabalho,
temporizador, trava de recuperação e gravação em disco, e defeito nesses
lugares aparece em uma execução de cada vinte.

```powershell
uv run python tools/ci/suite_repeat.py            # 20 vezes
uv run python tools/ci/suite_repeat.py --runs 3   # para experimentar
```

Sai com código 1 se qualquer execução reprovar, e o relatório separa
"reprovou sempre" (defeito comum) de "reprovou em algumas" (a intermitência que
a ferramenta existe para pegar). Ele **não** mede ordem de teste — as execuções
seguem a ordem determinística do pytest.

No CI é o workflow `Intermitencia`, nos dois sistemas, sob pedido
(`workflow_dispatch`, com o número de execuções na mão) e uma vez por semana.
Fica fora do `ci.yml` porque custa ~30 min por sistema, e por push isso custaria
mais do que mede.

### Corpus de regressao

`tests/corpus/` guarda páginas de livro em texto bruto com o PGN que cada uma **tem** que
produzir. E o único teste que roda o programa na direção em que ele e usado de verdade --
texto colado entra, PGN sai -- e por isso é o que mede a coisa que interessa: nenhum lance
perdido em silêncio.

Para acrescentar uma página bastam dois arquivos, `nome.txt` e `nome.expected.pgn`; o
runner acha sozinho. Os detalhes estao em [tests/corpus/README.md](tests/corpus/README.md).

Vale o aviso: no primeiro dia em que rodou, o corpus achou cinco defeitos que 225 testes
verdes não achavam -- entre eles, comentário de mais de uma linha sendo lido como chave
aberta, e `R` de Rei sendo lido como Torre. Uma página que quebra hoje vale mais que dez
que passam.

Lint, formatação, tipos e cobertura -- os mesmos quatro que o CI roda:

```powershell
uv run ruff check pgn_live_editor tests
uv run ruff format --check pgn_live_editor tests
uv run mypy
uv run coverage run -m pytest -q; uv run coverage report
```

O `mypy` roda em modo gradual: `core/` é obrigatório e está limpo, `ui/` e
`services/` ficam para depois. A cobertura tem piso de 80 % em `core/` e esta
em 93 %.

## Executável do Windows

Quem for usar o programa não precisa instalar Python:

```powershell
uv sync --extra package
uv run pyinstaller packaging/pgn-live-editor.spec --noconfirm
```

O resultado sai em `dist/PGN Live Editor/` -- a pasta inteira é o programa.
Detalhes em [packaging/README.md](packaging/README.md).
