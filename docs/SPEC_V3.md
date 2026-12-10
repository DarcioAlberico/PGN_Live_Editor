# Especificação v3 — PGN Live Editor

> Data: 2026-11-09. Complementa a [SPEC.md](SPEC.md) (v1.0 e v1.1, §0–§7) — o que
> está lá continua valendo; esta especificação acrescenta os **contratos** que a
> [AUDITORIA_2026-11.md](AUDITORIA_2026-11.md) mostrou faltar, e é a referência
> técnica do [ROADMAP_V3.md](ROADMAP_V3.md).
>
> Convenção: **DEVE** = obrigatório e testado; **NÃO DEVE** = proibido e testado;
> **PODE** = permitido. Cada contrato termina com os testes que o fixam.

## 0. Princípios que viram regra

| Princípio (ub-mode) | Regra neste projeto |
|---|---|
| Uma decisão vive num lugar | Um scanner de delimitadores (§5.1), uma extensão de lance (§5.2), uma política de revisão (§6.4), um gravador durável (§2.1), um host de worker (§4.3), um reset de sessão (§10.1). |
| Checar os dados onde entram; dentro, confiar | Arquivos, resultados de worker e saída de subprocesso são **fronteiras** (§2.2, §4.1). Lá dentro, só tipos já validados. |
| Tornar o estado ilegal impossível | `ReviewAction` enum, `RecognitionRecord` frozen, `Variation`, `MoveExtent`, `DocumentRevision` (§4–§6). |
| Idempotência | Normalizar duas vezes = uma vez; salvar duas vezes = um arquivo igual; recuperar depois de crash no meio = mesmo estado (§2, §5.6). |
| Um escritor para estado compartilhado | Só a thread da UI muda o documento e o projeto; workers devolvem valores imutáveis carimbados (§4). |
| Corrigir a causa | `except` que só esconde é proibido (§3.2). |

### 0.1 Glossário

| Termo | Definição |
|---|---|
| **Texto bruto** | O conteúdo do editor. Fonte da verdade (SPEC 7.9). |
| **Revisão** (`DocumentRevision`) | `(generation, text_hash, config_hash)` de um instante do documento. |
| **Configuração de reconhecimento** | Idioma, notação, dicionário efetivo (três camadas), tokens ignorados, FEN inicial. Entra no `config_hash`. |
| **Span** | Par `[start, end)` em caracteres do texto bruto, válido **apenas** na revisão em que foi calculado. |
| **Extensão de lance** (`MoveExtent`) | Spans do número, da SAN, do fim dos NAGs e do comentário próprio de um lance. |
| **Registro de reconhecimento** | Decisão sobre um token: proposta, ação humana, origem. Sobrevive a reanálises (§6). |
| **Sessão** | Tudo que pertence a um projeto aberto: projeto, dicionário, ignorados, PDF, caches de OCR, achados do motor, workers, recuperação. |
| **Citação** | Trecho de prosa que menciona lances de outra linha ou partida (`Compare 1. d4 d5…`). |
| **Proveniência** | De onde veio cada parte de um dado reconhecido (texto do PDF, símbolo, padrão, modelo, inferência). |
| **Órfão** | Registro antigo que a reconciliação não conseguiu alinhar a nenhum token novo. É mostrado, nunca descartado em silêncio. |

---

## 1. Arquitetura de destino (delta sobre SPEC §1)

```
pgn_live_editor/
  core/                      puro, sem Qt, sem I/O
    delimiters.py            §5.1  scanner único
    tree_walk.py             §R-604 caminhada única da árvore
    side_to_move.py          §6.5  vocabulário compartilhado
    revision.py              §4.1  DocumentRevision, SpanRef
    review/                  §6    RecognitionRecord, ReviewAction, política, reconciliação
  services/
    durable_io.py            §2.1  gravação durável
    schemas.py               §2.2  carregadores com esquema
    worker_host.py           §4.3  host de worker comum
    logging_setup.py         §3.1  excepthook + log
  ui/
    controllers/             §10.2 session, review, book, pdf_diagram, edit, view, engine, report
    main_window.py           só composição
  __main__.py                §4.4  despacho de subcomandos (--worker, --diagnostico)
```

Regra de dependência: `ui → services → core`; `core` não importa nada de `services`
nem de `ui`; `chess_diagram_ocr` só é importado por `services/diagram_ocr*.py`.
Um teste de arquitetura (`tests/test_architecture.py`) confere os imports.

---

## 2. Persistência

### 2.1 Gravação durável (`services/durable_io.py`) — R-101

```python
def write_durable(path: Path, data: bytes, *, backups: int = 2) -> None: ...
def write_durable_text(path: Path, text: str, *, backups: int = 2) -> None: ...  # UTF-8, newline="\n"
```

Algoritmo, nesta ordem:

1. Gravar em `path.with_name(f".{path.name}.{uuid4().hex}.tmp")` (mesmo diretório,
   mesmo volume), `flush()`, `os.fsync()`.
2. Se `path` existe: **copiar** `path` → `path.bak.new` e `fsync`. Só o
   conteúdo: o `.bak.new` **NÃO DEVE** herdar o modo do arquivo de origem — um
   `.plez` somente-leitura deixava um `.bak.new` somente-leitura, que nenhuma
   gravação seguinte conseguia sobrescrever nem apagar, e o projeto ficava
   insalvável para sempre. Um `.bak.new` deixado por uma gravação interrompida é
   apagado aqui: ele é área de estágio, não backup prometido, e **NÃO DEVE**
   impedir a gravação nem entrar na rotação do passo 4.
3. `os.replace(tmp, path)`, com até 5 tentativas espaçadas de 100 ms em
   `PermissionError` (antivírus, indexador, OneDrive).
4. Só então rotacionar: `.bak.(n-1)` → `.bak.n` … `.bak.new` → `.bak`.
5. Em qualquer falha: apagar `tmp` e `.bak.new`; `path` e os `.bak` existentes
   **NÃO DEVEM** ter mudado; levantar `DurableWriteError(OSError)` com o caminho e
   a causa. A limpeza **NÃO DEVE** levantar: o erro dela tomaria o lugar do erro
   que a trouxe, e o chamador perderia o `DurableWriteError` com o caminho.

Usuários obrigatórios: projeto, export PGN/JSON/TXT/HTML, dicionário global,
`engine.json`, preferências, snapshot de recuperação, recentes.

**Testes:** rename final falhando (monkeypatch) → original intacto, `.bak` intactos,
nenhum `.tmp`; destino aberto por outro processo no Windows → `DurableWriteError`
sem rotação; dois saves seguidos idênticos → bytes idênticos (idempotência);
crash simulado entre os passos 2 e 3 → reabrir encontra a versão anterior inteira.

### 2.2 Carregadores com esquema (`services/schemas.py`) — R-103

- Cada arquivo lido tem um esquema declarativo: `campo → (tipo, coerção, padrão)`.
- Leitura **campo a campo**: um campo inválido volta ao padrão *dele* e gera um
  `LoadWarning(campo, valor, motivo)`; os outros campos sobrevivem.
- Só três coisas impedem abrir um `.plez`: não ser ZIP, faltar `raw.txt` (a fonte
  da verdade) e `version` maior que a desta versão → `ProjectFormatError(ValueError)`.
  `meta.json`/`state.json`/`headers.json` cuja raiz não é objeto **não** impedem: o
  projeto abre com o texto, os padrões e um `LoadWarning` (decisão de 2026-11-10 —
  recusar o arquivo esconderia o texto do usuário por causa de um dado secundário).
  **Nenhum** outro tipo de exceção atravessa a fronteira de carga.
- Migrações explícitas por `version`: `migrate_1_to_2(payload) -> payload`, puras e
  testadas com um arquivo fixo de cada versão em `tests/fixtures/plez/`.
- Avisos de carga aparecem na barra de status e no log; nunca bloqueiam a abertura.
- **Original fixo.** Um `.plez` que abriu com `LoadWarning` tem no disco dados que
  o programa não leu, e é a única cópia completa deles. A primeira gravação sobre
  **aquele mesmo caminho** copia o arquivo como está para
  `<nome>.plez.original` antes de escrever: fora da rotação de `.bak` (que só
  guarda `MAX_PROJECT_BACKUPS = 3` versões, e na quarta gravação empurraria o
  original para fora da cadeia), fora do `*.plez` dos diálogos de abrir, e nunca
  sobrescrito — nem por outra sessão, nem pelas gravações seguintes. "Salvar
  como" noutro caminho não guarda nada, porque não sobrescreve o original.
  Não dá para copiar → `DurableWriteError` e **nada é gravado**: o trabalho
  continua no editor e no snapshot de recuperação, o original não teria volta.
  Quem avisa é o diálogo de avisos de carga, que já nomeia o arquivo.

**Testes:** paramétrico — cada campo de `.plez/meta.json`, `state.json`,
`preferences.json`, `engine.json`, dicionário e snapshot trocado por `null`, `[]`,
`"x"`, `5`, `{}` → nenhum `TypeError/AttributeError/KeyError` escapa; os demais
campos mantêm o valor.

### 2.3 Recuperação de sessão v2 — R-102

```json
{
  "format": "pgn-live-editor/recovery", "version": 2,
  "instance": "<uuid4>", "pid": 1234, "saved_at": "2026-11-09T12:00:00Z",
  "origin_path": "C:/…/livro.plez" | null,
  "partial_source": "C:/…/livro.plez" | "",
  "project": { …payload completo, igual ao .plez… },
  "editor": { "cursor": 812, "active_segment": 3 }
}
```

- Um arquivo por instância: `recovery/<instance>.json`, com `recovery/<instance>.lock`
  mantido aberto enquanto a instância vive.
- Na abertura, só são oferecidos snapshots **sem** lock vivo (instância morta).
- Restaurar: se `origin_path` existe, carregar a origem, comparar e sobrepor o
  `project` do snapshot (o snapshot vence campo a campo); o projeto fica *sujo*.
  Se não existe, abrir como "Sem título" com o payload completo.
- Fechar normalmente apaga **só** o snapshot da própria instância.
- O snapshot carrega o `partial_source` da sessão (§2.2): um projeto que abriu
  com `LoadWarning`, caiu e foi recuperado **DEVE** continuar devendo o original
  fixo, senão a primeira gravação depois de recuperar apaga o que o programa não
  leu. A dívida vale só quando o arquivo que a gravação vai sobrescrever é
  aquele mesmo caminho. Snapshot de uma versão anterior não tem o campo e
  recupera sem a dívida; o `session.json` de formato 1 não precisa dele, porque
  restaurar carrega a origem e é o carregador quem arma o campo.

**Testes:** crash → recuperar → salvar preserva cabeçalhos, dicionário, partidas
concluídas, registros de diagrama e decisões; duas instâncias → a segunda não vê
nem apaga o snapshot da primeira enquanto esta vive.

---

## 3. Erros e observabilidade

### 3.1 Excepthook e log — R-005

- `__main__.main()` instala, antes de criar a `QApplication`:
  `sys.excepthook`, `threading.excepthook` e um `logging` com
  `RotatingFileHandler(app_data_dir()/"logs"/"pgn-live-editor.log", 1 MB × 5)`.
- O hook: registra o traceback; tenta gravar o snapshot de recuperação (§2.3);
  mostra um diálogo não modal "Ocorreu um erro — o trabalho foi guardado", com
  botão "Abrir pasta de logs"; **NÃO DEVE** encerrar o processo.
- `--diagnostico` **não** inclui o log, só o caminho dele: a mensagem de uma
  exceção pode carregar texto do documento, e o diagnóstico é feito para ser
  enviado a terceiros (decisão de 2026-11-09, ao implementar a R-005).

### 3.2 Política de exceções

| Situação | Obrigatório |
|---|---|
| Fronteira de I/O (arquivo, subprocesso, motor, rede) | Capturar a família específica; converter para um erro do domínio com mensagem para o usuário; registrar no log. |
| Dentro de `core/` | Não capturar nada que não saiba tratar. Entrada inválida vira `Issue`, não exceção. |
| Slot Qt / callback de worker | O `WorkerHost` (§4.3) captura, registra e entrega `WorkerFailed`; o slot nunca vê exceção crua. |
| `except Exception:` | Só com `logger.exception(...)` **e** um efeito visível (mensagem, alerta, status). `pass` ou `return None` sozinhos **NÃO DEVEM** existir — um teste de lint (`ruff` `BLE001` + `S110`) aplica. |

### 3.3 Métricas — R-404

- Medições acumuladas em memória (`deque(maxlen=10_000)`), gravadas em **append**
  por uma thread de fundo a cada 10 s e no fechamento.
- Rotação por tamanho (512 KB × 3). Nenhuma leitura do arquivo no caminho de gravação.
- Falha de métrica **NÃO DEVE** afetar a operação medida: o `finally` de `measure()`
  não levanta.

---

## 4. Concorrência e estado obsoleto

### 4.1 `DocumentRevision` — R-301

```python
@dataclass(frozen=True)
class DocumentRevision:
    generation: int        # incrementa a cada edição, configure(), parse_now()
    text_hash: str         # blake2b(raw_text)[:16]
    config_hash: str       # blake2b(json canônico da configuração de reconhecimento)[:16]
```

- Todo pedido a um worker leva a revisão de origem; todo resultado volta com ela.
- O receptor (sempre na thread da UI) aplica **somente** se
  `result.revision == current_revision()`. Caso contrário descarta e, se ainda
  for útil, pede de novo.
- `parse_now()` síncrono também incrementa `generation` — o resultado assíncrono
  anterior fica automaticamente obsoleto.

### 4.2 `SpanRef` — R-302

```python
@dataclass(frozen=True)
class SpanRef:
    revision: DocumentRevision
    start: int
    end: int
    expected: str          # texto bruto naquele span, na revisão de origem
```

Antes de qualquer edição a partir de um alerta, registro ou nó da árvore:

1. Se `ref.revision == current` → aplicar.
2. Senão, se `text[start:end] == expected` → aplicar (o trecho não mudou).
3. Senão, reanalisar e relocalizar pelo `RecognitionRecord` (§6.2).
4. Se não relocalizar, **não** editar; mostrar "o trecho mudou desde a análise".

### 4.3 `WorkerHost` — R-303

Contrato único para parse, motor, OCR de diagrama, OCR do PDF inteiro e OCR de página:

- Uma thread por host, criada sob demanda; um pedido em execução, **no máximo um**
  na fila (o novo substitui o que esperava).
- `cancel()`: marca o token de cancelamento; se o trabalho é subprocesso, `terminate()`
  e, após 2 s, `kill()`. O resultado de um pedido cancelado nunca é emitido.
- `busy` é derivado: há um pedido corrente (`_current is not None`); só o resultado do pedido
  **corrente** o zera.
- `shutdown(timeout)`: cancela, espera; se a thread não terminou, ela é **mantida**
  (referência guardada até `aboutToQuit`) — `deleteLater` numa thread viva
  **NÃO DEVE** acontecer.
- Exceções do trabalho viram `WorkerFailed(request_id, revision, message, traceback)`.

**Testes:** fechar a janela no meio de cada tipo de trabalho, 50 vezes → sem crash;
4 pedidos de varredura em sequência rápida → 1 executado + 1 no máximo na fila;
exceção injetada no trabalho → `WorkerFailed`, host continua aceitando pedidos.

### 4.4 Subprocessos e build congelado — R-304

- `python -m pgn_live_editor --worker diagram-ocr|full-pdf <args>` e, no exe,
  `"PGN Live Editor.exe" --worker …` despacham **antes** de qualquer import de Qt.
- Comando do filho: `[sys.executable, "--worker", …]` quando `sys.frozen`, senão
  `[sys.executable, "-m", "pgn_live_editor", "--worker", …]`.
- Comunicação por arquivo de resultado (JSONL, §R-109) ou `stdout` **lido** por thread
  própria; `stderr` mantido (últimos 4 KB) e incluído em `WorkerFailed.message`.
- No Windows, `creationflags=CREATE_NO_WINDOW`.

---

## 5. Núcleo de reconhecimento (delta sobre SPEC §2)

### 5.1 Scanner de delimitadores único (`core/delimiters.py`) — R-201

```python
@dataclass(frozen=True)
class Region:
    kind: Literal["comment", "variation", "command", "header"]
    start: int; end: int          # end exclusivo; end == len(text) se não fechado
    closed: bool
    depth: int

def scan(text: str) -> DelimiterIndex: ...
class DelimiterIndex:
    def region_at(self, pos: int) -> Region | None
    def enclosing(self, pos: int, kind: str) -> Region | None
    def scope_end(self, pos: int) -> int
    def unbalanced(self) -> list[Region]
```

- As regras de comentário são **as de `COMMENT_RE`/`comment_span_end`** (inclusive
  comentário multilinha e o limite de chave não fechada à linha — D7/D15).
- `[%cal …]`, `[%csl …]` e `[D]` dentro de comentário são parte do comentário.
- Idempotente e O(n). É a única função do projeto que decide "isto está dentro de
  um comentário/variante".

**Testes:** os quatro casos de N-07 e o L-16; propriedade: para todo texto,
`scan` concorda com `COMMENT_RE` sobre onde começa e termina cada comentário.

### 5.2 `MoveExtent` — R-202

```python
@dataclass(frozen=True)
class MoveExtent:
    number: tuple[int, int] | None    # "12." ou "12..."
    san: tuple[int, int]
    nag_end: int                      # fim do último NAG/glifo colado ou separado
    own_comment: tuple[int, int] | None  # comentário imediatamente após nag_end
    @property
    def end(self) -> int: ...         # own_comment[1] se houver, senão nag_end
```

Regras dos gestos (todos via `MoveExtent`):

| Gesto | Região reescrita |
|---|---|
| Renumerar | **só** `number` |
| Promover/rebaixar variante com âncora | a partir de `anchor.end` (NAG e comentário ficam com o dono) |
| Parágrafo → comentário | inserção em `nag_end` |
| Anotações (`[%csl]`/`[%cal]`) | `own_comment`, criado em `nag_end` se não existir |

### 5.3 Acumulação de comentários no parser — R-203

- Uma lista `parts: list[CommentPart]` por linha e um índice de fronteira gravado
  em cada lance e em cada abertura de variante.
- "Comentários depois do lance X" = `parts[boundary(X):boundary(next)]`, unidos
  **uma vez** na renderização. Não existe segunda lista.

### 5.4 Citação (referência retroativa) — R-204

Ao encontrar um número de lance menor que o esperado:

1. Começa uma coleta de citação.
2. A coleta **termina** no primeiro destes: número de lance que retoma a sequência
   esperada (`n == esperado` ou `n == esperado+1` com cor coerente); token que é
   lance legal no tabuleiro **corrente** e vem logo após um número que retoma a
   sequência; `)` que não fecha um `(` da própria coleta; diagrama; resultado; fim
   do texto.
3. Um `(` dentro da citação entra **inteiro**, com o `)` que o fecha: a coleta salta
   o par e segue (`parser._variation_pair_end`). Um `(` que nunca fecha encerra a
   citação antes dele, porque a alternativa é engolir o resto do texto.
   *(A varredura era plana: ela engolia o `(` e parava no `)`, que chegava ao leitor
   sem variante aberta e virava `UNBALANCED_PAREN`. Com variante aberta, fechava calada
   uma variante de verdade, e os lances seguintes saíam do tabuleiro errado.)*
4. O trecho coletado vira comentário e gera `Issue(CITATION_COLLECTED, info)` com o
   span, para o usuário conferir.
5. O corpo coletado passa pela **mesma** função de saneamento usada por todo
   comentário gerado (`text_ops._sanitize_comment_body`, promovida a
   `core/delimiters.sanitize_comment_body`): `{` e `}` internos nunca ficam crus.
   Teste: `cf 1. d4 x }y` gera um comentário balanceado.

**O `)` de um `(` descartado não é acusado de novo.** `_open_variation` avisa
`ORPHAN_VARIATION` e volta sem empilhar quadro quando não há lance a que ancorar a
variante. O `)` do mesmo par chega depois, e um par que o livro escreveu casado não é `)`
sem par. `_ParseState.ignored_opens` conta os `(` descartados, e o `)` de cada um é
consumido calado. `)` realmente solto segue acusado.

**Medido nos quatro livros de teste.** O par inteiro na citação (Fase 46, `50d3275`):
`UNBALANCED_PAREN` 236 → 44, não reconhecidos 8 675 → 7 983, partidas que exportam limpas
793 → 819. A linha principal perde 293 lances, que são lances citados indo para o
comentário. O `)` do `(` descartado (Fase 47, `77d8acf`): `UNBALANCED_PAREN` 44 → 0, e o
resto do relatório byte a byte igual. `ORPHAN_VARIATION` continua nos mesmos 44.

### 5.5 Histórico nas variantes e notação descritiva — R-207

- **Causa raiz:** o parser salva e restaura a posição como FEN (`set_board_fen`) ao
  abrir e fechar variante. O FEN preserva roque e en passant (verificado nesta
  auditoria), mas zera `move_stack` — e a descritiva usa o histórico para saber qual
  peça é "do rei" e qual foi o último lance.
- **Contrato:** a pilha de variantes guarda `board.copy(stack=True)`; ao fechar a
  variante, o tabuleiro restaurado é essa cópia. Nenhum consumidor de `core/` lê
  posição a partir de FEN intermediário. (Alternativa rejeitada: um
  `DescriptiveContext` paralelo — seria uma segunda fonte de verdade sobre a mesma
  história.)
- Limpeza do token descritivo numa função: `split_token(raw) -> (core, check_kind,
  en_passant)`; a guarda de caixa roda sobre `core`; formas mistas aceitas: `Kt`,
  `ch`, `dis.ch`, `e.p.`.
- **Teste:** `7.KN-B3` resolve para o mesmo lance com e sem `(6...P-K3)` antes;
  `PxP` mantém a preferência de recaptura depois de uma variante.

### 5.6 Normalizador — R-006 / R-402

- Regiões protegidas (comentário, comando, cabeçalho) calculadas **uma vez** com o
  scanner §5.1 e passadas às passadas.
- Nenhuma regex sobre prefixo ou sufixo não limitado; olhar para trás no máximo 32
  caracteres.
- Mapa pré-NFKC: `½`→`1/2`, `⁄`→`/`; o tokenizador aceita `1/2-1/2` como resultado.
- Aliases contextuais (`„ ‚ ƒ ‰`): só colados a um fim de lance.
- **Invariante:** `normalize(normalize(t)) == normalize(t)` e o mapa de spans é
  monotônico (teste de propriedade).

### 5.7 `Variation` e anchor — R-213

```python
@dataclass
class Variation:
    moves: list[MoveNode]
    anchor_after: bool            # padrão ÚNICO: False (variante alternativa ao lance)
    span: tuple[int, int]
```

Substitui as três listas paralelas do `MoveNode`. Os quatro lugares que hoje
assumem padrões diferentes (`move_tree.py:65,152`, `text_ops.py:465`,
`pgn_tree.py:130`) passam a ler o campo.

### 5.8 Alertas novos

| Código | Severidade | Quando |
|---|---|---|
| `CITATION_COLLECTED` | info | §5.4 |
| `DANGLING_NAG` | warning | NAG sem lance anterior na linha |
| `UNCLOSED_VARIATION` | error | `(` sem `)` até o fim do texto |
| `ORPHAN_DECISION` | warning | decisão humana sem token correspondente após reconciliação (§6.2) |
| `PLAYER_ERROR_SHOWN` | info | o motor vê perda grande mas o livro responde com a refutação (R-508) |
| `DIAGRAM_CASTLING_DEDUCED` | warning | o roque da `[FEN]` do diagrama saiu da posição, e ninguém o confirmou (§6.3) |

---

## 6. Revisão e proveniência (delta sobre SPEC §7.1–7.3)

### 6.1 Registro tipado — R-302a

```python
class ReviewAction(Enum):
    PENDING = "pending"; ACCEPTED = "accepted"; REJECTED = "rejected"
    COMMENTED = "commented"; IGNORED = "ignored"

@dataclass(frozen=True)
class RecognitionRecord:
    token_id: str                     # estável, ver §6.2
    raw_text: str
    proposal: str | None
    action: ReviewAction
    decision: str | None              # obrigatório se ACCEPTED com texto diferente
    comment_text: str | None          # existe sse action == COMMENTED
    source: Provenance
    @property
    def altered(self) -> bool: return self.decision not in (None, self.raw_text)
```

Construtores validam as combinações; dicionários crus só em `to_json/from_json`.

### 6.2 Reconciliação por alinhamento — R-302b

- Entrada: sequência antiga de registros e a nova; a chave de alinhamento é `(tipo, raw_text)`.
- Diff em estilo *patience*: corta prefixo e sufixo iguais; no meio, ancora nos tokens
  únicos nos dois lados (maior subsequência crescente) e repete em cada lacuna; só
  lacunas pequenas (produto dos tamanhos ≤ 40 000) e sem âncora vão ao
  `SequenceMatcher(autojunk=False)`. Lacuna grande sem âncora não casa nada.
  *(Implementado assim, e não com `SequenceMatcher` no trecho inteiro: num livro de
  8 000 lances, "substituir todos" levava 20 s na thread da UI; agora 0,14 s.)*
- Só tokens que casam herdam a decisão, um para um. Token que mudou de grafia não
  herda (a decisão era sobre o texto antigo) — o `replace` de tamanho igual **não**
  transfere.
- Decisão humana cujo token não casou vira órfã e é mostrada na barra de status.

### 6.3 `DiagramProvenance` — R-504

```python
@dataclass(frozen=True)
class DiagramProvenance:
    fen: str                                   # o FEN canônico do serviço — único
    side_source: str  # "text","symbol","question","text-page-scope","caption-move",
                      # "legality","impossible","default"; "manual" depois da revisão,
                      # "moves" depois de os lances confirmarem a posição
    side_conflicting: bool
    castling: str
    castling_source: Literal["text","inferred","none"]
    repaired_squares: tuple[str, ...]
    square_confidence: Mapping[str, float]
    model_sha256: str
    model_arch: str
    orientation_margin: float | None           # com sinal; None = nada a medir
    detection_warnings: tuple[str, ...]        # o que degradou a detecção da página

    @property
    def placement(self) -> str: ...            # campo 1 do `fen`
    @property
    def side_to_move(self) -> str: ...         # campo 2 do `fen`
```

O adaptador **NÃO DEVE** reconstruir FEN. Colocação de peças e vez se leem do `fen` por
propriedade, e não por campo paralelo. O vocabulário das procedências está em §6.5.

**Roque deduzido — revoga a O-04 (Fase 45, `1dbfdd8` e `92db2fe`).** O roque que só a
posição sustenta **entra** no FEN, e a dedução sai avisada em vez de calada.
`provenance.castling_deduced(castling_source=..., side_source=...)` é a pergunta única, e
é verdadeira quando `castling_source == "inferred"` e a procedência da vez não está em
`CONFIRMED_SOURCES`. Ela tem dois leitores: a fila de revisão, que mostra
`ReviewReason.CASTLING_INFERRED`, e o bloco do diagrama no texto, que leva a resposta ao
parser em `[DiagramOCRCastling "1"]` para o aviso `DIAGRAM_CASTLING_DEDUCED` sair na
partida que parte dali. Ela recebe os dois campos crus, e não um `DiagramProvenance`,
porque quem escreve o bloco lê um registro em JSON que nada no caminho valida (R-903).
`record_fen` remonta o FEN com o roque, e assim o registro gravado antes desta fase ganha
o direito sem uma segunda passada de OCR.

*(A O-04 deixava o direito fora do FEN até alguém confirmar. O preço era certo: nos quatro
livros, 270 dos roques que os livros jogam logo depois de um diagrama saíam ilegais, porque
o `-` nega um direito que a posição sustenta. A dedução erra na direção oposta, já que rei e
torre em casa não provam que nenhum dos dois andou e voltou. Mas ela erra menos onde se
mede: dos 93 diagramas que a própria partida do livro confirma, acerta 91. Medido: 275
avisos; roques não reconhecidos depois de diagrama 270 → 145. É a mesma troca que a Fase 42
fez no diagrama de fonte, `core/font_diagram.deduced_castling`.)*

**Procedência confirmada — `CONFIRMED_SOURCES = {"manual", "moves"}`.** Nessas duas o
`fen` do registro não é mais a leitura da máquina.

- `"manual"`: a pessoa declarou a posição na revisão (`core/diagram_review.apply_manual_fen`).
- `"moves"`: os lances da própria partida chegam à colocação de peças do diagrama, e a vez
  é a deles (`core/diagram_merge.apply_diagram_verdicts`). A prova é só da colocação de
  peças. Vez, roque e en passant vêm da partida, que é a melhor fonte que existe para eles.
  `"moves"`
  fica fora de `semantics.SideSource` de propósito: aquele vocabulário é o da leitura do
  PDF, e este lado não foi lido de página nenhuma.

Os campos `castling`, `castling_source`, `repaired_squares`, `square_confidence` e
`orientation_margin` continuam descrevendo a **leitura**, e não a posição que a
substituiu. Quem lê isso é a política de revisão (§6.4).

### 6.4 Política de revisão — R-505

`review_reasons(p: DiagramProvenance, *, confidence: float, orientation_ambiguous: bool,
side_contradicted: bool = False) -> list[ReviewReason]`
(em `chess_diagram_ocr/provenance.py`; a legalidade é a do próprio `p.fen`),
pura, uma linha por regra:

| Regra | Razão | Só na leitura |
|---|---|---|
| `reading_is_not_a_position(p)`: `fen_utils.army_excess(p.placement) > MAX_ARMY_EXCESS` (1) ou mais de `MAX_UNREADABLE_SQUARES` (5) casas com confiança abaixo de `UNREADABLE_SQUARE_CONFIDENCE` (0,50) | `INVALID_READING` | sim |
| `confidence < ACCEPT_MIN_CONFIDENCE` (hoje 0,80 em `chess_diagram_ocr/config.py:47`) | `LOW_CONFIDENCE` | sim |
| posição ilegal / rei ausente / dois reis em xeque | `ILLEGAL` / `MISSING_KING` / `IMPOSSIBLE` | não |
| `orientation_margin < ORIENTATION_MIN_MARGIN` (inclui margem negativa; 0,10, medido em 2 588 diagramas: a menor margem entre leituras confiantes é 0,111; sem margem gravada vale o `orientation_ambiguous` antigo) | `AMBIGUOUS_ORIENTATION` | sim |
| `side_source == "default"` ou `side_conflicting` | `SIDE_UNKNOWN` | não |
| `side_contradicted` | `SIDE_CONTRADICTED` | sim |
| `castling_deduced(castling_source, side_source)` (§6.3) | `CASTLING_INFERRED` | sim, dentro da própria função |
| `repaired_squares` não vazio | `REPAIRED` | sim |

`needs_review` é verdadeiro sse a lista não é vazia; as razões aparecem na fila.

**"Só na leitura" quer dizer `side_source not in CONFIRMED_SOURCES`** (§6.3). Confiança,
margem de orientação, roque inferido, casas reparadas e lance contrariado descrevem a
leitura, e não a posição que a pessoa ou os lances puseram no lugar dela. A legalidade
continua valendo sempre, porque ela é a do `fen` que o registro carrega agora.

**`INVALID_READING`.** Nem tudo que chega à fila é diagrama. O detector de imagem
embutida aceita uma tabela de estatísticas pelo tamanho e pelo aspecto, o livro imprime
figuras que são a grade 8×8 com um algarismo em cada casa, e marca o tabuleiro de verdade
com estrelas, pontos e setas por cima das casas. Nos três casos sai um FEN que abre
uma partida como qualquer outro, e o editor de posição da Fase 54 não tem o que corrigir
ali. Duas medidas do que o registro já grava separam esses casos, e são de grau, não de
legalidade: o exército que a leitura descreve está longe demais do inicial
(`fen_utils.army_excess`: a estrela do *100 Finais* sai como bispo preto, e oito estrelas
viram oito bispos), ou casas demais ficaram abaixo da metade da massa de probabilidade (a
rede classifica 64 células em 13 classes, e um algarismo não é nenhuma delas).

A legalidade fica de fora de propósito: falta um rei, há um peão na primeira fila, isso é
uma casa lida errado, é o que o editor conserta, e `ILLEGAL`/`MISSING_KING`/`IMPOSSIBLE` já
dizem. Medido nos 1 525 diagramas dos quatro livros: 33 leituras marcadas (25/5/3/0), as 33
já pendentes por outro motivo, nenhuma sai de aceita. Olhando o recorte de página das 33,
nenhuma é a posição que o livro imprime. Os dois limiares caem em vãos do histograma:
nenhuma leitura tem exatamente 6 casas ilegíveis, e as 15 com um homem a mais no exército
incluem posições de promoção de verdade. Fica de fora o tabuleiro com uma ou duas marcas só
(a p. 291 do *100 Finais*), que continua na fila por confiança baixa.

**`side_contradicted` (Fase 46, `0157030`).** O primeiro lance que o livro imprime depois
do diagrama é um lance que só o outro lado poderia estar fazendo: jogável com a vez
trocada, e numerado do outro lado ou ilegal como a vez foi lida. Quem o escreve no registro
é a conversão de livro, que é onde os lances existem (`core/diagram_merge`, via
`diagram_review.mark_side_contradicted`), e só para o diagrama cuja vez foi **lida** da
página (`diagram_text.side_was_read`). Vez chutada (`default`) o parser já troca sozinho, e
vez confirmada já não é leitura.

**A posição não muda.** O lance seguinte contradizer a vez lida diz que uma das duas
leituras errou, a do tabuleiro ou a do lance, e não diz qual. Trocar a vez ali seria
escolher no escuro. O que entra no registro é o fato. Decisão de pessoa não é sobreposta, e
aceite humano anterior fica (`diagram_review._undecided_by_person`). Medido nos quatro
livros: 12 diagramas voltam à fila (1/1/0/10), 8 deles saindo de aceito pela máquina.

### 6.5 Vocabulário de "quem joga" — R-506

- `core/side_to_move.py` exporta os padrões por idioma (PT/EN/ES/DE/FR) e os
  símbolos; usado por `book_import` e `chess_diagram_ocr/pdf_text`.
- **Precedência dentro do texto** (`side_to_move.SOURCE_PRECEDENCE`), por grupo de legenda,
  da fonte mais forte para a mais fraca:
  1. `text`: frase explícita ("Black to move", "Juegan negras", "pretas jogam").
  2. `symbol`: quadrado só no formato de exercício ancorado (`^[□■]\s*1\s*\.{1,3}\s*\?$`).
  3. `question`: oração terminada em `?` com o lado como sujeito de quem vai jogar
     ("How should Black best continue?", "Como as brancas devem...?"). Fase 45,
     `side_to_move.asked_side`. É a mais fraca das três porque não declara a vez. Ela nomeia
     quem a página está mandando jogar, e onde uma frase ou um formato de exercício decidiu,
     não tem o que acrescentar.
- **Cascata do serviço** (`semantics.infer_side_to_move`): texto, lance da legenda,
  legalidade, impossível, padrão. A ordem é de aplicação, e não hierarquia de confiança.
  - `text`, `symbol`, `question`, `text-page-scope`: o que o texto da página respondeu, cada
    um com o seu nome (`semantics._TEXT_SOURCES`, que tem de listar toda a
    `pdf_text.SideOrigin`). `text-page-scope` é a frase explícita lida no cabeçalho da
    página, e não no grupo da legenda. Esta resposta vem primeiro porque é a única fonte
    capaz de dizer o lado numa posição em que as duas vezes são legais, que é a maioria.
  - `caption-move`: o lance numerado da legenda (`64...Kd7?`), quando ninguém declarou em
    texto e o lance é legal com a vez que a numeração dá.
  - `legality`: só uma das duas vezes deixa a posição legal. **Ela sobrepõe a declaração**
    quando as duas discordam, e aí o registro sai com `side_conflicting = True`. Emitir um
    FEN que se sabe ilegal seria pior de todos os jeitos.
  - `impossible`: os dois reis em xeque. Não é falta de evidência sobre a vez, é prova de que
    a leitura errou (O-08). O FEN precisa de uma vez, e a fonte diz que nenhuma serve.
  - `default`: padrão-brancas, que **sempre** pede revisão.
- **A pergunta é uma procedência própria (Fase 50).** O registro grava `question` e a tag sai
  `[DiagramOCRSide "question"]`, que é dado. A fila mostra "da pergunta do livro", que é
  frase. Da Fase 45 até aqui gravava-se `text`, porque `semantics._TEXT_SOURCES` não
  listava `question` e `_declared_source` devolve `text` para a origem que não conhece: o
  registro dizia que o livro declarou a vez num livro que só a perguntou. Registro já
  gravado não muda, e continua dizendo `text`.
  Para toda pergunta de "a vez saiu da página?" `question` vale o que `text` vale, e nenhuma
  delas enumera as fontes textuais: `side_was_read` é verdadeiro (então o lance seguinte a
  contradiz, §6.4), `side_was_guessed` é falso (então o parser não deduz o lado por cima
  dela, §6.6), ela não está em `CONFIRMED_SOURCES` (então o que se mediu da leitura continua
  valendo) e não é `default` (então não é `SIDE_UNKNOWN`). Medido nos quatro livros: nada
  muda além do nome. Reconhecido o Hansen inteiro antes e depois, 95 páginas e 126
  diagramas, o único campo que difere é `side_source` em 45 registros — e são os 45 que
  diziam `text`, porque naquele livro nenhuma declaração veio de frase, todas vinham da
  pergunta. A etapa de conversão repete os mesmos 170 segmentos, 4 616 lances, 163 partidas
  e 18 pendentes; no PGN mudam 10 linhas, as 10 tags `[DiagramOCRSide]` dos blocos
  exportados.
- **Valor cru para máquina, rótulo para pessoa (Fase 50).** `semantics.side_source_label` é o
  único lugar do vocabulário, e `semantics._SOURCE_LABELS` a tabela. A fila mostra o rótulo na
  coluna "Lado" (`w (confirmado pelos lances da partida do livro)`), e a busca dela casa com o
  rótulo **e** com o valor cru, porque é o cru que a tag escreve no texto e que um relatório
  cita. Procedência fora do vocabulário aparece como está escrita, sem tradução e sem sumir da
  fila. A tabela cobre também `"moves"`, que fica fora da `SideSource` de propósito (§6.3) e é
  o valor mais comum da fila: medido, 105 dos 126 registros do Hansen e 10 a 37 em cada um dos
  outros três livros.
- `semantics.SideSource` também declara `"database"` ("da partida que a base casou"), que
  nada emite hoje: não existe casamento com base de partidas no programa.
- Teste cruzado: nenhum glifo de `nag_table` decide lado fora do formato ancorado.

### 6.6 Posição inicial da partida que parte de diagrama

A `[FEN]` de um bloco de diagrama é a posição inicial de uma partida nova. O contador de
lance dela não vem do livro: sai de `1`, ou da legenda do próprio diagrama. O livro imprime
o número de verdade no primeiro lance depois do diagrama.

- **A partida adota o número impresso** (Fase 45, `999cbb1`). `parser._renumbered_start` é o
  único lugar que decide "pegar o número impresso se a vez confere".
  `_adopt_printed_start_number` o aplica a todo `[FEN]` com a tag `DiagramOCR`
  (`diagram_text.fen_came_from_diagram`). O candidato da vez deduzida da Fase 44 lê a mesma
  função. `13...Ba6` sob o diagrama faz a FEN dizer lance 13. Sem aviso, porque só o
  contador muda.
- **A vez decide se o número entra.** `13...` só é adotado se forem as pretas a jogar. Vez e
  número impresso que se contradizem são dois sinais de coisas diferentes, e só o número
  muda aqui. A ordem no parser é fixa: a troca da vez, depois o número, depois o aviso do
  roque (§6.3).
- **Fora da regra:** `[FEN]` posto à mão, que não tem a tag e cujo número é o que a pessoa
  escreveu, e a posição inicial padrão, onde o lance 1 não é chute e o número impresso ao
  lado é de outra coisa (no *Stonewall*, um número de linha de sumário ao lado de um
  diagrama lido como tabuleiro intocado).
- **Por que numerar como o livro.** A numeração da partida é o que distingue um trecho
  citado de uma continuação (§5.4). Parada no lance 1 enquanto o livro está no 13, a
  partida lia as citações seguintes como continuação e os lances delas saíam ilegais.
- **Medido:** 401 de 1 360 partidas de diagrama renumeradas, todas só no número. Não
  reconhecidos nos quatro livros 10 024 → 8 675 (Hansen 454 → 396).

---

## 7. Colunas de PDF — R-801

1. Largura da página = `page.rect.width` (não o máximo dos blocos).
2. Blocos com largura ≥ 60 % da página são **faixas** (títulos, diagramas centrados):
   separados e usados como cortes verticais.
3. Entre cortes, agrupar blocos por **sobreposição horizontal**; dois grupos são
   colunas distintas se a calha entre eles ≥ `max(8 pt, 2 % da largura)`.
4. Ordem de leitura: para cada faixa vertical entre cortes, colunas da esquerda para
   a direita, blocos de cima para baixo; depois o corte; repetir.
5. Sem PyMuPDF o botão fica desabilitado com a dica "instale o extra diagram-ocr".

**Testes:** A4 (595 pt) com colunas 40–287 e 308–555 → 2 colunas na ordem
`L1 L2 R1 R2`; título de largura total no topo → título, depois as colunas;
página de uma coluna → 1 coluna.

---

## 8. Orçamentos de desempenho — R-401

| Operação | Entrada | Orçamento (máquina de referência) |
|---|---|---|
| `normalize`+`tokenize`+`parse` | 1 MB descritiva EN (2 334 partidas) | ≤ 16 s *(era 3 s; revisto na Fase 18)* |
| idem | 1 MB SAN com ~3 000 variantes (4 424 partidas) | ≤ 12 s *(idem)* |
| Trabalho na thread da UI por tecla | documento de 1 MB, livro ainda sendo preenchido | p95 ≤ 16 ms, máx ≤ 50 ms |
| Abrir projeto | `.plez` de 1 MB | ≤ 2 s até editar |
| Gravação de métrica | qualquer | ≤ 1 ms na thread chamadora |
| Abrir a janela | com ou sem extras | ≤ 2 s (sem importar OCR) |

O benchmark é `tests/test_performance_budgets.py`, marcado `slow` (fora da suíte
normal: `pytest -m slow -s`). O CI o roda no job de qualidade; falha se passar de
2× o orçamento (margem para máquinas de CI) e grava os tempos e a máquina em
`performance-report.txt` e no resumo do job.

**Por que os dois primeiros mudaram.** 3 s para 1 MB foi escrito sem medir. Medido
na Fase 18: só interpretar e jogar os 141 mil lances do livro SAN custa 1,4 s no
python-chess, e o leitor estrito de PGN dele leva 2,5 s; o analisador tolerante faz
mais que isso por lance (candidatos, citações, checagem de continuação). Depois das
otimizações da fase (de 54 s para ~10 s no SAN e de 21 s para ~14 s em descritiva),
o orçamento passou a ser o medido com folga. O que o usuário sente deixou de depender
dele: abrir analisa só a partida do cursor e o resto do livro é preenchido em
segundo plano, sem bloquear a digitação.

**Medido na máquina de referência** (AMD Family 25, 12 núcleos, 32 GB, Python 3.12;
2026-11-11): descritiva 14–15,7 s; SAN 9,1–11,2 s; abrir 0,55–0,9 s; por tecla p95
18,7–21,5 ms e máximo 61–75 ms (mediana 1,4 ms) — os dois últimos **acima** do
orçamento estrito e dentro da margem de 2×; ver o roadmap.

---

## 9. Portões de qualidade

| Portão | Alvo | Onde |
|---|---|---|
| `ruff check` + `ruff format --check` | limpo (com `BLE001`, `S110`) | CI, bloqueante |
| `mypy` | `core/` e `services/` limpos; `ui/` com contador decrescente | CI, bloqueante para core/services |
| Cobertura | `core/` ≥ 90 %; pacote ≥ 75 %; `chess_diagram_ocr/` ≥ 60 % no job com extras | CI |
| **crapper** | nenhuma função de `core/` com CRAP ≥ 10 fora de `tools/quality/crap_allowlist.txt` (cada linha com justificativa) | CI, bloqueante após R-607 |
| **dryer** | nenhum par ≥ 0,8 fora de `dry_allowlist.txt` | CI, bloqueante após R-605/R-606 |
| **mutator** | ≥ 80 % nos módulos de decisão (amostra fixa de 40 mutantes, semente fixa) | workflow `Mutacao`, bloqueante: noturno e sob pedido (`--min-score 0.8 --fail`) |
| Intermitência | suíte 20× seguidas sem falha (`tools/ci/suite_repeat.py`) | workflow `Intermitencia`, bloqueante: sob pedido (antes de cada release) e semanal, em Linux e Windows |
| Plataformas | Linux e Windows; exe congelado com smoke | CI |
| Propriedades | §5.1, §5.6, R-212 com 200 exemplos | CI |

---

## 10. Interface: sessão e decomposição

### 10.1 Ciclo de vida da sessão — R-104/R-105

```python
class SessionController:
    def request_switch(self, target: SwitchTarget) -> bool   # passa pelo portão de descarte
    def reset(self, project: Project, *, text: str | None = None) -> None
```

`SwitchTarget` ∈ {novo, abrir caminho, abrir recente, importar PGN, importar texto,
recuperar, resultado do PDF inteiro}. Todos chamam `request_switch`, que:

1. se a sessão está suja, pergunta (Salvar / Descartar / Cancelar);
2. cancela todos os `WorkerHost` da sessão (§4.3);
3. fecha PDF e zera caches de OCR e achados do motor;
4. instala dicionário e ignorados **do projeto novo** (nunca herda);
5. carrega o texto e só então configura o reconhecimento, com **uma** análise;
6. reconcilia registros contra o texto **novo** (§6.2);
7. incrementa `generation` (§4.1).

**Testes de clique-caminho** (R-706), um por linha:

| Fluxo | Esperado |
|---|---|
| editar → abrir recente | pergunta; Cancelar mantém |
| abrir `.plez` com 9 decisões aceitas | 9 aceitas |
| projeto com dicionário → importar texto | dicionário vazio; `Zf3` é alerta |
| OCR do PDF inteiro termina durante edição | pergunta; substituir é desfazível |
| crash → recuperar → salvar | nada do projeto se perde |
| fechar com motor, OCR e parse rodando | sem crash, snapshot apagado só desta instância |

### 10.2 Decomposição — R-601/R-602

| Módulo | Responsabilidade | Hoje em |
|---|---|---|
| `controllers/session.py` | §10.1, autosave, recuperação, fechar | main_window 445-620, 2022-2111 |
| `controllers/review.py` | alertas, fila de revisão, dicionário, com `SpanRef` | 625-711, 741-753, 1548-1585, 1709-1762 |
| `controllers/book.py` | análise → painel de partidas e status | 712-792 |
| `controllers/pdf_diagram.py` | PDF, OCR de diagrama, PDF inteiro | 803-1070 |
| `controllers/edit_commands.py` | gestos estruturais, sempre via revisão atual | 1072-1438 |
| `controllers/view.py` | preferências, layout, dupla visão | 1450-1546 |
| `controllers/engine.py` | motor | 1586-1708 |
| `controllers/report_export.py` | relatórios e exportações, um diálogo genérico | 1100-1200, 1763-2017 |
| `menus.py` | registro de ações e recentes | 285-438 |
| `editor/pgn_text_edit.py`, `analysis_binder.py`, `edit_operations.py`, `highlighting.py`, `cursor_context.py`, `symbol_palette_dialog.py` | partes do `editor_panel` | editor_panel 74-1168 |

Regra: controladores não se conhecem entre si; conversam por sinais da janela ou
pelo `SessionController`. Nenhum módulo de `ui/` com mais de 400 linhas.

---

## 11. Rastreabilidade

Cada achado CONF da auditoria aponta para um item do roadmap, e cada item aponta
para uma seção desta spec. A matriz completa está no fim do roadmap
(*Revisão 1*). Um achado sem item é um bug sem dono: o CI de documentação
(`tests/test_docs.py`) confere que todo id `N-/L-/S-/U-/O-/Q-` citado na auditoria
aparece no roadmap.
