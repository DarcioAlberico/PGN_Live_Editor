# Roadmap v3 — PGN Live Editor

> Data: 2026-11-09. Continua a numeração do [ROADMAP.md](ROADMAP.md) (fases 0–13).
> Entrada: [AUDITORIA_2026-11.md](AUDITORIA_2026-11.md) (ids N-, L-, S-, U-, O-, Q-).
> Contratos técnicos: [SPEC_V3.md](SPEC_V3.md) (seções §).
>
> **Critério de ordem** (ub-mode): primeiro o que ajuda todas as fases seguintes;
> depois parar de perder dados; depois parar de corromper em silêncio; depois
> coerência assíncrona; depois escala; só então reestruturar e acrescentar.
> Em cada fase: **tirar complexidade antes de pôr**, uma decisão num lugar só.

## Regras de execução (valem para todo item)

1. **Teste que falha primeiro.** Cada achado CONF já tem uma reprodução; ela vira
   o teste de regressão *antes* da correção, e precisa falhar pelo motivo esperado.
2. **Unidade pequena e verificável.** Um item = um commit (ou poucos), com *por quê*,
   *o quê* e *como foi provado* na mensagem.
3. **Corrigir a causa, não esconder o crash.** `try/except` que só silencia não conta
   como correção (ver §3 da SPEC).
4. **Comportamento, não implementação.** O teste chama o código como o usuário
   chama e confere o que o usuário veria.
5. **Medir antes e depois** com as três ferramentas (R-004): CRAP, duplicação, mutação.

Tamanhos: **P** ≤ ½ dia · **M** 1–2 dias · **G** 3–5 dias.

## Status

| Fase | Tema | Itens | Situação |
|---|---|---|---|
| 14 | Rede de segurança e alavancas | 11 | ✅ 2026-11-09 (branch `fase-14`) |
| 15 | Não perder trabalho — parte 2 | 9 | ✅ 2026-11-10 (branch `fase-15`) |
| 16 | Parar a corrupção silenciosa — parte 2 | 13 | ✅ 2026-11-10 (branch `fase-16`) |
| 17 | Coerência assíncrona (inclui o registro de revisão tipado) | 10 | ✅ 2026-11-11 (branch `fase-17`) |
| 18 | Escala de livro — desempenho | 5 | ✅ 2026-11-11 (branch `fase-18`; orçamento de throughput revisto) |
| 19 | Proveniência de diagramas e relatórios (com a R-701 da Fase 21) | 7 | ✅ 2026-12-04 (branch `fase-19`) |
| — | Correções da auditoria de 2026-12-03 (fora das fases) | 7 commits | ✅ 2026-12-04 (branches `correcoes-auditoria-2026-12` e `melhorias-p2-p3-2026-12`, já na `master`) |
| 20 | Make it Right — estrutura (com 4 correções achadas no caminho) | 8 | ✅ 2026-12-04 (branch `fase-20`) |
| 21 | Dívida de testes e CI (com 5 correções achadas no caminho) | 6 | ✅ 2026-12-04 (branch `fase-21`) |
| 22 | Ferramentas do usuário (com 3 correções achadas no caminho) | 7 | ✅ 2026-12-04 (branch `fase-22`) |
| 23 | Fechar a v3: portões da Definição de pronto (com 4 correções achadas no caminho) | 9 | ✅ 2026-12-04 (branch `fase-23`) |
| 24 | Dívida aberta da Fase 23 (sem decisão do dono) | 9 commits | ✅ 2026-12-05 (branch `fase-24`) |
| 25 | Portão da auditoria, estabilidade e o teclado em capítulo grande | 6 commits | ✅ 2026-12-05 (branch `fase-25`) |
| 26 | A travada ao digitar num livro grande | 3 commits | ✅ 2026-12-05 (branch `fase-26`) |
| 27 | As quatro decisões do dono: quarentena, aviso do ignorado, rótulos, dois exes | 6 commits | ✅ 2026-12-05 (branch `fase-27`) |
| 28 | Dívida aberta da Fase 27: partida colada no diagrama, parêntese de prosa, diagnóstico do exe | 7 commits | ✅ 2026-12-05 (branch `fase-28`) |
| 29 | Dívida aberta da Fase 28: `)` solto, conta de colchetes, regras das allowlists | 4 commits | ✅ 2026-12-06 (branch `fase-29`) |
| 30 | O dryer mede a função aninhada uma vez só | 3 commits | ✅ 2026-12-06 (branch `fase-30`) |
| 31 | `(` que a partida não fecha vira comentário | 2 commits | ✅ 2026-12-06 (branch `fase-31`) |
| 32 | O pacote completo sobe como artefato só quando o job falha | 2 commits | ✅ 2026-12-06 (branch `fase-32`) |
| 33 | Original fixo do `.plez` que abriu com avisos | 2 commits | ✅ 2026-12-06 (branch `fase-33`) |
| 34 | Auditoria nova: importador de livro, gravação do `.plez`, cópia, cabeçalho, relatórios | 14 commits | ✅ 2026-12-06 (branch `fase-34`) |
| 35 | Notação descritiva no conversor de livro e o aviso de parágrafo perdido | 3 commits | ✅ 2026-12-06 (branch `fase-35`) |
| 36 | Tabuleiro depois de lance ilegível, numeração das exportações, `fsync` do `.bak.new`, casos raros do conversor | 8 commits | ✅ 2026-12-06 (branch `fase-36`) |
| 37 | O trabalho parado das outras sessões: diagrama em fonte, converter para algébrica, portões da `fase-24-portoes` | 6 commits | ✅ 2026-12-06 (branch `fase-37`) |
| 38 | Os defeitos dos arquivos liberados: CRLF, BOM, chave aberta, comentário na variante, lance trocado, número na exportação | 9 commits | ✅ 2026-12-06 (branch `fase-38`) |
| 39 | As decisões do dono das Fases 37 e 38: converter pula o palpite, casas trocadas e diagrama não jogável no diagrama em fonte | 5 commits | ✅ 2026-12-07 (branch `fase-39`) |
| 40 | Preenchimento em lotes: investigada, o preenchimento já chega uma vez só; lotes pioram a régua | 1 commit | ⏹️ 2026-12-07 (branch `fase-40`) |
| 41 | O editor por tecla: o painel seguia o cursor numa análise velha; p95 de cpu 7,96 → 1,38 ms | 2 commits | ✅ 2026-12-07 (branch `fase-41`) |
| 42 | As decisões do dono: exportação com a regra do conversor, diagramas seguidos esperam, roque deduzido avisa | 4 commits | ✅ 2026-12-07 (branch `fase-42`) |
| 43 | Livros reais: o diagrama no ponto dele na página, o livro dividido em partidas | 5 commits | ✅ 2026-12-08 (branch `fase-43`) |
| 44 | Diagrama do meio da partida vira marca e sai aceito; lado a jogar deduzido do lance | 7 commits | ✅ 2026-12-09 (branch `fase-44`) |
| 45 | Roque do diagrama deduzido da posição; a pergunta do livro diz o lado; número de lance impresso | 5 commits | ✅ 2026-12-09 (branch `fase-45`) |
| 46 | Citação não engole parêntese; lado lido contrariado volta à revisão; rejeitado confirmado avisado | 4 commits | ✅ 2026-12-09 (branch `fase-46`) |
| 47 | `)` da variante sem âncora não acusado de novo; separador comprido; SPEC em dia | 4 commits | ✅ 2026-12-09 (branch `fase-47`) |
| 48 | Ctrl+Z da conversão devolve os registros; marca com o PDF; reimpressão retoma a partida | 4 commits | ✅ 2026-12-09 (branch `fase-48`) |
| 49 | Título do capítulo no `Event` de `FINAL N`; diagrama posicionado pela altura | 3 commits | ✅ 2026-12-09 (branch `fase-49`) |
| 50 | Origem "da pergunta do livro"; número de prosa; promoção sem `=`; variante alternativa fecha | 6 commits | ✅ 2026-12-09 (branch `fase-50`) |
| 51 | Palavras de referência; promoção `=Q`; novidade `$146`; alternativa na linha de baixo; índice vira comentário | 8 commits | ✅ 2026-12-09 (branch `fase-51`) |
| 52 | Nota lateral vira variante do título; lance só nomeado na frase; meio-lance seguinte na frase | 5 commits | ✅ 2026-12-10 (branch `fase-52`) |
| 53 | Corpo do rótulo na frase não é lance; rótulo da linha que continua chega ao PGN; títulos e FEN duvidoso medidos | 3 commits | ✅ 2026-12-10 (branch `fase-53`) |
| 54 | Editor de posição completo; fila pela menor confiança; posição inicial da partida | 6 commits | ✅ 2026-12-10 (branch `fase-54`) |
| 55 | Junção do diagrama com a vez suposta; corpo parte da marca; comentário com a marca; bandeiras de `parse` num lugar | 5 commits | ✅ 2026-12-10 (branch `fase-55`) |
| 56 | Comentário do diagrama na partida do próprio FEN | 2 commits | ✅ 2026-12-10 (branch `fase-56`) |
| 57 | Posição sem lances leva a legenda ao PGN | 2 commits | ✅ 2026-12-10 (branch `fase-57`) |
| 58 | Diálogos em português: tradução do Qt na abertura | 2 commits | ✅ 2026-12-10 (branch `fase-58`) |
| 59 | Motivo "leitura inválida"; linha que volta atrás abre parágrafo; ramos `a) b) c)`; ponto final no fim do parágrafo | 5 commits | ✅ 2026-12-10 (branch `fase-59`) |
| 60 | Pesos e código de leitura do ChessVisionOFF; "leitura inválida" recalibrada | 4 commits | ✅ 2026-12-10 (branch `fase-60`) |
| 61 | A fila e os textos separam o lado a jogar de "não sei ler isto" | 2 commits | ✅ 2026-12-10 (branch `fase-61`) |
| 62 | Decodificador: os dois reis em xeque são violação (Hansen p. 50) | 2 commits | ✅ 2026-12-10 (branch `fase-62`) |
| 63 | Tabuleiro dividido: uma leitura por parte, e os lances à metade que o texto nomeia | 3 commits | ✅ 2026-12-11 (branch `fase-63`) |
| 64 | A linha desde o lance 1 numa partida de diagrama vira citação, sem erro | 2 commits | ✅ 2026-12-11 (branch `fase-64`) |
| 65 | O lance que falta antes do lance recusado: medida e descartada | 1 commit (só roadmap) | ✅ 2026-12-11, descartada (branch `fase-65`) |
| 66 | A vez tirada do lance da legenda também se deduz do primeiro lance | 2 commits | ✅ 2026-12-12 (branch `fase-66`) |
| 67 | O traço divisor fora do meio, com peça dos dois lados | 2 commits | ✅ 2026-12-12 (branch `fase-67`) |
| 68 | A posição fora de alcance, medida: a leitura provisória esconde a falha | 1 commit (só roadmap) | ✅ 2026-12-12, medição (branch `fase-68`) |
| 69 | A leitura por semelhança vira recusa com hipótese, não lance jogado | 2 commits | ✅ 2026-12-12 (branch `fase-69`) |
| 70 | O lance da legenda "Posição após" é citação, e a linha segue dele | 2 commits | ✅ 2026-12-12 (branch `fase-70`) |
| 71 | O título que fecha a página vai para a partida que começou nela | 2 commits | ✅ 2026-12-13 (branch `fase-71`) |
| 72 | O lance impresso acima do diagrama abre a partida do diagrama | 2 commits | ✅ 2026-12-13 (branch `fase-72`) |
| 73 | A resposta das pretas sozinha na linha volta ao lance das brancas | 2 commits | ✅ 2026-12-13 (branch `fase-73`) |
| 74 | As notas depois do resultado ficam fora da partida nova | 2 commits | ✅ 2026-12-14 (branch `fase-74`) |
| 75 | O xeque impresso como cruz (`†`) é lido como `+` | 2 commits | ✅ 2026-12-16 (branch `fase-75`) |
| 76 | A partida que recomeça do lance 1 depois do diagrama abre partida própria | 2 commits | ✅ 2026-12-16 (branch `fase-76`) |
| 77 | O diagrama antes do primeiro lance deixa uma marca só | 2 commits | ✅ 2026-12-16 (branch `fase-77`) |
| 78 | Linha de comando: converter, verificar, exportar e motor sem janela | 3 commits | ✅ 2026-12-17 (branch `fase-78`) |
| 79 | Camada de IA: Ollama e LM Studio locais, Claude só com `--provedor`, teste de conexão | 3 commits | ✅ 2026-12-17 (branch `fase-79`) |
| 80 | Consertar recusas: a IA propõe, a regra de OCR e a reanálise decidem | 3 commits | ✅ 2026-12-18 (branch `fase-80`) |
| 81 | A frase partida pela coluna estreita volta a ser um comentário só | 2 commits | ✅ 2026-12-18 (branch `fase-81`) |
| 82 | Padrão de cabeçalho do livro: a pessoa descreve, o conversor lê; `cabecalhos` na CLI, diálogo na janela e sugestão da IA | 6 commits (etapas 1 a 3) | ✅ 3 etapas em 2026-12-18 (branch `fase-82`) |
| 83 | O modo agente: o Claude Code ou o Codex dirigem o programa pela linha de comando | 5 commits | ✅ 2026-12-18 (branch `fase-82`) |
| 84 | O item da fila de revisão abre o livro dele, na página dele | 3 commits | ✅ 2026-12-19 (branch `fase-84`) |
| 85 | A coluna "Origem" da fila mostra de que página o trecho veio | 2 commits | ✅ 2026-12-20 (branch `fase-85`) |
| 86 | A mutação noturna volta a medir direito e passa | 3 commits | ✅ 2026-12-21 (branch `fase-86`) |
| 87 | O lance torto de peça entra na linha, com alerta | 2 commits | ✅ 2026-12-22 (branch `fase-87`) |
| 88 | A sugestão com duas peças iguais: não se reproduz, fica fixada em teste | 3 commits | ✅ 2026-12-22 (branch `fase-88`) |
| 89 | A marca de página diz de que livro ela é | 2 commits | ✅ 2026-12-23 (branch `fase-89`) |
| 90 | O `aplicar` guarda o que a janela guarda de cada gesto | 2 commits | ✅ 2026-12-23 (branch `fase-90`) |
| 91 | O PDF que não abre não fecha o livro aberto, e o aviso aparece | 2 commits | ✅ 2026-12-24 (branch `fase-91`) |
| 92 | Editar, ordenar e apagar um padrão de cabeçalho gravado; os avisos do PDF que ainda sumiam | 4 commits | ✅ 2026-12-24 (branch `fase-92`) |
| 93 | O `aprender` sem alerta, pelo texto e lance já aceitos | 2 commits | ✅ 2026-12-24 (branch `fase-93`) |
| 94 | A regra aprendida vale também quando a notação é de outro idioma | 2 commits | ↩️ 2026-12-24, desfeita na Fase 95 |
| 95 | A regra aprendida vale no idioma da linha em que o lance foi lido; sai a opção "Dicionário OCR" | 6 commits | ✅ 2026-12-24 (branch `fase-95`) |
| 96 | A fila de revisão no livro grande, e os botões dela no trecho certo | 3 commits | ✅ 2026-12-24 (branch `fase-96`) |
| 97 | O lance deduzido pela continuação fica amarelo, e a exportação do livro avisa dele | 2 commits | ✅ 2026-12-25 (branch `fase-97`) |
| 98 | O lance com a fila lida como letra (`RfS`, `Rel`) não some mais em comentário | 1 commit | ✅ 2026-12-25 (branch `fase-98`) |
| 99 | O lance lido sem certeza fica pendente na fila, o alerta dele é aviso e o `.json` o marca | 3 commits | ✅ 2026-12-25 (branch `fase-99`) |
| 100 | O xeque com "brancas ganham" (`Rd8++-`) é lido, e `7ª fila` não é lance | 2 commits | ✅ 2026-12-25 (branch `fase-100`) |
| 101 | A variante sai do lance certo quando o número do livro não é o do tabuleiro | 2 commits | ✅ 2026-12-25 (branch `fase-101`) |
| 102 | Aceitar o lance lido de descritiva grava descritiva (`P4C` -> `P4CR`), e a fila o pede quando lido sem certeza | 2 commits | ✅ 2026-12-25 (branch `fase-102`) |
| 103 | A variante escrita ao lado de outra, mas que sai de dentro dela, acha o lugar certo | 2 commits | ✅ 2026-12-25 (branch `fase-103`) |
| 104 | O roque sem os traços (`OO`, `OOO`), como o tradutor automático escreve, é lido | 1 commit | ✅ 2026-12-26 (branch `fase-104`) |
| 105 | A fila de revisão segue o que o programa leu: `1.e4` lido não fica pendente, e o lance recusado fica | 1 commit | ✅ 2026-12-26 (branch `fase-105`) |
| 106 | A variante impressa depois do diagrama, mas de um lance de antes dele, volta para a partida de cima | 1 commit | ✅ 2026-12-26 (branch `fase-106`) |
| 107 | O trecho solto depois do `)`, que continua a variante que fechou, vira variante | 2 commits | ✅ 2026-12-26 (branch `fase-107`) |
| 108 | A fila de revisão em português, com a proposta do alerta; dispensar vale só para os selecionados | 2 commits | ✅ 2026-12-26 (branch `fase-108`) |
| 109 | O lance citado no meio da frase (`in view of 22...Rxe2`), de que o lance seguinte precisa, sai do comentário | 2 commits | ✅ 2026-12-26 (branch `fase-109`) |
| 110 | O item dispensado da fila de revisão pode voltar a ela | 1 commit | ✅ 2026-12-26 (branch `fase-110`) |
| 111 | A legenda `Posição após` partida pela coluna, e a partida que recomeça depois do sumário | 2 commits | ✅ 2026-12-26 (branch `fase-111`) |
| 112 | A linha da partida, impressa em parágrafos só de lances, não se mistura mais com o comentário | 1 commit | ✅ 2026-12-26 (branch `fase-112`) |
| 113 | Uma partida por vez: o editor mostra só a partida do cursor, com anterior e próxima | 1 commit | ✅ 2026-12-26 (branch `fase-113`) |
| 114 | Linha de comando: entrada estragada, número fora da faixa e comando desconhecido viram erro de uso | 4 commits | ✅ 2026-12-26 (branch `fase-114`) |
| 115 | O diagrama colado em fonte de xadrez atravessa a conversão: vira `{[#]}` se a partida o confirma | 3 commits | ✅ 2026-12-26 (branch `fase-115`) |
| 116 | Um lance errado no texto não derruba mais o resto da partida: vira, em amarelo, o único que serve | 2 commits | ✅ 2026-12-26 (branch `fase-116`) |
| 117 | A janela cabe numa tela de 1080 linhas: o Construtor de Variantes rola | 1 commit | ✅ 2026-12-26 (branch `fase-117`) |
| 118 | Linha de comando: o que a Fase 114 deixou aberto, mais `exportar --partida`, `ajuda <comando>` e `verificar -` | 5 commits | ✅ 2026-12-26 (branch `fase-118`) |
| 119 | Linha de comando: o `cli.py` vira um pacote, um módulo por comando | 1 commit | ✅ 2026-12-27 (branch `fase-119`) |
| 120 | Converter livro: `PXP` com `X` maiúsculo é lance, `e.p.` não corta a partida, número truncado e lance que falta | 4 commits | ✅ 2026-12-27 (branch `fase-120`) |
| 121 | Análise: o texto em SAN volta ao tempo de antes da Fase 116 | 1 commit | ✅ 2026-12-27 (branch `fase-121`) |
| 122 | Mutação do `parser.py` de volta acima de 80%: o workflow `Mutacao` falhava desde 26/12 | 1 commit | ✅ 2027-01-01 (branch `fase-122`) |

---

## Fase 14 — Rede de segurança e alavancas · ~3 dias

**Objetivo:** poder mexer em tudo o que vem depois sem medo e com medida.
É a fase que menos corrige o produto — e a que mais rende, porque todas as
outras dependem dela.

> **Concluída em 2026-11-09**, no branch `fase-14` (ainda não integrado ao `master`).
> R-001 → 6 commits por camada (`000a583`…`9f01d2f`), cada camada verificada num
> worktree limpo (core 251, services 404 e a suíte inteira 601 testes);
> R-002 → `a3c4aca`; R-011 → `2c4a24f`; R-009 → falso positivo (`94227a5`);
> R-010 → `2b1dcae`; R-006 → `e937272`; R-003 → `95eac17`; R-005 → `126d09e`;
> R-004 → `0f1570b`; R-008 → `2ad1c24`; R-007 → o commit desta nota.

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-001 | P | **Commitar os três meses de trabalho** em commits ordenados por subsistema (core → services → ui → OCR → testes/corpus → docs), cada um com a suíte verde naquele ponto. Ação do dono do repositório. | Q-01 | `git status` limpo exceto `pdf/` e `engine/`; `git log` com ≥ 6 commits novos; cada um passa `pytest` isolado. |
| R-002 | P | Higiene do repositório: tirar `.coverage` do índice; `.gitignore` ganha `.coverage`, `pdf/`, `engine/`, `*.plez.bak*`; apagar a cópia órfã `ui/search_dialog.py` e os diretórios vazios `core/` e `models/` da raiz. | Q-02 | `git ls-files` sem `.coverage`; `ls` da raiz sem `ui/ core/ models/`. |
| R-003 | P | Estabilizar o motor nos testes: `Limit(depth=…)` em vez de tempo; `popen_uci(path, timeout=30)`; uma sessão por classe de teste; marcador `slow`. Revisar se a linha da "celada" do Panov deve mesmo passar sem alerta (R-508). | Q-03 | 20 execuções seguidas de `test_stockfish_integration` sem falha com a CPU ocupada por outra suíte. |
| R-004 | M | **Construir a alavanca**: trazer `crapper`, `dryer` e `mutator` para `tools/quality/`, com alvo documentado no README e um job de CI **não bloqueante** que publica os três relatórios. O mutator ganha timeout por mutante (timeout = morto; a rodada de `layout.py` travou num laço infinito) e semente fixa. | auditoria §6 | `uv run python tools/quality/crapper.py` reproduz a tabela da auditoria §6.2; o job publica os artefatos. |
| R-005 | P | `sys.excepthook` + `threading.excepthook` + log rotativo em `app_data_dir()/logs/` (§3.1 SPEC); o hook tenta um snapshot de recuperação antes de mostrar o erro. **Não corrige nenhum achado** — torna os próximos visíveis e impede que custem o trabalho do usuário. A metade "`_in_flight` preso" do S-03 só fecha com R-303 (`WorkerFailed`). | S-03 (parcial) | Teste: exceção injetada num slot não mata o processo; o log tem o traceback; o snapshot existe. |
| R-006 | P | **Ganhos imediatos** — correções de uma linha, cada uma com seu teste: N-01 (cauda limitada no `NOT_A_MOVE_NUMBER_BEFORE`), N-09 (`½`→`1/2` antes do NFKC), L-17 (CRLF), N-15, L-09 (`_letter`), S-04 (métrica só em append). | N-01, N-09, L-17, N-15, L-09, S-04 | Cada reprodução da auditoria vira teste verde; 40 KB de descritiva normalizam em < 0,3 s (hoje 12,4 s). |
| R-007 | P | Atualizar o quadro de status do `ROADMAP.md` e uma nota em `ANALISE.md` apontando para a auditoria: "concluída" passa a significar "aceite verificado por teste". | Q-06 | Toda fase ✅ do `ROADMAP.md` cita o teste que prova seu aceite; a que não tiver passa a ⚠️ com link para o achado. |
| R-008 | M | **Subtrair antes de somar**: remover o código morto trazido do ChessVisionOFF (`save_checkpoint`, `describe_checkpoint`, `check_compatible`, `git_*`, `RecognitionOrigin`, `recheck_label`, `recognize_region`, `sample_pages`, caminhos de dataset, `atomic_io` se ficar sem uso, `save_sample`/`.dataset`). Prova: nenhum chamador (`grep` + teste de import de todos os módulos). | O-05, O-10 | Linhas de `chess_diagram_ocr/` caem; `python -c "import pgn_live_editor.chess_diagram_ocr.service"` com os extras; suíte verde. |
| R-009 | — | ~~Testes independentes de diretório~~ — **já atendido**: as fixtures resolvem `Trabalhos Salvos/` e `tests/corpus/` a partir do próprio arquivo; a falha da auditoria era do mutator, que não copiava `Trabalhos Salvos/` (corrigido na ferramenta). | auditoria §6.5 | Verificado em 2026-11-09: `pytest` rodado de `C:\` passa (10 testes, 33 subtestes). |
| R-010 | P | **Fixar as travas históricas antes de mexer em qualquer coisa**: testes de caracterização para a trava do D4 (`Kd5` nunca vira `d5`; distância máxima por tamanho; letra de peça e casa de destino preservadas), para a ordem "mais longo primeiro" das alternâncias de NAG (D20: `+-` vence `+`), para `normalizer.py:294` (número sem ponto que não é lance) e para o mapa de spans das reescritas. Sem isso, as refatorações das fases 16 e 20 podem desfazer correções antigas em silêncio. | Q-07, auditoria §6.3 | Re-aplicar as mutações da auditoria §6.3 (as do D4 incluídas) faz a suíte **falhar**; placar de `candidates.py` ≥ 70 % já nesta fase. |
| R-011 | P | Um só jeito de rodar os testes: README passa a `uv run pytest`; `unittest discover` deixa de ser documentado; o desvio de `PGN_LIVE_EDITOR_HOME` sai do `conftest.py` para um módulo importado por todo arquivo de teste (`tests/_isolation.py`), que **aborta** se o desvio não estiver ativo — vale para qualquer runner. CI troca `pip install -e` por `uv sync --frozen --extra dev` (o `uv.lock` passa a valer). | Q-08 | `python -m unittest discover -s tests` falha cedo com mensagem clara em vez de tocar o perfil real; CI usa o lockfile. |

> **Por que R-006 fica aqui e não na Fase 18:** N-01 torna o programa inutilizável
> num livro inteiro e a correção é uma linha. Esperar quatro fases por isso seria
> seguir o roadmap contra o usuário.

---

## Fase 15 — Não perder trabalho, parte 2 · ~1 semana

**Objetivo:** nenhuma sequência de cliques, crash, antivírus ou arquivo malformado
apaga trabalho. Ataca a premissa **P2** ("há um único estado de sessão") e **P3**
("gravar é renomear").

> **Concluída em 2026-11-10**, no branch `fase-15`. R-101 → `907b58d`;
> R-103 → `23ce6fa`; R-102 → `d0c0b93`; R-107 → `37650e7`; R-104 + R-105 →
> `28850c2`; R-106 → `43045f1`; R-108 → `e03b8fd`; R-109 → `88b2758`.
> Decisões tomadas na implementação: `meta.json`/`state.json` que não são objeto
> **abrem** com o texto e um aviso (só não ser ZIP, faltar `raw.txt` ou formato
> mais novo impedem); o alerta de caractere inválido é `INVALID_CHARACTER`,
> emitido pelo parser onde houver U+FFFD; `_switch_to` cancela o OCR de diagrama
> e o do PDF inteiro com os `cancel()` de hoje — o motor ainda não tem
> cancelamento (R-303).

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-101 | M | **Gravação durável única** (`services/durable_io.py`, §2.1): temporário no mesmo diretório → `flush`+`fsync` → `.bak` por **cópia** → `os.replace` com novas tentativas curtas em `PermissionError` → rotação só depois do sucesso. Todos os gravadores passam a usá-la. | S-02, S-15 | Testes: rename final falhando deixa o arquivo original intacto e os `.bak` inalterados; arquivo aberto por outro processo → erro claro, nenhuma rotação. `grep write_text services/` só no helper. |
| R-102 | M | **Recuperação v2** (§2.3): o snapshot guarda o *payload completo* do projeto, com versão, por instância (`recovery/<uuid>.json` + lock); restaurar = carregar a origem e sobrepor só o que mudou. | S-01/U-02, S-14 | Teste: crash → recuperar → salvar preserva cabeçalhos, dicionário, partidas concluídas e registros de diagrama; duas instâncias não apagam a recuperação uma da outra. |
| R-103 | M | **Carregadores com esquema** (§2.2) para `.plez`, preferências, `engine.json`, dicionário e snapshot: cada campo validado e coagido sozinho; qualquer erro vira `ProjectFormatError(ValueError)`; campo ruim volta ao padrão *daquele campo* e gera aviso. | S-05, S-06, S-07 | Teste paramétrico com cada campo de cada arquivo trocado por `null`, lista, string e número: nenhum `TypeError` escapa; as outras preferências sobrevivem. |
| R-104 | M | **`SessionController.reset(project)`** (§10): um único caminho para novo, abrir, abrir recente, importar, recuperar e fim do OCR de PDF. Zera ignorados, dicionário, PDF, cache de OCR, achados do motor; cancela workers (com o `cancel()`/`shutdown()` que existem hoje — R-303 os torna confiáveis depois, sem mudar esta interface); reconfigura **sem** reanalisar o texto antigo. | U-01, U-03, U-08 | Teste: abrir `.plez` com 9 decisões aceitas → 9 aceitas; importar depois de um projeto com dicionário → `Zf3` vira alerta, não `Nf3`. |
| R-105 | P | Portão único de descarte: todo caminho de R-104 passa por `_confirm_discard`. | U-03 | Teste: editar → "Abrir recente" → diálogo aparece; Cancelar mantém o texto. |
| R-106 | P | Fim do reconhecimento do PDF inteiro **pergunta** (substituir / novo projeto / cancelar) e, se substituir, faz numa única operação desfazível. | U-04 | Teste: depois de substituir, `Ctrl+Z` devolve o texto anterior. |
| R-107 | P | **Checar onde entra**: surrogates solitários nascem na colagem, na importação e no resultado de OCR — sanitizar nessas três fronteiras (troca por U+FFFD + alerta `INVALID_CHARACTER` com o span). O caminho de salvar ganha captura ampla com mensagem e log como **segunda** linha de defesa, nunca como a correção. | S-13 | Colar texto com U+D800 solto gera alerta e o texto salvo relê igual; teste que força exceção ao salvar mostra erro, processo vivo, texto em memória intacto. |
| R-108 | P | Recentes: projeto que sumiu do disco **não** é tirado da lista sem avisar (provável erro transitório de rede/OneDrive); aparece marcado. | S-02 | Teste: arquivo ausente → item cinza com dica, não removido. |
| R-109 | P | Reconhecimento de PDF inteiro grava página a página (append, JSONL) para que uma queda na página 300 não perca as 299 anteriores; distinguir "falhou o OCR" de "sem camada de texto". | S-15 | Teste com processo filho morto na página N: as N−1 primeiras estão no resultado; a página N tem o motivo real. |

---

## Fase 16 — Parar a corrupção silenciosa, parte 2 · ~1,5 semana

**Objetivo:** voltar a valer o aceite da Fase 2 — *nada some e nada muda de dono sem
o usuário ver*. Ataca a premissa **P4**: primeiro o teste-guia, depois a forma dos
dados, depois as três peças compartilhadas, e só então os casos individuais.

> **Concluída em 2026-11-10**, no branch `fase-16`. R-212 → `2ddff96` (teste-guia;
> as três marcas `@expectedFailure` saíram em `3f63b0a` e `d174e92`); R-213 → `3d0d2d4`;
> R-203 → `f661d84`; R-205 → `3f63b0a`; R-204 → `d174e92`; R-201 → `3659b93`;
> R-202 → `2c6650a`; R-206 → `1eb486c`; R-207 → `f69adf2`; R-208 → `4743d7a`;
> R-209 → `a1d1544`; R-210 → `f76ac8e`; R-211 → `8133862` (+ `1b14696`).
> Estresse final: 2.000 partidas aleatórias com prosa, zero lance perdido, zero prosa
> alterada, normalizador idempotente.
>
> Decisões e correções de rumo na implementação:
> - **R-208: a premissa "linha em branco é sempre quebra" estava errada.** O corpus do
>   Najdorf vem de um PDF que põe linha em branco entre *todas* as linhas, até no meio
>   de frase e de colchete. Ficou: linha em branco quebra; em texto de espaço duplo
>   (≥ 80 % dos pares separados), só duas ou mais seguidas.
> - `Variation` é uma lista com `anchor_after` e `span` (não um dataclass com `.moves`):
>   os ~60 usos que só percorrem os lances ficaram iguais.
> - `MoveExtent` virou duas funções sobre o `MoveNode` (`nag_end_of`, `move_end`), porque
>   o comentário do lance só se acha no texto.
> - R-207: o `set_board_fen` ainda existe uma vez, na posição inicial da partida; o que
>   saiu foi o das variantes.
> - Achados novos do mesmo tipo, fechados junto: parênteses só com prosa ou comentário
>   sumiam (`EMPTY_VARIATION`), trecho só de prosa virava `*` (`PROSE_WITHOUT_MOVES`),
>   `KtxBPch` era recusado já no filtro do tokenizador, re-ancorar tinha o mesmo defeito
>   do N-06, e o L-16 era pior que o registrado (`[%cal Ge4]` saía `{[%cal Ge4}`).
> - Medido: prosa longa no parser, 400 mil palavras, de 333 s para 0,26 s.

### 16a — O teste-guia, a forma dos dados e as peças compartilhadas (fazer primeiro)

| Item | Tam. | O quê | Achados que caem juntos | Aceite verificável |
|---|---|---|---|---|
| R-212 | M | **Teste de propriedade-guia** (Hypothesis), escrito antes de tudo na fase: *todo token com cara de lance termina como lance, alerta ou comentário explícito — nunca desaparece*; *nenhum caractere de prosa muda* (pontuação incluída); *normalizar duas vezes = uma vez*. **Falha hoje** (N-02, N-04, N-09) e passa no fim da fase. Os casos N- e L- entram como exemplos fixos. `hypothesis` entra no extra `dev`. | SPEC 7.8, N-02, N-04, N-09 | No primeiro commit da fase o teste existe e **falha** com os três exemplos; no último, passa com 200 exemplos gerados no CI. |
| R-213 | M | **`Variation` dataclass** (§5.7) no lugar das três listas paralelas do `MoveNode`, com um padrão único de `anchor_after`. Fica aqui (e não na R-603) porque R-202 e R-203 mexem no mesmo `MoveNode`: mudar a forma uma vez só. | §5.7, N-06 | `grep anchor_after` só lê `Variation.anchor_after`; corpus byte a byte igual antes e depois. |
| R-201 | M | **Um scanner de delimitadores** (`core/delimiters.py`, §5.1) derivado de `COMMENT_RE`/`comment_span_end`: comentários, variantes, colchetes de comando (`[%cal]`), com suporte a comentário multilinha. `check_balance`, `scope_end`, `find_enclosing_delimiter`, `normalize_diagram_marks`, `_brackets_to_parens` e as prévias passam a consultá-lo. | N-07, L-16, (N-12 parcial) | Os 4 casos de N-07 e o L-16 viram testes verdes; nenhuma outra função de `core/` procura `{`/`}` por conta própria (`grep` só acha o scanner e o renderizador). |
| R-202 | M | **`MoveExtent`** no `MoveNode` (§5.2): `number_span`, `san_span`, `nag_end`, `own_comment_span`. Todo gesto de edição que precisa de "o fim do lance" usa só isso. | N-05, N-06, N-08, N-14 | Os exemplos da auditoria viram testes verdes; `san_end_index` só é lido dentro de `MoveExtent`. |
| R-203 | M | **Acumulador de comentários do parser** (§5.3): uma lista de partes e um índice de fronteira por lance/variante, unidos uma vez no fim. Some a lista paralela. | N-03, N-16 | `{A}` preservado no exemplo; 600 mil tokens de prosa em < 1 s. |

### 16b — Casos que não cabem nas peças

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-204 | M | **Citação (referência retroativa)** (§5.4): a coleta para no primeiro número de lance que retoma a sequência atual ou no primeiro lance legal no tabuleiro corrente; sempre gera alerta `CITATION_COLLECTED` com o trecho. | N-02 | O exemplo da auditoria preserva `3. Bb5 a6 4. Ba4 Nf6` na linha principal e mostra um alerta. |
| R-205 | P | Tokenizador preserva o valor e o span originais quando um candidato a lance é reclassificado como TEXT. | N-04 | `This is good. Black is fine.` chega igual ao PGN. |
| R-206 | P | Contexto dos aliases de NAG `„ ‚ ƒ ‰`: só valem colados ao fim de um lance. | N-10 | `Nf3 „gute Idee“` → `Nf3 {„gute Idee“}`; `Nf3‚` continua virando NAG. |
| R-207 | M | **Histórico preservado nas variantes** (§5.5): causa raiz de L-02 é o parser guardar FEN (`set_board_fen`) ao abrir/fechar variante, o que zera `move_stack`. Guardar `board.copy(stack=True)` no lugar do FEN — um ponto só, e qualquer consumidor que dependa de histórico passa a funcionar. Junto: guarda de caixa da descritiva aplicada depois de `prepare_token`. | L-01, L-02 | `Kt-KB3`, `Q-R5ch`, `PxPe.p.` reconhecidos; `7.KN-B3` dá o mesmo lance com ou sem variante antes; `grep set_board_fen core/parser.py` vazio. |
| R-208 | P | Linha em branco é **sempre** quebra de parágrafo em `join_wrapped_lines` e em `paste_cleanup` (inclusive linha só de espaços); resultados e linhas de lance nunca são "repetidas" a remover. | L-03, N-11 | Os dois exemplos da auditoria preservam a regressão e os três `1-0`. |
| R-209 | P | Alertas para o que hoje some: NAG sem lance (`DANGLING_NAG`), `(` não fechado no fim (`UNCLOSED_VARIATION`). | N-12 | Os dois exemplos geram alerta. |
| R-210 | P | `reanchor_variation` sobre lance inválido devolve resultado de "não foi possível" em vez de exceção; `text_insertion` usa o número do último token, não `endswith`. | N-13, N-15 | Testes da auditoria. |
| R-211 | P | Regressão de livro emite `(` depois do lance **repetido** (PGN padrão), sem depender do re-ancoramento tolerante. | L-18 | PGN exportado lido por `python-chess` com a mesma árvore. |

---

## Fase 17 — Coerência assíncrona · ~1,5 semana

**Objetivo:** nenhum resultado é aplicado sem provar que pertence ao estado atual.
Ataca a premissa **P1**. As peças centrais (revisão do documento, registro tipado,
reconciliação) vêm antes dos casos.

> **Concluída em 2026-11-11**, no branch `fase-17`. R-301 → `a967881`; R-302a → `f6b14d3`;
> R-302b → `915e405`; R-302 → `6237d0f`; R-303 → `ea66b08`; R-304 → `364d0b1`;
> R-305 → `6c23fd2`; R-306 → `b1b78fc`; R-307 → `65eb4d4`; R-308 → `7ee1c38`.
> Cada commit traz o teste que falhava antes; suíte final 815 testes.
>
> Decisões e correções de rumo na implementação:
> - **R-301:** a `DocumentRevision` ficou só como `generation` no `AsyncParser` (sobe em
>   `schedule`, `configure` e `parse_now`) e carimbada na `DocumentAnalysis`; o hash de
>   configuração não fez falta, porque `configure` já invalida a geração. No editor, a
>   guarda do cursor (U-09) compara `analysis.raw_text` com o texto da tela: o
>   `document().revision()` do Qt **também sobe com o realce**, e não serve de carimbo.
> - **R-302b: `SequenceMatcher` no trecho inteiro travava a UI** — 20 s num "substituir
>   todos" de um livro de 8 000 lances. Ficou um diff estilo *patience* (âncoras nos
>   tokens únicos, `SequenceMatcher` só em lacunas pequenas): 0,14 s. E o `replace` de
>   tamanho igual **não** transfere a decisão (um `Xg6` não herda a decisão sobre `Xf6`).
>   SPEC_V3 §6.2 atualizada.
> - **R-302:** o `SpanRef` guarda o texto de origem (a análise já o tem, sem cópia) e
>   relocaliza pelo maior prefixo/sufixo comuns; edição encostada ou dentro do trecho
>   é recusada com aviso. Os gestos estruturais reanalisam antes de ler a árvore
>   (`ensure_current_analysis`). O mesmo defeito do U-15 (seleção por linha) estava
>   também na **fila de revisão**, e foi fechado junto.
> - **R-303:** um pedido novo pede ao que está rodando que pare (`CancelToken`), em vez
>   de só esperar; o OCR de texto do PDF ganhou **dois** hosts (página da tela e
>   intervalo), no lugar de uma thread multiplexada por ids negativos.
> - **R-304:** verificado pelo ponto de entrada do pacote (o filho não carrega
>   `PyQt6.QtWidgets`); o executável do PyInstaller **não** foi gerado nesta rodada.
> - **R-306:** se o ponto do cursor do pedido foi editado, o lote entra no cursor atual.
> - **R-307:** em vez de guarda por revisão, um `edited_signal` do editor que só sai por
>   edição de verdade; a janela escuta ele no lugar do `textChanged`.

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-301 | M | **`DocumentRevision`** (§4.1): `(generation, text_hash, config_hash)`. Todo pedido carimba; todo resultado volta carimbado; quem recebe compara e descarta o que não confere. `parse_now`, `configure` e qualquer edição incrementam `generation`. | S-12/U-06, U-09 | Teste do agente U-06: alerta ignorado não volta; 18 teclas no fim de uma partida → 0 `parse_now` síncronos. |
| R-302a | M | **`RecognitionRecord` tipado + `ReviewAction` enum** (§6.1): `altered` derivado da decisão; `comment_text` só existe em `COMMENTED`; dicionários crus só na fronteira de (de)serialização. | L-10, L-15 | `mypy --strict` no módulo; construir `COMMENTED` sem `comment_text`, ou `ACCEPTED` com `decision` vazia, levanta `ValueError` (teste); filtro "alterados" acha a decisão `Qh5`. |
| R-302b | M | **Reconciliação por alinhamento** (§6.2): `difflib.SequenceMatcher` sobre a sequência de tokens antiga × nova; uma decisão vai para no máximo um token; o que não alinha vira "órfão" visível. | L-04, U-01 | Cenário `Qz9…Qz9` da auditoria: decisões continuam nos tokens certos; nenhuma decisão aplicada duas vezes. |
| R-302 | M | **`SpanRef` verificado** (§4.2) — depende de R-302a/b para relocalizar: aceitar/comentar/revisar/gestos estruturais conferem `text[start:end] == raw_text` na revisão atual; se não conferir, reanalisam e relocalizam pelo `RecognitionRecord`; se ainda não achar, avisam. | U-05, U-15 | `5.O-O Be7` permanece intacto no cenário da auditoria. |
| R-303 | G | **`WorkerHost`** (§4.3) — uma classe só para o encanamento que hoje está copiado cinco vezes: fila de 1 com substituição, cancelamento cooperativo, `kill` do subprocesso, nunca `deleteLater` em thread viva, `busy` ligado ao `request_id` corrente, `WorkerFailed` em vez de exceção crua. Migrar parse, motor, OCR de diagrama, OCR de PDF inteiro e OCR de página. | S-03 (resto), S-08, S-09, U-14, dryer família 1 | Fechar a janela no meio de cada tipo de trabalho: sem crash em 50 repetições; 4 pedidos de varredura → 1 varredura executada; exceção injetada no parse → análise ao vivo continua funcionando. |
| R-304 | M | **Subprocesso que funciona congelado** (§4.4): subcomandos `--worker diagram-ocr` / `--worker full-pdf` despachados em `__main__` antes de criar `QApplication`; `stdout=DEVNULL`, `stderr` guardado (últimos 4 KB) para a mensagem de erro. | S-10, S-11 | No exe do PyInstaller, ler diagrama funciona e não abre segunda janela; filho que escreve 1 MB em stdout termina. |
| R-305 | P | PDF: `open_pdf` zera cache e incrementa o id de OCR; troca de página com guarda `_loading` (um só `page_changed`). | U-11, U-12 | Testes da auditoria. |
| R-306 | P | Resultado de diagrama guarda o **destino** (projeto, PDF, página, posição) no pedido; se o destino mudou, pergunta em vez de inserir no cursor atual. | U-14 | Teste: trocar de PDF com OCR em andamento → nada inserido sem confirmação. |
| R-307 | P | Higiene do editor: `rehighlightBlock` não conta como edição (guarda + `document().revision()`); `_delimiter_cache` com LRU de 256; `load_document_text` desarma o timer. | U-07, U-10 | 300 teclas → cache ≤ 256; abrir projeto = 1 análise, não 2. |
| R-308 | P | Vazamentos de Qt: menus de contexto com `WA_DeleteOnClose`/`deleteLater`; ações de recentes parentadas ao menu; `games_panel` sem `clear()` reentrante. | U-13, U-15 | Contagem de `findChildren(QMenu)` estável após 20 cliques. |

---

## Fase 18 — Escala de livro: desempenho · ~4 dias

**Objetivo:** um livro de 1 MB é editável; nenhuma tecla custa mais que um quadro.

> **Concluída em 2026-11-11**, no branch `fase-18`. R-403 → `c8f289c`; R-401 → `b37a9f3`,
> `4426448`, `f9d2835`, `f955a0d`, `e246ddc` e o benchmark em `c26dd26`; R-404 → `11da32b`
> (+ `a2bb089`, `dac0857`); R-402 → `ecd3574`; R-405 → `4d40aea`; mais `4c98a30` (achado
> no caminho) e `d293963` (tipo). Saída de 373 partidas (corpus + livros sintéticos em
> descritiva e SAN, com citações e lances ilegais) idêntica antes/depois de cada
> mudança do núcleo.
>
> Medido na máquina de referência (livros de 1 MB): **abrir projeto 10,5 s → 0,55–0,9 s**;
> SAN 54 s → ~10 s e descritiva 21 s → ~14 s para analisar o livro inteiro; 500 variantes
> num jogo 3,24 s → 0,29 s; normalizar 1 MB 3,2 s → 0,6 s; métrica 0,61 ms → < 0,05 ms;
> por tecla p95 76 ms → ~20 ms e máximo 760 ms → ~65 ms (mediana 1,4 ms).
>
> Decisões e correções de rumo:
> - **O orçamento de 3 s para 1 MB estava errado** — escrito sem medir. Só interpretar e
>   jogar os 141 mil lances do livro SAN custa 1,4 s no python-chess (o leitor estrito
>   dele leva 2,5 s), e o analisador tolerante faz mais por lance. A SPEC §8 passou a
>   16 s (descritiva) e 12 s (SAN), com o motivo. O que o usuário sente deixou de
>   depender disso: **abrir analisa só a partida do cursor** e o resto do livro é
>   preenchido em segundo plano, em fatias canceláveis.
> - **O GIL era metade do problema da digitação.** A análise em Python na thread de
>   fundo fazia a interface esperar até 5 ms a cada chamada ao Qt; o programa roda com
>   `sys.setswitchinterval(0,5 ms)`. Mesmo assim o p95 (~20 ms) e o máximo (~65 ms) por
>   tecla ficaram **acima do orçamento estrito** (16 e 50 ms), dentro da margem de 2×
>   que o teste aceita. Fechar isso de vez pede tirar a análise do processo (Fase 20+).
> - Achado no caminho: o cache de **resumos** tinha o limite do de árvores (64) — num
>   livro maior, a lista de partidas e o realce perdiam quase todas logo depois.
> - Achado no caminho: com trabalho em segundo plano rodando, apagar o dono do
>   `WorkerHost` sem `shutdown()` abortava o processo (`4c98a30`).
> - Em documento grande (> 200 mil caracteres), o realce cobre só as partidas perto da
>   área visível e acompanha a rolagem.
> - R-402: o aceite "nenhuma função > 10 % do perfil" não cabe ao pé da letra — sobra o
>   trabalho essencial dividido entre a busca da regex (17 %), a lista de spans (16 %) e
>   a substituição (15 %); nenhum ponto quadrático.

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-401 | M | **Orçamentos em teste** (§8; a máquina de referência é a do dono, com CPU e RAM gravadas no relatório): `normalize`+`tokenize`+`parse` de 1 MB de descritiva < 3 s; trabalho na thread da UI por tecla < 16 ms (p95); abrir projeto de 1 MB < 2 s. Teste de benchmark marcado `slow`, falha se passar do orçamento em 2×. | N-01, N-16 | Benchmark verde na máquina de referência; tempo registrado no relatório do CI. |
| R-402 | M | Normalizador com regiões de comentário calculadas **uma vez** e passadas às ~10 passadas (§5.6); nenhuma regex sobre prefixo não limitado. | N-01 | `grep "whole\[:"` vazio; perfil sem função > 10 % do tempo. |
| R-403 | M | Ancoragem de variante sem replay completo: cache de posição por nó (tabuleiro por ply, aproveitando a R-207) reaproveitado entre variantes. | N-16 | 500 variantes num jogo de 40 lances: < 1 s. |
| R-404 | P | Observabilidade fora do caminho quente: métricas acumuladas em memória e gravadas em append a cada N segundos por thread de fundo; rotação por tamanho. | S-04 | `analyze` com métrica ≤ 1,1 × sem métrica. |
| R-405 | P | Importar o serviço de OCR sem custo de 20 s a frio: `import pymupdf`, imports pesados só na primeira leitura, aquecimento opcional em segundo plano após a janela abrir. | O-11 | Janela abre no mesmo tempo com e sem o extra instalado. |

---

## Correções da auditoria de 2026-12-03 (fora das fases)

**Origem:** uma varredura do programa inteiro em quatro frentes (core, services, interface,
OCR de diagramas + saúde dos testes), procurando só o que as fases 19–22 ainda não
listavam. Cada achado foi reproduzido antes de virar correção, e cada correção tem um
teste que falha sem ela. Os ids `D-` são desta auditoria.

> **Concluída em 2026-12-04**, já na `master` (enviada ao `origin`). Suíte 833 → 887
> testes (+3 que só rodam com o extra de OCR), em ~30 s. Produção: cerca de 1.100 linhas
> a menos.

### Prioridade 1 — resultado errado ou trabalho perdido

| Id | Achado | Correção | Commit |
|---|---|---|---|
| D-01 | Em português, o conserto de "erro de digitação" lia a continuação como SAN inglês (`Re6` = rei lido como torre) e trocava um lance certo: `13. g3 d4 14. f3 Re6` → `13. g3 g5`, com um `info` só. Fuzz: 4 de 400 partidas erradas. | Desiste quando a continuação não é SAN inglês sem ambiguidade. | `5758552` |
| D-02 | A volta da partida depois de citação (N-02/R-204) só funcionava em inglês: `Compare 1. d4 d5 3. Cg5…` engolia o resto. | `_resumes_game` lê o lance no idioma do livro. | `5758552` |
| D-03 | Promoção localizada (`b8=D`, `b8=T`) nunca era lida: o tokenizador partia em `b8` + NAG `=`. | Token inteiro vai ao resolvedor, que traduz a peça depois do `=`. | `5758552` |
| D-04 | Salvar que falha esquecia o trabalho: `_is_dirty()` virava False e fechar apagava a recuperação. | O texto antigo volta ao projeto quando a gravação falha. | `255dd73` |
| D-05 | O autosave ignorava o que não é texto (partidas concluídas, ignorados, decisões de revisão). | Marcar sujo avança uma geração; o autosave grava quando texto ou geração mudam. | `255dd73` |
| D-06 | Motor que ignora `quit` ficava órfão (processo e thread). | `close()` chama `engine.close()` no `finally`. | `37947b6` |
| D-07 | O motor escolhido no menu voltava a vazio ao reabrir (duas fontes de verdade). | O caminho vai também para as preferências. | `37947b6` |
| D-08 | O aviso "o PDF associado foi alterado" nunca aparecia: abrir o PDF já gravava o hash novo. | O hash salvo é lido antes de abrir. | `379bbc8` |
| D-09 | O resultado do "PDF inteiro" ia para o PDF aberto na chegada, não para o lido; Cancelar no "salvar?" descartava o OCR. | A janela guarda o PDF pedido; desistir volta à pergunta de destino. | `379bbc8` |

Teste-guia novo: a propriedade "nenhum lance some" (R-212) também roda com o livro em
português — teria pegado D-01 a D-03.

### Prioridades 2 e 3 — o que o usuário sente, limpeza e testes

| Id | Achado | Correção | Commit |
|---|---|---|---|
| D-10 | Busca, exportação e relatório paravam a janela 9–19 s num livro de 1 MB, sem cursor de espera; a busca de texto esperava uma análise que não usa. | Cursor de espera; análise do livro guardada até texto ou `ParseConfig` mudarem; a busca só analisa no modo que precisa. Busca de texto 17–19 s → 0,02 s; relatório 7–9 s → 0,04 s; exportar 11–15 s → 4,1 s. | `6f67d23` |
| D-11 | Atalhos que não disparavam: F10 em duas ações; Ctrl+Enter ambíguo no painel de PDF; Ctrl+F invertia o tabuleiro. | Atalhos únicos (fila → Shift+F9; Ctrl+F busca; inverter → Ctrl+Alt+F), com teste de unicidade. | `6f67d23` |
| D-12 | "Ignorar" não tinha volta nem explicava o alcance. | Dica no botão; Revisão > "Textos ignorados…". | `6f67d23` |
| D-13 | "*" falso depois de diálogo cancelado e ausente depois de revisar diagramas; F10/F9 desfeitos pela janela; diálogos de arquivo em `Path.cwd()`; rótulos em inglês e sem acento; paleta de símbolos recriada a cada abertura. | Corrigidos um a um em `ui/`, 27 testes em `tests/test_ui_polish.py`. | `6f67d23` |
| D-14 | A vez de jogar do diagrama ignorava o lance da legenda (`64...Kd7?`): 21 de 61 diagramas com as brancas por padrão. | Fonte `caption-move` entre texto explícito e legalidade; o FEN ganha o número do lance. 21 → 0 discordâncias. Adianta parte da R-506. | `d83e4bb` |
| D-15 | Timeout de subprocesso aparecia como "terminou com erro"; exceção em outra thread lia o documento e criava janela fora da thread principal; acima de 50 mil partidas o preenchimento recomeçava para sempre. | "tempo esgotado (N s)"; relay por sinal enfileirado; sem preenchimento acima do limite. | `d5a8358` |
| D-16 | Código sem chamador: `core/pdf_import.py`, o OCR de legenda S-43 inteiro (`caption_reader`, `procedencias.py`), `preprocess.py`, ~30 funções em core, services e `chess_diagram_ocr`. | Removido; OCR real idêntico byte a byte em 79 diagramas antes e depois. | `d5a8358`, `d83e4bb` |
| D-17 | Teste de razão de métricas intermitente (4 falhas em 18); teste de prosa longa gastava 2,4 s fora do cronômetro. | O primeiro sai (o custo absoluto já é medido); o segundo compara 10 mil × 40 mil palavras em 0,5 s. | `d5a8358` |

### O que ficou aberto

- **Primeira análise do livro inteiro** ainda leva ~7 s na thread da interface (agora com
  cursor de espera). Tirá-la dali é trabalho de `services/` — vai com a Fase 20.
- **Exportar** ainda leva ~4 s: é a conferência de ida e volta em
  `export_service.build_book_pgn`.
- **`tests/test_preferences.py`** não confere mais que a faixa de alertas inteira é salva e
  restaurada com o layout (passa porque a janela não é mostrada).
- **Premissa descartada:** "diálogos modais nunca são liberados" vinha de testes que
  trocavam `exec` por mock; o `exec()` real libera ao fechar. Só a paleta vazava.

---

## Fase 19 — Proveniência de diagramas e relatórios · ~4 dias

**Objetivo:** cumprir de fato a SPEC 7.1–7.3 e a Fase 9: cada diagrama diz de onde
veio cada parte do FEN, e os relatórios contam o que de fato existe. (O registro
tipado e a reconciliação por alinhamento foram para a Fase 17 — R-302a/b —
porque o `SpanRef` depende deles para relocalizar.) **Pré-requisito:** R-701, para
não refatorar um subsistema com 0 % de cobertura.

> **Concluída em 2026-12-04**, no branch `fase-19`. R-701 → `7b948e6`; R-503 → `313f30a`;
> R-507 → `6cd0b64` + `a6404af`; R-508 → `d6f1202` + `1a7594e`; R-504 → `7f38574`;
> R-506 → `1916805`; R-505 → `02933a6`. Cada commit passa a suíte sozinho (R-504 e R-506
> conferidos numa worktree limpa, porque foram feitos em paralelo).
>
> Medido:
> - **Cobertura de `chess_diagram_ocr/`: 0 → 90 %** no job novo `diagram-ocr` (piso 60 %),
>   com PDFs sintéticos gerados na hora; 14 de 14 mutantes morrem.
> - **Um FEN só:** 13 diagramas de 5 livros lidos pelo serviço, pelo adaptador e pelo
>   subprocesso do editor saem iguais, e iguais depois de salvar e reabrir o `.plez`.
> - **`□` fora do exercício:** nos 5 livros de `pdf/` (2 588 diagramas) nenhum muda de lado;
>   no acervo inteiro (140 PDFs, 1,25 milhão de linhas) as 6 195 decisões por frase são
>   idênticas e só 69 linhas de ruído de tabuleiro escaneado (`■mm`) deixam de decidir.
> - **Política de revisão:** pendentes 35 → 2 101 de 2 588. São 2 076 só por "lado a jogar
>   incerto" (o livro não diz de quem é a vez e a legalidade não decide); sem essa regra
>   seriam 25. O caso do O-02 (PART_2, p. 10) deixa de sair aceito.
> - **Motor:** a linha da celada do Panov dá 0 alertas e 1 info.
>
> Decisões e correções de rumo:
> - **Limiares medidos, não chutados:** confiança fica em 0,80 (as 5 leituras entre 0,80 e
>   0,90 estavam todas certas; o adaptador usava 0,90). Margem de orientação mínima 0,10 (a
>   menor entre leituras confiantes é 0,111; as 12 leituras giradas 180° eram lixo e ficam
>   abaixo). `uncertain_squares` saiu como motivo: era exatamente `min_conf < 0,90`.
> - **Origens do lado a jogar** de fato emitidas: `text`, `symbol`, `text-page-scope`,
>   `caption-move`, `legality`, `impossible` (O-08: os dois reis em xeque), `default`, e
>   `manual` depois da revisão. A SPEC §6.3 listava `pattern`, que ninguém emite: o lugar
>   dele é o `caption-move` da D-14.
> - **Roque inferido** fica na proveniência com `-` no FEN; o diálogo de revisão tem uma
>   caixa para confirmá-lo.
> - **Modelo de fora** só carrega com o sha256 confirmado em `PGN_DIAGRAM_OCR_MODEL_SHA256`;
>   sem isso a mensagem traz o valor a conferir.
> - Achados no caminho: o diálogo de revisão de diagrama quebrava ao abrir (`.decode` numa
>   `str`); a revisão por clique editava uma cópia do registro; o diálogo perdia o número do
>   lance ao devolver o FEN.
>
> O que ficou aberto:
> - **A fila de diagramas virou quase só "lado a jogar incerto"** (81 % dos diagramas). Falta
>   uma ação em lote para aceitar o lado assumido nas linhas filtradas, e um filtro por motivo;
>   até lá o aviso de pendências na exportação aparece em quase todo projeto.
> - **Prosa lida como legenda:** nestes livros a prosa vem em blocos curtos e passa por
>   legenda ("Otherwise Black plays ...Kf6."). Já era assim; corrigir pede separar legenda de
>   prosa em `pdf_text` e medir contra um gabarito.
> - O relatório de qualidade não diz quantas cascatas omitiu; a marca de cascata se perde
>   depois de uma correção provisória.
> - O job `diagram-ocr` ainda não rodou no GitHub; o `uv.lock` traz o torch com CUDA (alguns
>   GB no primeiro download).

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-503 | P | Diff de projeto e relatório de qualidade sobre registros tipados: chave estável, mudança de texto detectada, deduplicação por span, cascatas filtradas. | L-11, L-12 | 1 lance ruim + 2 ambíguos = "1 erro, 2 avisos"; edição sem decisão humana = "0 decisões adicionadas". |
| R-504 | M | **`DiagramProvenance`** (§6.3) carregada do serviço até o `.plez`: FEN canônico único, origem do lado a jogar, origem do roque, casas reparadas, confiança por casa, sha256 + arquitetura do modelo. O adaptador para de reconstruir FEN. | O-02, O-03, O-04, O-09, O-12 | O `.plez` guarda os campos (margem de orientação **com sinal**, avisos de detecção); o FEN do adaptador = o FEN do serviço. |
| R-505 | P | **Política de revisão numa função só** (§6.4): baixa confiança, ilegal, rei ausente, orientação ambígua, lado `default`/conflitante, roque inferido, casas reparadas → `needs_review`. | O-02, O-08 | Tabela de casos da SPEC vira teste paramétrico. |
| R-506 | P | Vocabulário de "quem joga" num módulo compartilhado (`core/side_to_move.py`) com padrões ancorados; `□` só vale no formato de exercício; texto explícito vence símbolo; teste cruzado com `nag_table`. Já feito: o lance numerado da legenda decide a vez (D-14, `semantics.py`, fonte `caption-move`). | O-01 | `Black to move □` → pretas; `23...Rxe5□` não decide lado. |
| R-507 | P | Carga do modelo: `weights_only=True` sem fallback; sha256 conferido para o modelo embutido; caminho vindo de env/UI exige confirmação. | O-07 | Teste: checkpoint com pickle malicioso é recusado. |
| R-508 | P | Motor: "erro do jogador mostrado pelo livro" vira `info` (`PLAYER_ERROR_SHOWN`), não alerta; a regra fica num lugar só junto de `SUSPECT_BLUNDER`. | Q-03 | Linha da celada do Panov: 0 alertas, 1 info. |

---

## Fase 20 — Make it Right: estrutura · ~2 semanas, em fatias

**Objetivo:** que o próximo bug custe uma função, não uma caçada. Cada fatia é um
*refactoring* clássico: fixar o comportamento → mudar a estrutura → provar que nada
mudou (suíte + corpus + mutação no módulo tocado).

> **Concluída em 2026-12-04**, no branch `fase-20` (37 commits, cada um com a suíte verde
> numa worktree limpa). R-603 → `e6ea1cf`; R-606 → `791361a`; R-604 → `9912149`;
> R-607 → `cae93ef`..`6fbb012` (17 commits, um por módulo); R-608 → `db1d6ef`;
> R-602 → `f537c50`; R-601 → `753233e`, `25b3c78`..`28ee640` (10 commits);
> R-605 → `ad72bd7` + `d27cd9e` (`Controller.save_via_dialog`, `EditCommands.apply(op)`).
> Correções achadas no caminho, cada uma em commit próprio: fila de diagramas com filtro
> por motivo e lado decidido em lote (`d07e2f6`); diagrama revisado reescreve o próprio
> bloco no texto (`0c6ccdb`); exportação relata a partida que o python-chess não relê
> (`705101a`); importação de livro travava com rótulo logo depois de separador
> (`3352a79`); o gerador de PGN escrevia lances e variantes onde o python-chess não lê
> (`3407af6`).
>
> Medido:
> - **Tamanho:** `main_window.py` 2 437 → 251 linhas, 13 controladores em `ui/controllers/`
>   (maior: 365); `editor_panel.py` 1 365 → 354, 7 módulos em `ui/editor/` (maior: 374).
>   `rg "window\._" tests` dá 0: os testes dirigem a janela por `tests/window_driver.py`.
> - **CRAP em `core/`:** 51 → 5 funções ≥ 10, todas em `move_tree.py` e todas com 100 % de
>   cobertura: o que sobra é complexidade pura (`render_game_movetext` cc 23,
>   `render_game_html` 20, `render_move` 14, `pgn_line` 13, `render_game_pgn` 10). Ficam
>   como exceção até a divisão do escritor (ver abaixo).
> - **Duplicação (dryer ≥ 0,8 no pacote):** 51 → 29 pares; as famílias 2–6 da auditoria
>   saíram (árvore, salvar, comando de texto, json, tabuleiro).
> - **Mutação exaustiva nos 14 módulos da R-607:** sobreviventes 550 → 439; nenhum módulo
>   ganhou sobrevivente. Maiores ganhos: `search` 34 → 79 %, `paste_cleanup` 57 → 79 %,
>   `review_queue` 74 → 97 %, `tokenizer` 67 → 77 %, `descriptive` 57 → 66 %. `parser`
>   (R-603) 63,1 → 66,1 % sem teste novo.
> - **Nada mudou onde não devia:** parser idêntico byte a byte em corpus, livros de 1 MB,
>   24 047 entradas de PDF e 6 000 trechos mutados (o fuzz pegou duas quebras que o corpus
>   não pegava); as três vistas da árvore idênticas em 12,7 mil partidas; o editor novo
>   igual ao antigo em 1 777 passos de um harness de equivalência; 80 ações de menu iguais
>   no fim da R-601.
> - **Tempo:** dentro do ruído. Pipeline descritiva 9,92 × 10,07 s (faixas se sobrepõem),
>   SAN 7,21 × 7,21 s; conversão de 5 PDFs reais 1,00 → 0,88 s; benchmarks lentos da
>   Fase 18 passam.
> - **Gerador de PGN:** em 12 665 partidas, exceções do leitor 5 → 0 e lances relidos no
>   lugar 204 067 → 246 207 de 247 667; os 1 460 restantes vêm de FENs que o python-chess
>   recusa. Suíte: 1 250 testes (cobertura de `core/` medida no HEAD).
> - **Fila de diagramas:** pendentes 2 101 → 25 nos 2 588 registros reais, com um clique.
>
> Decisões:
> - **Preferências ficam no SQLite** (R-103): o `json_store` cobre dicionário e motor. A
>   SPEC §2.2 ainda fala em `preferences.json` e precisa ser alinhada.
> - **Lance não reconhecido vira comentário no lugar** (`{1. a5}`) e não avança a posição;
>   variantes que sobram no fim da linha viram a continuação. A regra está num lugar só,
>   `move_tree.pgn_line`, usada pelo escritor e pela conferência da exportação.
> - **A agente da R-607 mexeu em `core/diagram_text.py`** (fora do escopo pedido) porque
>   tinha CRAP 13; aceito em commit próprio (`6fbb012`).
>
> O que ficou aberto:
> - **532 partidas de um projeto real** têm FEN que o python-chess recusa (vez `em`, peças
>   `x`, linhas de 7 colunas), e a exportação de livro não roda `validate_pgn_headers`.
> - ~~"Rejeitar"/"Ignorar" gravam `DiagramOCRReview "0"`~~ (corrigido na Fase 21, `88b9659`); projetos revisados antes de
>   `0c6ccdb` guardam blocos velhos; Ctrl+Z desfaz a sincronia do texto mas não o registro.
> - ~~Duplo clique num diagrama escreve o FEN na partida sob o cursor~~ — corrigido na Fase 21 (`54e33e4`).
> - ~~`text_ops.move_number_for` pode usar `MoveNode.parent_move_identity()` (mesmo PGN, mais
>   rápido).~~ Fase 25 (`0105c83`).
> - ~~**`move_tree.py` acima de CRAP 10:** os cinco renderizadores repetem a mesma decisão
>   por nó (comentário, NAG, variante, número de lance); dividir pede um visitante comum,
>   com o harness da R-604 como prova.~~ Feito na R-905 (`8be2fd6`).
> - O teclado tem p95 de ~18–20 ms contra o orçamento de 16 ms (dentro de 2×).

| Item | Tam. | O quê | Fonte | Aceite verificável |
|---|---|---|---|---|
| R-601 | G | **Decompor `main_window.py`** (2111 linhas) em controladores: `menus`, `session_controller` (R-104), `review_controller`, `book_controller`, `pdf_diagram_controller`, `edit_commands`, `view_settings`, `engine_controller`, `report_export_controller` (§10.2). A janela só compõe. | U-*, dryer 3–4 | `main_window.py` < 400 linhas; nenhum controlador > 400. Antes de mover código, os testes de UI passam a dirigir a janela só por ações e sinais públicos (em 2026-12-04, 15 arquivos de teste tocam 40 membros privados da `MainWindow`: `rg -o "window\._\w+" tests`); depois disso, sem alteração durante a decomposição. |
| R-602 | G | **Decompor `editor_panel.py`** (1168): `pgn_text_edit`, `analysis_binder` (R-301), `edit_operations`, `highlighting` (R-307), `cursor_context`, `symbol_palette_dialog`. | U-07, U-09, U-10 | idem, < 400 linhas por módulo. |
| R-603 | G | **`TolerantParser.parse`** (cc 34) em manipuladores por tipo de token sobre um objeto de estado; a pilha de 6-tuplas vira `Frame` dataclass (a `Variation` já veio na R-213). | N-03, §5.7 | `parse` cc ≤ 10; nenhuma função de `parser.py` com CRAP ≥ 10; corpus idêntico byte a byte. |
| R-604 | M | Caminhada única da árvore (`core/tree_walk.py`) para `outline`, `pgn_tree` e `move_tree`. | dryer 2, L-09 | Pares dessa família somem do dryer. |
| R-605 | M | Diálogo de salvar genérico (`_save_via_dialog(título, filtro, escritor)`) e comando de texto genérico (`_apply_text_edit(op)`) na UI. | dryer 3–4 | Pares dessa família somem do dryer. |
| R-606 | P | `json_store` para dicionário/motor/preferências (sobre R-101 e R-103); `board_input` compartilhado por `chess_panel` e `variant_builder_panel`. | dryer 5–6 | idem. |
| R-607 | M | **CRAP < 10 em `core/`**: dividir ou testar as 55 funções acima do limite, começando pelas que têm defeito confirmado (`detect_columns`, `scope_end`, `_matches`, `parse_descriptive`). `match`/tabelas onde a cadeia de `if` é uma tabela disfarçada. | auditoria §6.2 | crapper em `core/` sem linhas acima de 10 (exceções listadas com justificativa). |
| R-608 | P | **Simplificações** que dependem das fases anteriores (o código morto já saiu na R-008): `refine` sem quad devolve o próprio recorte. Já feito: o shim de tupla de `Issue` (`__getitem__/__len__`) saiu (2026-12-04); `CandidateResolver.active` guarda a mescla enquanto as camadas forem as mesmas (`candidates.py`, `active`). | O-06 | Suíte e corpus idênticos. |

---

## Fase 21 — Dívida de testes e CI · ~1 semana (corre ao lado, a partir da 15)

> **Concluída em 2026-12-04**, no branch `fase-21` (worktree própria, porque a pasta
> principal tinha trabalho de outra sessão em `core/`). R-701 já estava feita na Fase 19.
> R-704 → `720f83d` + `2851fba` + `ff7b847` (CI); R-702 → `ed7bb9e`; R-706 → `564a65f`;
> R-703 → `626d282`; R-707 → `def640c`. Correções achadas no caminho, cada uma em commit
> próprio: worker que falha travava o exe numa caixa invisível (`90e009d`); a suíte trocava
> de QApplication entre testes e morria de forma intermitente (`d8dd9c4`); Rejeitar/Ignorar
> gravavam `DiagramOCRReview "0"` (`88b9659`); duplo clique no diagrama escrevia o FEN na
> partida do cursor (`54e33e4`); "Ordenar colunas do PDF" quebrava ao abrir e ao aplicar
> (`9730dee`).
>
> Medido:
> - **Mutação exaustiva (R-704), antes → depois:** tokenizer 76,7 → 90,0 %, normalizer
>   68,1 → 87,1 %, notation_detect 73,7 → 94,7 %, game_splitter 76,9 → 89,2 %, descriptive
>   65,6 → 91,3 %, candidates 67,9 → 85,0 %, parser 66,1 → 80,1 %. Os sobreviventes que
>   sobram são equivalentes, com o motivo de cada um (os de descriptive e candidates
>   passaram por um conferidor de força bruta, que reprovou uma alegação). Só testes novos,
>   nenhuma mudança de fonte. O CI mede os sete numa amostra de 60 por módulo.
> - **Windows (R-702):** ambiente limpo, build em ~60 s, pasta de 119 MiB, smoke 6 de 6
>   nesta máquina. O exe do CI não leva o extra `diagram-ocr` (294 → 1 003 MiB com ele).
> - **Sessão (R-706):** cobertura `session.py` 92 → 100 %, `recovery.py` 92 → 100 %,
>   `main_window.py` 97 → 98 % (só o bloco `__main__`).
> - **Tipos (R-703):** `services/` 16 → 0 erros sem nenhum `type: ignore`; `ui/` 142 → 130
>   erros, 19 → 11 arquivos, com teto por arquivo no `pyproject.toml` que o CI não deixa
>   subir.
> - **Corpus (R-707):** 8 → 20 páginas, cada página nova vermelha no commit anterior à
>   correção do seu defeito.
> - **Suíte:** 1 248 → 1 435 testes, em ~45 s, verde em cada um dos 12 commits numa worktree limpa (era 60–75 s: uma QApplication por processo
>   em vez de dezenas).
>
> Decisões:
> - **Uma QApplication por sessão de teste** (`tests/conftest.py`), e a fixture falha o teste
>   que trocar de aplicação. Na master, dois arquivos de interface juntos morriam em 10 de 20
>   rodadas. O `unittest discover` não lê o conftest; o runner suportado é o pytest.
> - **Marca da revisão no bloco:** `pending` "1", `accepted`/`commented` "0", `rejected`
>   "rejected", `ignored` "ignored"; estado desconhecido volta a "1".
> - **Duplo clique** garante o bloco do próprio diagrama (âncora `Site` + `DiagramOCR`); sem
>   bloco no texto, insere-o no ponto do pedido. "Usar FEN na partida" segue indo para o cursor.
> - **Catraca do mypy por arquivo**, não lista de `ignore_errors`: 67 dos 130 erros estão em
>   `editor/edit_operations.py`, que com `ignore_errors` poderia crescer sem aviso.
>
> O que ficou aberto:
> - ~~O job `windows` e o passo novo de mutação ainda não rodaram no GitHub.~~ O `windows`
>   passou no push da Fase 21; o `quality` caiu antes da mutação (corrigido em `fd683b5`).
> - O exe embala `models/piece_classifier.pt` (8,8 MiB) mesmo sem torch. A R-807 tirou o
>   modelo do wheel, não do exe.
> - ~~A exportação avisa só de diagrama pendente~~; o rejeitado passou a ser avisado na R-901
>   (`10cabb5`). Ele ainda leva ao PGN o FEN lido: tirá-lo é decisão do dono (Fase 23).
> - ~~A leitura do registro que vem do subprocesso existe três vezes (`provenance._items`,
>   `diagram_ocr`, `controllers/full_pdf`): falta um módulo comum.~~ R-903
>   (`chess_diagram_ocr/record_fields.py`, `0e1a336`).
> - ~~`editor_panel.locale` (propriedade) sombreia `QWidget.locale()`.~~ Virou
>   `notation_locale` (`083eb50`).
> - ~~`WorkerHost.shutdown` solta o `_Runner` da thread principal, contra o próprio comentário
>   do arquivo.~~ Premissa refutada: o trabalhador morre na própria thread, e um teste fixa
>   isso agora (`47adc38`).
> - ~~O comentário de `notation_detect.py:52-53` diz que `T` ajuda o bispo `B` a decidir o
>   português, mas o padrão só tem `[CD]`.~~ Corrigido na R-805 (`f6924ff`).
> - ~~`services/diagram_ocr.pgn_headers()` só é chamado por teste.~~ Removido na R-903.

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-701 | M | Job de CI **com os extras** (`diagram-ocr`) e testes portados do upstream para `decode`, `orientation`, `fen_utils`, `semantics`, `pdf_text` (com PDFs sintéticos pequenos, como `tests/pdf_fixture.py`). ✅ Feito na Fase 19 (`7b948e6`, cobertura 90 %). | Q-04, O-* | Cobertura de `chess_diagram_ocr/` ≥ 60 % no job com extras. |
| R-702 | M | **Job Windows** (`windows-latest`): suíte + teste de caminho com acento (`Sem título.plez`) + build PyInstaller + smoke do exe com `--diagnostico` e com `--worker diagram-ocr`. | Q-05, S-11 | Job verde; artefato do exe publicado. |
| R-703 | M | `mypy` em `services/` obrigatório, `ui/` em modo gradual (lista de exclusões que só diminui). | Q-05 | `mypy services` limpo; contador de erros de `ui/` no CI monotonicamente decrescente. |
| R-704 | M | Placar de mutação ≥ 80 % nos módulos de decisão (`tokenizer`, `normalizer`, `candidates`, `parser`, `descriptive`, `game_splitter`, `notation_detect`), começando pelos sobreviventes da §6.3 da auditoria (`normalizer.py:294`, mapa de spans `normalizer.py:173-186`, `_mark_notation_context`). | auditoria §6.3 | Relatório do mutator no CI acima do alvo. |
| R-706 | M | Testes de clique-caminho da UI para os fluxos da §10.1 da SPEC (abrir/novo/importar/recuperar/fechar com trabalho em andamento). | U-01..U-05 | Cada fluxo tem um teste offscreen; `main_window.py` ≥ 70 % de cobertura. |
| R-707 | P | Corpus ganha uma página por defeito N-/L- corrigido (texto + PGN esperado), e `tests/corpus/README.md` explica como acrescentar. | todos N-, L- | Corpus com ≥ 20 páginas. |

---

## Fase 22 — Ferramentas do usuário · ~1 semana

> **Concluída em 2026-12-04**, no branch `fase-22` (worktree própria; a pasta principal
> segue com trabalho de outra sessão em `core/`). R-801 → `fe44f2e`; R-802 → `cea03cd`;
> R-803 → `039d9d2`; R-804 → `e1dcbd0`; R-805 → `f6924ff`; R-806 → `1c70849` (cópia) +
> `6f1c4f2` (motor); R-807 → `fe52c5f`. Correções achadas no caminho, cada uma em commit
> próprio: a busca de FEN ignorava a caixa, que em FEN é a cor da peça, e nunca achava
> partida sem lances (`58e16e2`); "Ordenar colunas" falhava calado com PyMuPDF quebrado ou
> página ilegível (`ccd2071`); o CI do Linux quebrou no push da Fase 21 — mypy no
> `os.add_dll_directory` e o `[Site]` do diagrama montado com `Path` de Windows (`fd683b5`).
>
> Medido:
> - **Colunas (R-801):** A4 de 595 pt com colunas 40–287 e 308–555 era lida `L1 R1 L2 R2`
>   numa coluna só; agora `L1 L2 R1 R2`, título de largura total antes das colunas.
> - **Notação (R-805):** partida espanhola de 24 lances dava es 8,37 × it 6,03 (1,39×,
>   abaixo do limiar de 1,5×). As letras do SAN espanhol e do italiano são as mesmas:
>   nenhum peso de letra resolve sem chutar.
> - **Mutação:** game_splitter 88 → 93 %, notation_detect 95 → 95 % (`--max 60`, as listas
>   do CI).
> - **Wheel (R-807):** 8,2 MiB com o modelo → 0,43 MiB sem ele (construído de árvore limpa).
> - **Suíte:** 1 435 → 1 476 testes, verde em cada um dos 12 commits numa worktree
>   limpa; ruff, `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/` em 130.
>
> Decisões:
> - **Rótulo do livro (R-803)** é um comentário que é só ele na cabeça da linha,
>   `( {A2)} 10.Nxc6 ... )`, com o `)` exigido. Ele ganha do contado só para a própria linha;
>   as irmãs sem rótulo seguem numeradas por nível. Mora em `tree_walk`, para as três vistas
>   dizerem o mesmo rótulo (R-604).
> - **Título do separador vira `Event`** (R-804), não `White`: `Event` é o que a lista, a
>   exportação e o nome de arquivo já usam quando faltam jogadores. `Event` escrito no texto
>   ganha.
> - **A prosa desempata, não decide** (R-805): palavra espanhola só soma a idioma que as letras
>   já apontam, e no máximo o que elas valiam. `negras` conta para pt e es. Movetext
>   espanhol sem prosa segue sem sugestão.
> - **`}` em comentário copiado vira `)`** (R-806), a mesma troca que o parser e o importador
>   fazem na entrada; o PGN não tem escape para `}`.
> - **Busca do motor (R-806):** passar `path=` ao `shutil.which` não tira o diretório
>   corrente no Windows; a busca percorre só as pastas absolutas do PATH.
> - **Modelo (R-807):** sem download e sem extra novo. O `.pt` saiu do `package-data`,
>   continua no repositório e no exe (o spec para o build se faltar); por wheel, aponta-se
>   com `PGN_DIAGRAM_OCR_MODEL`. O `--diagnostico` mostra caminho e sha256, e o smoke do exe
>   exige o sha256 do modelo embutido.
>
> O que ficou aberto:
> - **O importador de livro descarta os rótulos** (`book_import._to_chunks`): ponta a ponta,
>   o `A2)` só chega ao sumário se for digitado. Emitir `{A2)}` muda todos os PGN esperados
>   do corpus e pode divergir do PGN oficial que serve de gabarito: decisão do dono.
> - Movetext espanhol sem prosa não é sugerido (es e it são letra a letra iguais).
> - Construir wheel no checkout exige apagar `pgn_live_editor.egg-info/` antes: o
>   setuptools relê o `SOURCES.txt` antigo e o `.pt` volta (nota em `packaging/README.md`).
> - ~~A regra de escape de tag existe em três lugares (`pgn_headers._escape_tag_value`,
>   `move_tree.render_game_pgn` e o que a cópia agora reusa).~~ Uma só,
>   `pgn_headers.escape_tag_value` (R-902/R-905).
> - ~~`diagram_text.diagram_comment` monta `{ Diagrama OCR ... }` com texto do OCR sem trocar
>   chaves.~~ Troca `{}` por `()` (R-902, `0efc809`).
> - ~~`pgn_headers.merge_headers`: sem bloco de tags no texto, um campo apagado no diálogo some
>   do bloco em vez de voltar ao padrão.~~ Tag das sete obrigatórias volta ao padrão (R-902).
> - ~~`range_status_signal` do painel de PDF já é o status geral do painel; o nome ficou
>   velho.~~ Virou `status_message_signal` (`04646bc`).
> - ~~O grupo de faixa (título) aparece como "Coluna N" no diálogo de colunas.~~ Vira
>   "Faixa N" na Fase 24 (`34ab255`).

Só depois de as fases 14–17 estarem verdes: são melhorias, não proteção.

| Item | Tam. | O quê | Achados | Aceite verificável |
|---|---|---|---|---|
| R-801 | M | **Colunas de PDF** (§7): agrupar por sobreposição horizontal com calha mínima absoluta (≥ 8 pt) e largura real da página; blocos de largura total (títulos) separados primeiro e lidos na ordem vertical. Botão **escondido ou desabilitado com dica** quando não há PyMuPDF. | L-05, U-16 | A4 de duas colunas → 2 colunas; título não funde; sem PyMuPDF o botão diz por quê. |
| R-802 | P | Busca: SAN com caixa, offsets via `re.finditer(re.escape(q), raw, re.I)`, sem posição dupla depois de lance inválido. | L-06, L-07, L-08 | Testes da auditoria. |
| R-803 | M | Sumário com os rótulos do livro (`A1)`, `A2)`) quando o livro os traz; numeração por nível quando não traz. | L-09 | Exemplo `A1/A2` da auditoria. |
| R-804 | P | Divisor de partidas: separador inicial e separadores seguidos não criam partida vazia; título do separador vira `Event`/`White`. | L-13 | Testes da auditoria. |
| R-805 | P | Detecção de notação: sinais de espanhol além de `A` (palavras `jaque`, `enroque`, `negras`), teste de fronteira do limiar 1,5×. | L-14 | Partida espanhola de 24 lances detectada. |
| R-806 | P | Cópia para a área de transferência escapa `"` em tags e `}` em comentários; `shutil.which` do motor ignora o diretório corrente. | S-15 | PGN copiado relido por `python-chess` sem perda. |
| R-807 | P | Modelo de OCR fora do `package-data`: download opcional com sha256 conferido, ou extra separado; o diagnóstico mostra a versão do modelo. | O-13 | Wheel sem `.pt`; `--diagnostico` lista o modelo e o hash. |

---

## Fase 23 — Fechar a v3 · ~3 dias

**Objetivo:** levar à Definição de pronto o que a auditoria dela, feita sobre `2520f23`,
achou faltando. Cada critério que dá para medir na máquina vira um portão do CI que
reprova, e não um relatório que alguém precisa abrir.

> **Concluída em 2026-12-04**, no branch `fase-23` (worktree própria; a pasta principal
> segue com trabalho de outra sessão em `core/`). R-901 → `10cabb5`; R-902 → `0efc809`;
> R-903 → `0e1a336` + `e25067d`; R-904 → `083eb50`, `47adc38`, `04646bc`; R-905 →
> `8be2fd6`; R-906 → `81e11dc`, `f5797a3`, `3ddfc1c`, `dc27af2`, `fbc53f2`; R-907 →
> `e172f73`, `ddd4e65`, `d8fd538`; R-908 → `f705222`, `9d00834`, `570ac6b`; R-909 →
> `eace4ed`..`611a3d2` (6 uniões) + `78a5e31` (portão). Correções achadas no caminho,
> cada uma em commit próprio, exceto a última: o modelo de OCR recusado e ilegível escondia
> a dica (`edeb632`); a trava da recuperação que não se apaga não chegava ao log (`f6b4d3b`);
> a configuração ilegível do usuário voltava ao padrão calada e a primeira gravação apagava
> a única cópia (`81ab14d`, que guarda `<nome>.corrompido`); uma parte do `.plez` com CRC
> quebrado levantava `BadZipFile`, que derrubava a abertura ou chegava como traceback
> (dentro de `fbc53f2`).
>
> Medido:
> - **CRAP em `core/`:** 7 funções ≥ 10 → 0 (`move_tree` dividido com 72 393 saídas iguais
>   byte a byte; `detect_columns` 14 → 3; `_boundaries` 10 → 8).
> - **Duplicação:** 29 pares ≥ 0,8 → 22, os 22 na `dry_allowlist.txt` com o porquê (11 de
>   simetria legítima, 11 de coincidência de forma do medidor). Saíram 7 pares, entre eles
>   a conferência de página do PDF copiada em três módulos.
> - **Silêncio:** 6 `except` que voltavam ao padrão sem dizer nada, mais o `.plez` com parte
>   cortada, que perdia título, idiomas, partidas concluídas, cursor, cabeçalhos ou
>   dicionário e a janela dizia só "Projeto aberto".
> - **Suíte:** 1 476 → 1 706 testes, verde em cada um dos 29 commits numa
>   worktree limpa; ruff, `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/`
>   130 → 127.
>
> Decisões:
> - **Os portões rodam no job `test`, não no `quality`:** o `quality` é
>   `continue-on-error`, e um portão que não reprova não é portão. O CRAP lê a cobertura
>   que o `test` já gera.
> - **A chave da allowlist é `caminho:função`, nunca a linha**, e a justificativa é
>   obrigatória: lista ilegível ou linha sem porquê sai com código 2, e não passa calada.
> - **Simetria não se une à força** (R-909): `_lock`/`_unlock`, `_first`/`_last_move_number`,
>   `toggled_arrow`/`toggled_square` ficam com nome próprio, porque a união precisaria de uma
>   bandeira ou de uma função como argumento.
> - **Parte ausente do `.plez` segue calada, parte ilegível avisa** (R-906): ausente é o
>   arquivo antigo abrindo, a mesma regra do campo ausente em `schemas`. Sem cópia
>   `.corrompido` para o `.plez`, porque a cadeia de `.bak` guarda o arquivo ilegível por 3
>   gravações (medido byte a byte).
> - **`alternation` ordena o literal antes de escapar** (R-909): era a leitura do
>   `nag_table`; a do `descriptive` escapava antes, o que troca a ordem de `+/=` e `+=`. Os
>   8 padrões gerados saem iguais.
> - **Exportação avisa o rejeitado, não o tira** (R-901): o aviso lista o diagrama
>   rejeitado e o cabeçalho incoerente; a política `quarantine` existe e segue sem uso.

| Item | Tam. | O quê | Aceite verificável |
|---|---|---|---|
| R-901 | P | Exportação avisa do diagrama rejeitado e do cabeçalho que `validate_pgn_headers` reprova. | `BookExportReport.ok` falso com um dos dois; testes `test_export_unapproved_diagrams`, `test_export_book_headers`. |
| R-902 | P | Tag obrigatória apagada volta ao padrão; `escape_tag_value` público; `diagram_comment` troca chaves. | `test_pgn_write_safety`. |
| R-903 | M | Um leitor só do registro de diagrama (`record_fields`), tolerante; `needs_review` público. | Os três leitores antigos somem; `test_diagram_record_fields`. |
| R-904 | P | Nomes velhos: `notation_locale`, `status_message_signal`; teste fixa a thread do `WorkerHost`. | `editor_panel` fora da catraca. |
| R-905 | M | `move_tree` abaixo de CRAP 10. | Saída idêntica byte a byte no corpus. |
| R-906 | M | Nenhum `except` que volta ao padrão calado: dicionário, preferências, OCR, trava, configuração, `.plez`. | Um teste por caso, vermelho antes. |
| R-907 | P | ruff `BLE001` + `S110`; teste que importa todo módulo; Stockfish no CI. | O teste de integração do motor roda no CI. |
| R-908 | M | CRAP < 10 em `core/` e portão com `--allowlist`. | Passo do CI reprova uma função nova acima de 10. |
| R-909 | M | Duplicação: unir o que é cópia, listar o resto com o porquê, portão com `--allowlist`. | Passo do CI reprova um par novo ≥ 0,8 (provado com um par temporário). |

> O que ficou aberto (decisões do dono primeiro):
> - ~~**Diagrama rejeitado na exportação:** hoje avisa e ainda leva o FEN lido.~~ Sai do
>   PGN pela política `quarantine` (Fase 27, `2d6dd68`).
> - ~~**Diagrama "ignorado" na exportação:** não avisa.~~ Entra no aviso e o FEN segue
>   (Fase 27, `2d6dd68`).
> - ~~**Rótulos do livro (`A1)`, `A2)`) no importador.**~~ O importador os escreve (Fase
>   27, `8331638`).
> - ~~**`fen_tools.start_fen_of`** volta em silêncio à posição inicial com FEN inválido.~~
>   A queda fica, mas agora o painel diz por quê (`INVALID_FEN`, Fase 24, `8f8eccc`).
> - ~~**Exe:** embala o `.pt` sem torch, e o do CI não leva o extra `diagram-ocr`, então o
>   smoke não prova a leitura de diagrama nem a de PDF inteiro (último critério da
>   Definição de pronto). Dar o extra ao exe custa ~700 MiB.~~ Fase 27: são **dois**
>   executáveis, do mesmo spec. O leve fica como estava (121 MiB) e o completo leva o
>   extra (717 MiB medidos, torch é 365 deles). O smoke `--com-ocr` exige a leitura, e o
>   job `windows-diagram-ocr` o roda no CI.
> - ~~**Suíte 20× no Linux:** não medida.~~ 20 de 20 nos dois sistemas
>   (`estabilidade.yml`, Fase 25).
> - ~~`diagram_header_block` não escapa os valores das tags.~~ Fase 24 (`85e8d5e`).
> - ~~Entrada velha nas allowlists de CRAP e de duplicação não é detectada.~~ Fase 24
>   (`c40a946`).
> - ~~`nag_table.symbolic_nag_pattern` monta a alternância sem ordenar.~~ Usa `alternation`
>   na Fase 24 (`e206910`). A frase "corrigir muda o padrão gerado" estava errada: nenhum
>   glifo simbólico é prefixo de outro, e o padrão saiu igual byte a byte.
> - ~~`pdf_io` não tem teste próprio.~~ Fase 24 (`6be94ca`), cobertura 93 → 100 %.
> - ~~O `README.md` ainda diz que os relatórios de qualidade não bloqueiam.~~ Fase 24
>   (`ad95033`).
> - ~~A 4ª gravação sobre um `.plez` aberto com avisos tira da cadeia a última cópia legível.~~
>   Fase 33 (`79f8322`): o original fica fixo em `x.plez.original`.
> - ~~O CI avisa que `actions/checkout@v4`, `upload-artifact@v4` e `setup-uv@v5` usam
>   Node 20, já descontinuado.~~ Fase 24 (`e23a4b1`).

---

## Fase 24 — Dívida aberta da Fase 23 · ~1 dia

**Objetivo:** fechar os abertos da Fase 23 que não pedem decisão do dono. As decisões
continuam listadas no fim da Fase 23.

> **Concluída em 2026-12-05**, no branch `fase-24`, um commit por defeito:
> - **Diálogo de colunas** (`34ab255`): o título de largura total era "Coluna 1" e a coluna
>   da esquerda "Coluna 2". `detect_columns` devolve `PdfGroup(blocks, is_band)`; o
>   detector decide faixa ou coluna, e o fato viaja com o grupo.
> - **Bloco de diagrama sem escape** (`85e8d5e`): PDF com aspa no nome gerava um `[Site]`
>   ilegível. A partida voltava à posição inicial, o duplo clique duplicava o bloco e a
>   revisão da fila nunca chegava ao texto. Era o último escritor de cabeçalho sem
>   `escape_tag_value`.
> - **FEN inválida** (`8f8eccc`): `validate_headers` levanta `INVALID_FEN` como erro no
>   `[FEN]`. Antes o painel mostrava só alertas falsos nos lances (o primeiro era
>   `UNRECOGNIZED_MOVE`).
> - **`symbolic_nag_pattern`** (`e206910`): usa `alternation`, com saída igual byte a byte.
> - **Allowlist velha** (`c40a946`): os portões de CRAP e de duplicação reprovam a entrada
>   que não casa nada medido acima do limiar e dizem a linha.
> - **Node 20** (`e23a4b1`): `checkout@v7`, `upload-artifact@v7`, `setup-uv@v10.4.2`.
>   O setup-uv vai por tag exata porque não publica mais tag maior.
> - **README** (`ad95033`): diz quais portões bloqueiam.
> - **Testes:** `pdf_io` ganhou arquivo próprio (`6be94ca`, cobertura 93 → 100 %, 8 de 8
>   mutantes mortos); Q-02, Q-04 e Q-06 ganharam teste (`d0038b3`, 12 de 12 mutantes
>   mortos).
>
> Medido:
> - **Achados CONF com teste:** 75 → 78 de 79 (a conta de "73" da Fase 23 perdia ids
>   colados em nomes como `test_n03_...` e `N07Tests`, e creditava ao achado S-11 um teste
>   do OCR de mesma sigla).
> - **Suíte:** 1 706 → 1 739 testes, verde em cada um dos 9 commits numa worktree
>   limpa; ruff, `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/` em 127;
>   portões de CRAP e de duplicação passam (0 entradas velhas).
>
> Decisões:
> - **Teste de OCR se chama `test_chess_diagram_ocr_*.py`:** é o glob que o job
>   `diagram-ocr` coleta. Fora dele, o teste pula no job `test` (sem extras) e não roda no
>   outro, em silêncio. Um teste (Q-04) agora compara o glob com os arquivos.
> - **A queda de `start_fen_of` para a posição inicial fica:** quem analisa precisa de um
>   tabuleiro. O que faltava era dizer, e o alerta é erro, não aviso, para vir antes dos
>   alertas de lance que ele explica.
> - **`INVALID_FEN` mora em `pgn_headers`** até `core/issues.py` poder ser mexido (há
>   trabalho de outra sessão nele).
>
> O que ficou aberto:
> - ~~O CI com as actions novas ainda não rodou.~~ Rodou verde no push da Fase 24.
> - ~~`book_import._GLYPH_ALT` é a última alternância de glifos montada à mão.~~ Fase 25
>   (`4a710eb`).
> - ~~`export_service` repete `is_valid_fen` inline.~~ Fica assim: ele precisa da mensagem
>   do erro (Fase 25).
> - `issues.MISSING_SETUP` não tem uso (arquivo com trabalho de outra sessão).
> - ~~A medição achado → teste vive num script fora do repositório
>   (`medir_conf.py`); a próxima pessoa a refaz do zero.~~ Fase 25:
>   `tools/quality/conf_tests.py`, portão bloqueante no fim do job `test`.
> - O CRAP máximo em `core/` é 9,4 contra o teto de 10: pouca folga.
> - Linha duplicada numa allowlist conta uma vez e não é apontada.

---

## Fase 25 — Portão da auditoria, estabilidade e o teclado em capítulo grande · ~1 dia

**Objetivo:** pôr no repositório a medição que a Fase 24 fez à mão, preparar a medição de
estabilidade que nunca foi feita no Linux, e tirar da thread da interface o trabalho
quadrático que a medição do teclado achou.

> **Concluída em 2026-12-05**, no branch `fase-25`:
> - **Portão achado → teste** (`e7d10de`): `tools/quality/conf_tests.py` mede quais achados
>   CONF da auditoria têm um teste que os prova e reprova no job `test`. Exceções em
>   `conf_allowlist.txt` com o porquê: Q-01 sem teste por decisão, e cinco achados
>   provados por um teste que não cita o id, com o nome dele, que precisa existir.
> - **Workflow de estabilidade** (`99e9df6`): `.github/workflows/estabilidade.yml` roda a
>   suíte 20 vezes em Linux e Windows, à mão (`gh workflow run estabilidade.yml`) e às
>   segundas. Não roda no push, porque leva ~20 min por sistema.
> - **Número do lance pelo instantâneo** (`0105c83`): `move_number_for`, `_needs_number` e a
>   guarda de `_renumber_line` montavam um `chess.Board` (ou materializavam a FEN) só para
>   saber de quem é a vez.
> - **Chave de seleção em tupla** (`09caadf` testes, `81dc0cf` mudança): a chave era
>   remontada desde o lance 1 para cada lance, e a queda no prefixo partia todas em `|`.
> - **Importador de livro** (`4a710eb`): a alternância de NAG passa por `alternation`, e
>   os cinco literais `!!|??|!?|?!|[!?]` repetidos saem. Teste com `!!` colado e solto,
>   que nenhuma página do corpus tinha.
>
> Medido (mediana, lados alternados no mesmo processo):
> - **Por tecla, painéis da partida ativa:** página de 94 lances 4,6 → 1,0 ms (número do
>   lance). Partida real de 504 nós com variantes aninhadas, a maior de um livro do dono:
>   16,5 → 7,0 ms (chave de seleção); capítulo sintético de 1 994 nós 204 → 44 ms.
> - **Ctrl+R** num capítulo de 800 lances: 114 → 1,6 ms.
> - **Equivalência:** 1 320 números de lance e 313 edições de renumeração iguais às
>   antigas; 14 616 seleções reencontradas iguais, em seis tipos de edição.
> - **O p95 do harness de orçamento não mudou** (~20 ms): o livro dele tem partidas de 32
>   lances, onde nada disto pesa. O que o mantém acima de 16 ms é outro trabalho.
> - **Suíte:** 1 739 → 1 774 testes, verde em cada um dos 6 commits numa worktree
>   limpa; ruff, `mypy` (Windows e `--platform linux`), catraca da `ui/` em 127; portões de
>   CRAP, duplicação e achado → teste passam.
>
> Decisões:
> - **Chave de seleção é tupla, não célula encadeada:** a tupla ocupa a mesma memória que o
>   `MoveEntry.path`, que o módulo já paga. A célula seria O(n), mas ganha 1,6 ms só na
>   maior partida real, e custaria uma classe com `__eq__` e hash próprios.
> - **Citação no docstring do módulo de teste conta como prova** no portão, como contava
>   na medição da Fase 24 (39 achados). É o nível mais fraco, e o relatório o mostra assim.
> - **`export_service` segue com o próprio `chess.Board(fen)`:** ele precisa da mensagem do
>   erro, e `is_valid_fen` só responde sim ou não.
>
> O que ficou aberto:
> - ~~**Estabilidade:** o workflow existe, mas a medição só sai depois do push e de um
>   disparo.~~ Rodou: 20 de 20 no Linux e no Windows.
> - Em capítulo de 1 994 nós a montagem das entradas ainda custa ~44 ms por análise que
>   chega. O peso agora é a construção de cada `MoveEntry`, não a chave.
> - ~~O p95 de ~20 ms por tecla no livro de 1 MB não tem causa medida.~~ Medida na Fase 26:
>   espera pelo GIL.
> - Uma worktree de outra sessão (`fase-24-abertos`) refez em paralelo três itens da
>   Fase 24 (Node 20, README, FEN inválida) e não foi juntada. Vai conflitar com a
>   `master`.

---

## Fase 26 — A travada ao digitar num livro grande · ~1 dia

**Objetivo:** o pior caso por tecla do teste de orçamento estava sempre acima de 50 ms no
CI (67 a 121 ms em cinco rodadas) e passou do teto de 2× no push da Fase 25.

> **Concluída em 2026-12-05**, no branch `fase-26`.
>
> **A volta mais lenta não era uma tecla.** Era a chegada do resultado da análise em
> segundo plano: o preenchimento do livro não reporta nada enquanto roda, e quando a
> digitação o cancela o resultado traz de uma vez o resumo de ~2 000 partidas. Os
> painéis se refaziam na mesma volta, cada um pagando pelo tamanho do livro, quase tudo
> fora da tela. Medido por cronômetro em cada slot (uma rodada típica, 71 ms): realce
> 21 ms, lista de partidas 16 ms, duas cópias do texto de 1 MB de ~4 ms cada, mais o
> que é do `parse_worker` (7–14 ms, não mexido).
>
> Três cortes, cada um tirando trabalho em vez de adiá-lo:
> - **Folga do realce em telas** (`ce24996`): os 30 000 caracteres fixos de cada lado
>   pintavam ~66 telas; agora são 3 telas.
> - **Linha da lista reescrita só no que mudou** (`7ea8b48`): a chegada muda só o rótulo,
>   e a linha reescrevia dica, marca, fonte e cor. `set_summaries` de 2 900 linhas
>   26 → 7 ms.
> - **Texto do documento guardado entre edições** (`5ff1ee5`): invalidado em
>   `contentsChange`, não em `textChanged`, que o Qt emite também quando o realce
>   repinta.
>
> Medido (teste de orçamento, 8 rodadas alternadas no mesmo processo): **máximo por tecla
> 89,7 ms (84–96) → 31,0 ms (30–55)**; os intervalos não se tocam. p95 e mediana iguais.
> Suíte 1 774 → 1 782 testes, verde em cada um dos 3 commits; portões passam.
>
> Decisão: **fatiar o repinte da lista foi tentado e desfeito.** Piorou o máximo (68–334
> ms): `QTimer.singleShot(0)` não dá volta nova dentro do mesmo `processEvents`, e cada
> volta extra disputa o GIL com o preenchimento.
>
> O que ficou aberto:
> - **O p95 local de ~20 ms (orçamento 16) é espera pelo GIL, não trabalho da
>   interface:** com o preenchimento rodando, um slot que não custa nada espera até
>   21 ms; com a thread de trabalho parada, 0 ms. Quem cede o GIL é o `time.sleep(0)`
>   entre partidas em `ParsePipeline.fill` (`services/parse_worker.py`, arquivo com
>   trabalho de outra sessão). No CI o p95 é 1,9 ms.
> - A cauda local ainda cruza 50 ms em ~2 de 8 rodadas, pelo mesmo motivo.

---

## Fase 27 — As quatro decisões do dono · ~1 dia

**Objetivo:** aplicar as decisões que a Fase 23 deixou para o dono, tomadas em
2026-12-05: o diagrama rejeitado sai do PGN, o ignorado entra no aviso da exportação, o
importador escreve os rótulos do livro, e são dois executáveis.

> **Concluída em 2026-12-05**, no branch `fase-27`:
> - **Exportação** (`2d6dd68`): a política `quarantine` passa a ser o padrão de
>   `build_book_pgn`. A partida com diagrama rejeitado sai das três saídas em arquivo e
>   entra no relatório como `quarantined`; o texto do editor não muda. O diagrama
>   ignorado segue com o FEN, como o dono decidiu, e o aviso da exportação o lista. Os
>   dois mexiam nos mesmos trechos e foram num commit só.
> - **Rótulos do livro** (`8331638`): o importador escreve `{A2)}` na cabeça de cada
>   variante irmã. A árvore de lances sai idêntica nas 25 páginas do corpus; o PGN
>   esperado do Najdorf muda só por `{B)}`, `{C)}` e `{C2)}`.
> - **Dois executáveis, um spec:**
>   - `3cc9376`: `PGN_BUNDLE_DIAGRAM_OCR=1` declara o pacote completo, e o spec para se
>     o ambiente discordar (o extra ausente com a variável, o torch presente sem ela).
>   - `fd6cc2d`: o smoke ganha `--com-ocr`, que exige a FEN exata de um diagrama e um PDF
>     de 3 páginas pelo `--worker full-pdf`. No leve, ler passa a reprovar.
>   - `db443d0`: dois defeitos que só existiam no exe completo, achados por esse smoke. O
>     `unittest` estava nos `excludes`, e o `torch` o importa. E o PyQt6 traz a própria
>     `MSVCP140.dll`, de 2019, na qual o `c10.dll` do torch não carrega (`WinError 1114`).
>     Agora o runtime do Visual C++ vem do `System32` da máquina que empacota.
>   - `c2d42fa`: job `windows-diagram-ocr` no CI e `packaging/README.md`.
>
> Medido:
> - **Pacotes:** o leve tem 121 MiB e o completo 717 MiB, dos quais o torch é 365. O
>   palpite de "~700 MiB" da Fase 23 era bom. O leve reconstruído saiu com os mesmos 141 arquivos e os mesmos 412 módulos de antes.
> - **Smoke local:** 6 de 6 nos dois pacotes. No completo, FEN exata com confiança mínima
>   1,000, e 3 páginas no JSONL com os 2 diagramas nas páginas certas.
> - **Suíte:** 1 782 → 1 798 testes, verde em cada um dos 6 commits numa worktree
>   limpa; ruff e `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/` em 127;
>   portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **A variável declara o pacote, não escolhe o conteúdo.** Quem escolhe é o ambiente
>   que empacota, como no `text-ocr`. As duas paradas não são simétricas: o PyMuPDF
>   sozinho não obriga a declarar nada, porque serve ao botão "Ordenar colunas".
> - **Job próprio, não matriz:** mudam a instalação, a variável, o smoke e o artefato, e
>   uma matriz rodaria a suíte duas vezes no mesmo sistema. O artefato fica 3 dias.
> - **O runtime do Visual C++ só é trocado no pacote completo:** o leve não carrega
>   torch e fica como estava.
>
> O que ficou aberto:
> - ~~**A prova do critério é o CI.**~~ Provado no push da Fase 27 (run 47543574892): o
>   job `windows-diagram-ocr` construiu o pacote (718 MiB, 9 arquivos do runtime vindos
>   do `System32` do runner) e o smoke `--com-ocr` passou 6 de 6.
> - ~~**O artefato de 717 MiB sobe em todo push** (`if: always()`).~~ Fase 32: só quando
>   o job falha.
> - ~~O `--diagnostico` não diz se o exe tem o leitor.~~ Fase 28 (`7822a21`).
> - ~~Nada no spec reprova duas versões do mesmo nome de DLL no pacote.~~ Fase 28
>   (`ffd0f5e`).
> - **Rótulos:** rótulos iguais em profundidades diferentes (dois "C") seguem a regra
>   R-803; ~~um `)` na prosa escapa do comentário~~ (Fase 28, `8d0cef7`); ~~com
>   `labels_to_variations=False` o rótulo se perde~~ (Fase 28, `eaf3076`).
> - ~~**Quarentena:** um bloco de diagrama seguido direto de outro bloco de tags se junta a
>   ele no `game_splitter`.~~ Fase 28 (`43bf55b`).
> - ~~`test_variation_scale` falha às vezes sob cobertura.~~ Fase 28 (`40cc105`).

---

## Fase 28 — Dívida aberta da Fase 27 · ~1 dia

**Objetivo:** fechar os abertos da Fase 27 que não pedem decisão do dono.

> **Concluída em 2026-12-05**, no branch `fase-28`, um commit por defeito:
> - **Diagrama rejeitado levava a partida de baixo** (`43bf55b`): o separador só cortava
>   cabeçalho que vinha depois de movetext. Um bloco de diagrama (só tags) com uma partida
>   colada embaixo virava uma partida só: os cabeçalhos se misturavam, a partida herdava a
>   posição do diagrama (3 lances ilegais no painel) e a quarentena da Fase 27 a tirava do
>   arquivo calada. Agora uma tag repetida no bloco aberto abre partida nova, como o PGN
>   pede (nome de tag único no bloco). A linha em branco dentro de um bloco de OCR segue
>   sem partir a partida.
> - **Rótulo com a regra 1 desligada** (`eaf3076`): com `labels_to_variations=False` o
>   `A)` sumia do PGN; agora fica como `{A)}` na frente do parágrafo.
> - **Parêntese de prosa no importador** (`8d0cef7`): "The knight (on b3)" virava uma
>   variante fantasma com `b3` como lance, e "the line in C) above" deixava um `)` solto.
>   `_settle_parens` decide pelo par: parêntese que não fecha, ou par sem notação dentro,
>   volta à prosa.
> - **`--diagnostico` diz se o exe lê diagrama** (`7822a21`): "Leitor de diagramas:
>   disponível" ou "indisponível" com o que falta, por `find_spec`, sem importar o torch. A
>   lista dos cinco pacotes passa a morar em `services/diagnostics.py`, e o spec a lê de lá.
> - **DLL de mesmo nome vinda de duas origens** (`ffd0f5e`): o pacote completo para o build
>   e diz quais. Era o sinal barato que teria mostrado o runtime de 2019 do PyQt6.
> - **Linha repetida nas allowlists** (`1c49a2f`): os três portões reprovam e citam as duas
>   linhas. A leitura das três listas foi para `tools/quality/allowlists.py`.
> - **`test_variation_scale`** (`40cc105`): o teto de 1 s de relógio virou contagem de
>   `chess.Board.fen()`. Sem o cache do N-16 cai uma asserção; sem a poda da âncora, as duas.
>
> Medido:
> - **Separador:** 42 arquivos do corpus e um livro de 4 099 partidas com fronteiras iguais
>   nas duas regras; só o texto do defeito muda.
> - **Importador:** as 3 páginas do corpus que passam por ele saem iguais byte a byte; das
>   20, 17 iguais e 3 (que não passam por ele) melhoram ou ficam neutras.
> - **Pacote leve:** 88 `.dll` em 85 nomes; os 3 nomes repetidos são o runtime do Visual
>   C++ que a troca pelo `System32` conserta no completo.
> - **Suíte:** 1 798 → 1 828 testes, verde em cada um dos 7 commits numa worktree
>   limpa; ruff e `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/` em 127;
>   portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **O portão de DLL vale só para o pacote completo:** no leve ele acusaria os 3 nomes do
>   runtime, e a decisão do dono mantém aquele exe como está. Uma lista de exceções com os
>   3 o cegaria para o único defeito que ele pega.
> - **Chave repetida na allowlist é erro de leitura (código 2)**, como linha sem porquê.
> - **O relógio do `test_variation_scale` não voltou com folga maior:** o tempo segue medido
>   no orçamento de desempenho, marcado `slow` e fora do coverage.
>
> O que ficou aberto:
> - ~~**O exe completo com o portão de DLL e a linha "disponível"** só o CI prova (job
>   `windows-diagram-ocr`).~~ Provado no run 47572156348: nenhum nome de DLL repetido com
>   conteúdo diferente em 168 binários; o smoke passou 6 de 6 e o diagnóstico disse
>   "disponível".
> - ~~**`)` sozinho entre dois lances, sem letra ao lado,** ainda sai cru do importador.~~
>   Fase 29 (`e7c6661`).
> - ~~`[...]` sem lance numerado dentro vira comentário, mas `report.stats["brackets"]` o
>   conta.~~ Fase 29 (`03fccdd`).
> - O dryer sobre `tools/quality/` acha `main` do crapper e do dryer em 0,83 (fora do portão,
>   que mede só `pgn_live_editor/`). Fase 29 (`488728a`) tirou as regras repetidas; o par
>   segue em 0,83 (veja lá).
> - Decisões do dono: o artefato de 717 MiB sobe em todo push (`if: always()`); a 4ª gravação
>   de um `.plez` com avisos tira da cadeia a última cópia legível.
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 29 — Dívida aberta da Fase 28 · ~½ dia

**Objetivo:** fechar os abertos da Fase 28 que não pedem decisão do dono.

> **Concluída em 2026-12-06**, no branch `fase-29`, um commit por defeito:
> - **Conta de colchetes** (`03fccdd`): o sumário contava cada `[` e `;` antes de
>   `_settle_parens` devolver à prosa o par sem lance dentro, e prometia variante onde o
>   PGN tinha comentário (`[D]` em `final_de_torre.txt` contava 1). Agora conta só o grupo
>   que sobrou notação.
> - **`)` solto no importador** (`e7c6661`): o `)` que nenhum `(` da partida casa vai para
>   `{)}`, em vez de chegar ao editor como `UNBALANCED_PAREN`. O equilíbrio é contado na
>   partida inteira (`_balance_parens`, no fecho de cada partida; sem a regra 1, no
>   documento), porque a variante impressa pode abrir num parágrafo e fechar dois depois.
> - **Regras das allowlists** (`488728a`): leitura com saída 2, entrada velha, a linha que a
>   reprova, resumo e código de saída passam a morar em `tools/quality/allowlists.py`; o
>   crapper e o dryer usam todas, o conf_tests as três que cabem no formato dele.
>
> Medido:
> - **Importador:** os 20 textos do corpus saem com texto e notas iguais byte a byte; só
>   `final_de_torre` muda a conta (`brackets` 1 → 0). A página `smyslov_rudakovsky_1945`
>   segue com 18 nós; fechada por parágrafo cairia para 9 (medido de novo).
> - **Portões:** 13 invocações dos três (os `--help`, as saídas 2, os portões do CI,
>   entradas velhas) saem iguais ao HEAD em stdout, stderr e código.
> - **Suíte:** 1 828 → 1 857 testes, verde em cada um dos 3 commits de código numa worktree
>   limpa; ruff e `mypy` (Windows e `--platform linux`) limpos; catraca da `ui/` em 127;
>   portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **O par `main` do crapper × dryer fica em 0,83:** a nota do dryer é proporcional, então
>   tirar código comum dos dois lados não a baixa, e a extração máxima medida dá 0,94. O que
>   sobra é a sequência de qualquer CLI com allowlist; juntar os dois num CLI com
>   subcomandos mudaria a invocação, e esconder a sequência atrás de um runner seria
>   desenhar para a métrica.
> - **O `{)}` vale só para o `)` que a partida inteira não casa:** fechar por parágrafo
>   corta a árvore da página que atravessa a quebra de coluna.
>
> O que ficou aberto:
> - ~~**`(` que nunca fecha** ainda sai cru (`UNCLOSED_VARIATION` no editor, nenhum lance
>   perdido).~~ Fase 31 (`7a06369`): o dono escolheu `{(}`.
> - ~~**O dryer mede a função aninhada duas vezes:** ela conta sozinha e dentro da que a
>   contém, e a mãe que é quase só a filha dá nota alta contra ela (`definitions` × `visit`
>   em 0,90 no `conf_tests`). O crapper já tira as linhas aninhadas. Corrigir muda a medida
>   do portão sobre `pgn_live_editor/` e pode deixar entradas velhas no `dry_allowlist.txt`.~~
>   Fase 30 (`f90113f`).
> - Decisões do dono: o artefato de 717 MiB sobe em todo push (`if: always()`); a 4ª gravação
>   de um `.plez` com avisos tira da cadeia a última cópia legível.
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 30 — O dryer mede a função aninhada uma vez só · ~½ dia

**Objetivo:** o portão de duplicação deixa de contar duas vezes as linhas de uma função
aninhada.

> **Concluída em 2026-12-06**, no branch `fase-30`:
> - **Dryer** (`f90113f`): `units` montava a unidade da mãe com o corpo inteiro, inclusive
>   o das aninhadas, que também saíam como unidade própria. A mãe feita quase só do ajudante
>   sempre dava par com ele (`definitions` × `visit` em 0,90 no `conf_tests`). Agora o
>   dryer tira da mãe as linhas das aninhadas, como o crapper já fazia; a regra mora em
>   `tools/quality/spans.py`, para os dois. Lambda, classe aninhada e decorador ficam na
>   mãe: não são unidade de ninguém, e tirá-los os deixaria sem medida.
> - **Árvore** (`b19a9ac`): a medida nova revelou `_iter_items` × `visit` em 0,80 no
>   `pgn_tree_panel`, a varredura dos itens de topo com a mesma forma da recursão. O
>   `visit` agora parte da raiz invisível, e um laço só serve aos dois; o filho `None` que
>   os stubs anunciam é pulado.
>
> Medido:
> - **Linhas medidas duas vezes:** 223 → 0 em `pgn_live_editor/`; 10 → 0 em `tools/quality/`.
> - **Portão sobre `pgn_live_editor/`:** 22 pares antes e depois, 0 fora da allowlist, 0
>   velhas; a allowlist não muda. Seis funções caem abaixo de `--min-tokens` sem o corpo
>   das aninhadas (`flatten_outline`, `iter_variations`, entre outras).
> - **Crapper:** saída igual byte a byte sobre 1 649 funções depois da mudança de módulo.
> - **Suíte:** 1 857 → 1 860 testes, verde em cada commit numa worktree limpa; ruff e
>   `mypy` limpos; catraca da `ui/` 127 → 126; portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **O par novo foi unido, não desculpado:** a allowlist é para semelhança de forma entre
>   assuntos diferentes; aqui a mãe e o ajudante faziam a mesma varredura.
>
> O que ficou aberto:
> - ~~**`(` que nunca fecha** no importador: decisão do dono (veja a Fase 29).~~ Fase 31.
> - O par `main` do crapper × dryer segue em 0,83 em `tools/quality/` (decisão da Fase 29).
> - Decisões do dono: o artefato de 717 MiB sobe em todo push (`if: always()`); a 4ª gravação
>   de um `.plez` com avisos tira da cadeia a última cópia legível.
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 31 — `(` que a partida não fecha vira comentário · ~1 hora

**Objetivo:** aplicar a decisão do dono sobre o `(` sem fechamento no importador.

> **Concluída em 2026-12-06**, no branch `fase-31`:
> - **`(` sem fechamento** (`7a06369`): saía cru e o editor mostrava `UNCLOSED_VARIATION`.
>   `_balance_parens` agora guarda cada `(` aberto e, no fim da partida (ou do documento,
>   sem a regra 1), põe em `{(}` os que sobraram, como já fazia com o `)` sem par.
>
> Medido:
> - **Corpus:** os 20 textos, com e sem a regra 1 (40 conversões), saem iguais byte a byte.
> - **Suíte:** 1 860 → 1 863 testes; os 3 novos falham sem a mudança. Ruff e `mypy`
>   limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **`{(}`, não fechar no fim** (dono): o livro não disse onde a variante acaba; fechá-la
>   no fim da partida diria que tudo depois dela é variante. Como comentário, os lances
>   seguem na linha em que a página os imprimiu.
>
> O que ficou aberto:
> - O par `main` do crapper × dryer segue em 0,83 em `tools/quality/` (decisão da Fase 29).
> - Decisões do dono: o artefato de 717 MiB sobe em todo push (`if: always()`); a 4ª gravação
>   de um `.plez` com avisos tira da cadeia a última cópia legível.
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 32 — O pacote completo sobe só quando o job falha · ~15 min

**Objetivo:** aplicar a decisão do dono sobre o artefato de 717 MiB.

> **Concluída em 2026-12-06**, no branch `fase-32`:
> - **Upload do pacote completo** (`9476c66`): o job `windows-diagram-ocr` passa de
>   `if: always()` para `if: failure()`. Verde, ninguém baixa a pasta; vermelho, é com ela
>   na mão que se acha a peça que o PyInstaller deixou para trás. O pacote leve e os
>   relatórios de qualidade seguem subindo sempre.
>
> O que ficou aberto:
> - ~~Decisão do dono: a 4ª gravação de um `.plez` com avisos tira da cadeia a última cópia
>   legível.~~ Fase 33.
> - O par `main` do crapper × dryer segue em 0,83 em `tools/quality/` (decisão da Fase 29).
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 33 — Original fixo do `.plez` que abriu com avisos · ~½ dia

**Objetivo:** aplicar a decisão do dono: o arquivo que abriu com avisos não sai da cadeia
de cópias.

> **Concluída em 2026-12-06**, no branch `fase-33`:
> - **Original fixo** (`79f8322`): `load_project` marca `Project.partial_source` quando o
>   projeto abre com avisos. A primeira gravação sobre esse mesmo caminho copia o arquivo
>   para `x.plez.original`, uma vez, fora da rotação de `.bak` e nunca sobrescrito (o de
>   uma sessão anterior fica). "Salvar como" noutro caminho não cria cópia, porque lá o
>   original não é sobrescrito. O aviso de abertura diz onde o original fica.
>
> Medido:
> - **Suíte:** 1 863 → 1 869 testes; dos 6 novos, 3 falham sem a mudança e 3 fixam o que
>   não pode acontecer (pin sobrescrito, pin em projeto limpo, pin no "Salvar como"). Um
>   deles dirige a janela real: abre, salva e confere os bytes e o texto do aviso. Ruff e
>   `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **O nome é `x.plez.original`:** fica fora da rotação (`.bak`, `.bak.N`, `.bak.new`) e
>   não casa com o `*.plez` do diálogo de abrir nem da lista de recentes. `x.original.plez`
>   ganharia cadeia de backup própria numa gravação.
> - **Se a cópia falha, a gravação não acontece:** o trabalho do editor continua na janela,
>   no snapshot de recuperação e cabe noutro caminho por "Salvar como"; o que só existe no
>   arquivo, não.
> - **O aviso é dado na abertura, não a cada gravação:** é quando a pessoa descobre que o
>   arquivo veio estragado.
>
> O que ficou aberto:
> - ~~A barra de status depois de salvar diz só "Projeto salvo em …"; citar o original ali
>   pediria a `save_project` devolver se fez a cópia.~~ Fase 34 (`66c3e73`).
> - O par `main` do crapper × dryer segue em 0,83 em `tools/quality/` (decisão da Fase 29).
> - Arquivos com trabalho de outra sessão: espera pelo GIL em `parse_worker`;
>   `issues.MISSING_SETUP` sem uso.

---

## Fase 34 — Auditoria nova: o que o usuário perde sem saber · ~1 dia

**Objetivo:** uma auditoria só de leitura procurou defeitos que o usuário encontra (saída
errada, perda de dados, travamento), cada um com reprodução rodada. Doze foram provados e
corrigidos aqui, um commit por defeito, fora dos arquivos com trabalho de outra sessão.

> **Concluída em 2026-12-06**, no branch `fase-34`:
> - **Importador de livro (Ctrl+Shift+L):**
>   - **Linha de tag** (`4fb8f3b`): o conversor punha `[Tag "valor"]` em comentário. Duas
>     partidas viravam uma, o `[FEN]` deixava de valer (`Rc4` virava `c4`) e os blocos de
>     diagrama do OCR ficavam órfãos. Linhas de tag agora passam intactas, em linha própria.
>   - **Idioma** (`4ad3628`): as letras de peça eram fixas em inglês, e páginas em
>     português, espanhol e alemão perdiam quase todos os lances com o diálogo dizendo
>     "Nenhuma decisão duvidosa". O conversor lê no idioma do editor, e também reticência
>     tipográfica, `O−O` com sinal de menos, figurinos, `1/2-1/2` e `1. ...Ta1`.
> - **Gravação e abertura do `.plez`:**
>   - **Somente leitura** (`41a733f`): o `.bak.new` herdava a marca e travava toda gravação
>     seguinte, mesmo depois de tirá-la do projeto; o erro original se perdia.
>   - **Nome com ponto** (`86182b8`): "Yusupov vol.2" ia ao disco sem `.plez`, escondido do
>     diálogo de abrir.
>   - **Original fixo** (`f366d34`): agora gravado atômico; um original vazio ou uma pasta no
>     lugar recusa a gravação em vez de passar por original.
>   - **Recuperação** (`09bb880`): o projeto recuperado depois de uma queda ainda guarda o
>     original fixo.
>   - **Fronteira de carga** (`b42bddf`): número enorme e JSON aninhado demais não impedem a
>     abertura nem escondem os outros snapshots de recuperação.
>   - **Autosave** (`2640ddd`): deixou de recriar e jogar fora todos os registros.
>   - **Barra de status** (`66c3e73`): a gravação que guarda o original diz onde ele ficou.
> - **Cópia, cabeçalho e relatórios:**
>   - **Copiar linha principal** (`995b48c`): parava no primeiro lance ilegível; agora o põe
>     entre chaves e segue, como o PGN exportado.
>   - **Aspa sem escape** (`c619b6f`): `[White "Smyslov "o Mago""]` partia a partida em duas
>     na exportação; agora é lido e avisado (`UNESCAPED_TAG_VALUE`).
>   - **Número da partida** (`ffdd93c`): os relatórios numeram como o painel.
> - **Formato** (`1f8f798`): o CI estava vermelho desde `c04ede1` por uma linha longa em
>   `tests/test_regressions.py`.
>
> Medido:
> - **Importador:** as 15 páginas algébricas do corpus ficam iguais ao gabarito (smyslov
>   13 → 57 lances, `capitulo_duas_partidas` 18 → 81); as 3 páginas `en` com `book_import`
>   ficam iguais byte a byte.
> - **Autosave com 76 mil registros:** 787 → 383 ms, com o `state.json` igual byte a byte.
> - **Cópia:** todos os formatos de cópia de todos os lances do corpus (2 765) comparados
>   antes e depois; só mudam os que o conserto muda.
> - **Suíte:** 1 875 → 1 942 testes, verde em cada um dos 13 commits numa worktree limpa;
>   ruff e `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **O idioma vai em `BookImportOptions`**, não num parâmetro: a reconversão sem prévia lê só
>   as opções, e um idioma fora delas sumiria nesse caminho.
> - **Original fixo inválido recusa a gravação:** o que está naquele nome é do usuário, e
>   apagar ou sobrescrever não cabe ao programa. Um original truncado pela versão antiga,
>   porém, ainda é aceito: conferir o conteúdo contrariaria "o que está lá nunca é julgado".
> - **Projeto antigo sem extensão** é regravado como `<nome>.plez`, e o arquivo velho fica.
> - **`board_at` devolve `None` depois de um lance ilegível:** não há posição certa para
>   dar, e a do parser não bate com o tabuleiro na tela.
>
> O que ficou aberto:
> - ~~**Notação descritiva no importador:** as 5 páginas descritivas do corpus perdem todos
>   os lances (157).~~ Fase 35 (`62569a4`).
> - ~~**O conversor não avisa quando um parágrafo com cara de lance não dá notação nenhuma.**~~
>   Fase 35 (`7ff866a`).
> - ~~O relatório da exportação ainda desloca o número pelas partidas que `book_analyses`
>   tira (o índice se perde em `parse_worker` e em `ui/controllers/export.py`).~~
>   Fase 36 (`f8d1776`, `8b9512e`), pelo controlador.
> - ~~`ui/chess_panel.py::_set_board_from_path` repete a parada no lance ilegível: o tabuleiro
>   mostra a posição de antes, calado. `export_games_separately` numera arquivos sem o índice
>   do painel.~~ Fase 36 (`e1341c2`, `39724ed`).
> - ~~`durable_io` não faz `fsync` do `.bak.new`, que a SPEC_V3 §2.1 pede.~~ Fase 36 (`5090ab7`).
> - Arquivos com trabalho de outra sessão: `.pgn` com CRLF perde o resultado (`$` antes de
>   `\r\n` no tokenizador); BOM no início destrói o cabeçalho da primeira partida; `{` sem
>   fechar engole o resto da partida sem aviso; comentário do lance jogado migra para a
>   variante; o re-ancoramento do parser troca um lance perdido por outro legal sem avisar;
>   espera pelo GIL em `parse_worker`; `issues.MISSING_SETUP` sem uso.
> - O par `main` do crapper × dryer segue em 0,83 em `tools/quality/` (decisão da Fase 29).

---

## Fase 35 — Notação descritiva no conversor de livro · ~½ dia

**Objetivo:** fechar os dois abertos do importador que a Fase 34 deixou: a página descritiva
que some inteira e o silêncio quando isso acontece.

> **Concluída em 2026-12-06**, no branch `fase-35`:
> - **Aviso de parágrafo perdido** (`7ff866a`): se nenhum lance sobra de um parágrafo e
>   dois ou mais sinais de notação dele (`notation_detect.SIGNALS`) ficaram sem leitura, o
>   relatório da prévia nomeia o parágrafo pelas primeiras palavras.
> - **Descritiva** (`62569a4`): `P-K4`, `Kt-KB3`, `PxP ch`, `P4R`, `C3AR` passam a ser
>   notação. Um átomo novo só delimita a palavra; quem decide se é lance é
>   `descriptive.parse_descriptive`, nas três famílias, como o resolvedor. O número sem
>   ponto só vale grudado no lance, para "EXERCICIO 47" não partir a frase. Vírgula e ponto e
>   vírgula ibéricos, `P x P` do extrator e a reticência solta das pretas também.
>
> Medido:
> - **Corpus:** as 20 páginas, convertidas no idioma de cada uma e lidas pela cadeia de
>   `test_corpus`, dão a linha principal e os nós do gabarito. As 5 descritivas iam a zero
>   (Pachman 94 lances); as 15 algébricas e as 3 com `book_import` saem iguais byte a byte.
> - **Aviso:** sinais não lidos dão 0 em cada página algébrica e 2 a 69 nas descritivas
>   antes da mudança; limiares 1, 2 e 3 dão zero falso positivo. Depois dela, zero avisos
>   nas 20 páginas.
> - **Tempo:** página de 100 KiB em SAN 53 → 67 ms; a descritiva de 27 KiB 64 → 42 ms. A
>   prévia reconverte a cada opção trocada, não a cada tecla.
> - **Suíte:** 1 942 → 1 963 testes, verde em cada commit numa worktree limpa; ruff e `mypy`
>   limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam (o código de
>   saída de cada um, agora lido de verdade pela verificação).
>
> Decisões:
> - **Nada de segunda gramática nem de número sem ponto solto:** o átomo descritivo só
>   delimita, e a tabela de `descriptive.py` decide. O número sem ponto mora dentro do átomo.
> - **O conversor não traduz descritiva para SAN:** o normalizador do editor já a lê, e o
>   conversor só precisa não a destruir.
>
> O que ficou aberto:
> - ~~**Regra 6 numa página toda sem ponto** (`1 P-K4 2 Kt-KB3`): `_split_after_ply` e
>   `_line_plies` contam lances por `\d+\.`, então a repetição de número não é detectada
>   ali.~~ Fase 36 (`02ffdd5`).
> - ~~**"diagrama 12 P4R"**: o conversor não aplica a guarda `NOT_A_MOVE_NUMBER_BEFORE` do
>   normalizador.~~ Fase 36 (`59878e0`).
> - ~~Os demais abertos da Fase 34 seguem (relatório da exportação, `chess_panel`, `fsync` do
>   `.bak.new`)~~ Fase 36; os arquivos com trabalho de outra sessão seguem.

---

## Fase 36 — Os abertos fora dos arquivos da outra sessão · ~1 dia

**Objetivo:** fechar o que as Fases 34 e 35 deixaram aberto e que não depende dos arquivos
em que outra sessão trabalha: o tabuleiro calado depois de um lance ilegível, a numeração
das exportações, o `fsync` do `.bak.new` e os dois casos raros do conversor.

> **Concluída em 2026-12-06**, no branch `fase-36`:
> - **Regra 6 sem ponto** (`02ffdd5`): numa página toda sem ponto (`1 P-K4 P-K4 2 Kt-KB3`)
>   o número repetido abre a variante. O número sem ponto só conta quando abre um lance
>   descritivo, a mesma condição do átomo da Fase 35; "EXERCICIO 47" e "London 1783"
>   seguem prosa. `_first_move_number` e `_last_move_number` passaram a ler pelo mesmo
>   caminho, e o par saiu da allowlist do dryer.
> - **"diagrama 12 P4R"** (`59878e0`): a guarda `NOT_A_MOVE_NUMBER_BEFORE` vem importada do
>   normalizador, na mesma janela curta. O número vai para a prosa e o lance fica solto,
>   onde a regra 3 decide; no contador da regra 6 ele não conta.
> - **Tabuleiro depois de um lance ilegível** (`e1341c2`): o rótulo diz "Lance ilegível
>   (16. Qz9): o tabuleiro mostra a posição antes dele". Jogar pelo tabuleiro e ancorar a
>   variante depois do buraco são recusados com o motivo; a variante no lugar do lance
>   ilegível continua, porque a posição de antes é conhecida. `_replay` substitui
>   `_fen_after` e o laço copiado.
> - **Exportar partidas separadas** (`39724ed`): o arquivo leva o número do painel
>   (`segment.index`), não a posição entre as exportadas.
> - **Laudo do livro** (`f8d1776`): `build_book_pgn` e `quarantine_rejected` recebem o
>   número de painel de cada partida; número a menos ou a mais levanta erro em vez de
>   numerar errado calado.
> - **`fsync` do `.bak.new`** (`5090ab7`): a cópia é sincronizada antes da troca, como a
>   SPEC_V3 §2.1 pede. Aberta `r+b`: no Windows o `fsync` de um handle só-leitura falha.
> - **HTML, texto e JSON** (`8b9512e`): o título "Partida N", o "# N." e o `index` do JSON
>   também saem pelo número do painel.
>
> Medido:
> - **Corpus:** as 20 páginas saem iguais byte a byte.
> - **Tempo do conversor:** página SAN de 100 KiB sem diferença medível (+1 ms, dentro do
>   ruído); a descritiva de 28 KiB 43 → 53 ms, dos quais ~7 ms são a guarda do normalizador
>   por número. Ainda abaixo dos 64 ms da Fase 34.
> - **Suíte:** 1 963 → 1 989 testes, verde em cada um dos 7 commits numa worktree limpa; ruff e `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
>
> Decisões:
> - **Selecionar e ver casas legais continua valendo no tabuleiro parado:** só a escrita é
>   recusada, e a posição de antes do buraco é real.
> - **O número vem do controlador, ao lado das partidas:** `build_games_for_export` em
>   `parse_worker` joga fora o segmento, e o arquivo é da outra sessão. Os dois filtros são o
>   mesmo predicado, e o desalinho levanta erro.
> - **O `index` do JSON estrutural passou a ser o do documento** (base 0, como antes):
>   nada no programa lê o formato de volta.
>
> O que ficou aberto:
> - `ui/controllers/book.py`: "FEN inicial pelo tabuleiro" grava a posição de antes do
>   lance ilegível quando o tabuleiro parou ali. A posição é real, e o aviso está na tela.
> - Com a regra 3 desligada, `_line_plies` conta palavra de prosa como lance
>   (`1 P-K4 P-K4 diagrama 2 P4R 2 Kt-KB3` parte depois de "diagrama"). Já era assim.
> - Arquivos com trabalho de outra sessão: `build_games_for_export` sem o índice; `.pgn`
>   com CRLF perde o resultado; BOM destrói o primeiro cabeçalho; `{` sem fechar engole o
>   resto; comentário migra para a variante; re-ancoramento troca lance perdido; espera pelo
>   GIL em `parse_worker`; `issues.MISSING_SETUP` sem uso.
> - O par `main` do crapper × dryer segue em 0,83 (decisão da Fase 29).

---

## Fase 37 — O trabalho parado das outras sessões · ~½ dia

**Objetivo:** pôr no master o que outras sessões deixaram pronto e sem commit — o diagrama
em fonte de xadrez e o "Converter seleção para algébrica" no checkout principal, e os portões
do branch `fase-24-portoes` —, revisto e passando por todos os portões, para liberar os
arquivos que as Fases 34 a 36 não podiam tocar.

> **Concluída em 2026-12-06**, no branch `fase-37`:
> - **Converter seleção para algébrica** (`49902b6`, Ctrl+Shift+N, menu do botão direito e
>   Estrutura): cada lance reconhecido do trecho vira SAN, e a vírgula ou o ponto e vírgula
>   entre dois lances vira espaço. Na revisão: o sinal do autor sumia (`P4R!` virava `e4`), e
>   trocar só pontuação dizia "0 lance(s) convertido(s)".
> - **Diagrama em fonte de xadrez** (`84e36c6`): o bloco de dez linhas da família Chess
>   Merida vira posição inicial antes do primeiro lance e ponto de conferência depois
>   (`DIAGRAM_CONFIRMED`, `DIAGRAM_MISMATCH`, `DIAGRAM_INVALID`). Na revisão: com CRLF o bloco
>   não casava nunca (L-17); um segundo diagrama inicial sobrescrevia a posição; `[FEN]`
>   recusado mais diagrama inicial fazia o painel rejogar da posição errada.
> - **Portões da `fase-24-portoes`**: intermitência medida por `tools/ci/suite_repeat.py` no
>   workflow `Intermitencia` (`39889c0`); mutação reprova abaixo de 80 % no workflow noturno
>   `Mutacao` e sai do job `quality` (`9d279d1`); `fen_tools.fen_error` dá a razão que o
>   `export_service` repetia num `try` próprio (`a59c9e4`). Os outros quatro commits do branch
>   refaziam o que o master já tem: a medição achado → teste (`conf_tests.py`, Fase 25), a
>   linha repetida nas allowlists (`allowlists.py`) e a alternância de glifos (`4a710eb`).
>
> Medido:
> - **Suíte:** 1 989 → 2 052 testes, verde em cada um dos 5 commits numa worktree limpa; ruff e `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
> - Cada recurso passa sozinho sobre o master em todos os portões (os dois são independentes).
>
> Decisões:
> - **Um commit por recurso, com as correções da revisão dentro:** o código original nunca
>   esteve num commit, e separá-lo deixaria commits vermelhos no ruff e na catraca.
>
> O que ficou aberto — decisões do dono:
> - **Converter para algébrica:** escreve sempre SAN em inglês (`Cf3` vira `Nf3`), ignorando
>   o idioma da linha principal; reescreve também o lance resolvido com pouca confiança
>   (`AUTO_CORRECTED`); o botão direito sem seleção move o cursor para a linha clicada, em
>   qualquer uso do menu.
> - **Diagrama em fonte:** `color_mismatches` (casa clara/escura trocada, sinal de bloco
>   colado torto) é calculado e não vira aviso; dois diagramas seguidos no meio da partida,
>   o primeiro não espera lances adiante; diagrama `DIAGRAM_INVALID` deixa o `{[#]}` apontando
>   a posição inicial padrão; o roque é deduzido de rei e torre nas casas de origem.
>
> O que ficou aberto — os arquivos agora livres:
> - ~~`.pgn` com CRLF perde o resultado; BOM destrói o primeiro cabeçalho; `{` sem fechar
>   engole o resto; comentário migra para a variante; re-ancoramento troca lance perdido;
>   espera pelo GIL em `parse_worker`; `issues.MISSING_SETUP` sem uso;
>   `build_games_for_export` sem o índice.~~ Fase 38.

---

## Fase 38 — Os defeitos dos arquivos liberados · ~1 dia

**Objetivo:** fechar os defeitos que as Fases 34 a 37 deixaram abertos em `tokenizer`,
`normalizer`, `pgn_headers`, `parser`, `issues` e `parse_worker`, arquivos que outra sessão
segurava até a Fase 37.

> **Concluída em 2026-12-06**, no branch `fase-38`:
> - **Resultado com CRLF** (`cbb4d8b`): o `1-0` final de um `.pgn` gravado no Windows virava
>   comentário do último lance, e a partida saía como `*`. Regra do L-17 no lookahead.
> - **BOM antes da primeira tag** (`545b60f`): `﻿[Event ...]` deixava de ser cabeçalho, a
>   tag seguinte abria outra partida e a exportação perdia o torneio. A marca opcional entra
>   na expressão única que os quatro leitores de cabeçalho usam.
> - **`{` que usou a `}` do comentário seguinte** (`66d9eb5`): três lances sumiam sem alerta.
>   `comment_is_unclosed` conta as chaves, e o `UNCLOSED_BRACE` marca da `{` aberta até o fim.
> - **Linha em branco com CRLF** (`41fa93a`): não fechava o comentário aberto, que engolia o
>   parágrafo seguinte. Achado na revisão do item anterior.
> - **Comentário que migrava para a variante** (`39887cc`): `3. Nf3 b6 {o fianchetto}
>   (1... d5 ...)` levava o comentário de `b6` para a variante de `1. d4`. Ele só passa à
>   variante quando ela reabre o lance em que o livro está.
> - **Lance que entra no lugar do perdido** (`337703b`): depois de um lance ilegível, o
>   seguinte, legal para o outro lado, era aceito calado. Agora sai `REPLACED_LOST_MOVE`, em
>   cascata do erro que o causou. No corpus só `najdorf_bg5_7qd2.txt` ganha alertas (3).
> - **Número da partida na exportação** (`3b2c4db`): `ExportGame(number, ast, start_fen)` sai
>   de `build_games_for_export`, e o contorno da Fase 36 (`book_numbers`, `numbers=`, o
>   `ValueError` de desalinho) sumiu.
> - **`issues.MISSING_SETUP`** (`e94b26d`): removido. `[FEN]` sem `[SetUp]` já é tratado por
>   derivação, e um teste prende isso.
>
> Medido:
> - **Suíte:** 2 052 → 2 063 testes, verde em cada um dos 8 commits numa worktree limpa (a primeira rodada de `39887cc` reprovou com a máquina disputada e a saída não foi guardada; mais duas rodadas dele passaram); ruff e `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
> - **Espera pelo GIL não custa mais nada:** com o preenchimento rodando e o resultado
>   descartado, o p95 por tecla é 6,0 ms; sem preenchimento, 5,9 ms (8 rodadas alternadas).
>   O `sys.setswitchinterval(0.0005)` de `__main__.py` já resolveu: com o intervalo padrão
>   o p95 vai a 199–351 ms. O `time.sleep(0)` de `ParsePipeline.fill` ficou.
> - **O que passa do orçamento é a interface recebendo o livro inteiro**, uma vez por
>   debounce: volta de ~30 ms, dos quais 14,1 ms o painel de partidas refeito com 4 273
>   linhas, 6,5 ms o tabuleiro, 3,0 ms o realce e 2,8 ms o `adopt`. Medida oficial: p95
>   17,7–21,9 ms (orçamento 16), pior volta 35–45 ms (orçamento 50).
>
> Decisões:
> - **Avisar em vez de recusar o lance trocado:** recusar levaria o resto da linha a erro em
>   cascata, o oposto do que o parser tolerante existe para fazer.
> - **O BOM é tolerado no leitor, não no carregador:** o carregador já lê `utf-8-sig`, e a
>   marca chega colando texto ou em PGN concatenado.
>
> O que ficou aberto — decisões do dono:
> - **Comentário antes de `(`:** em `1. e4 {bom} (1. d4) e5` ele apresenta a variante (o que
>   os testes travam). Alternativas: `{...}` fica sempre com o lance, como o PGN padrão; ou
>   nunca transferir.
> - **Orçamento de digitação:** aceitar o engasgo de 35–45 ms por debounce no livro de 1 MB,
>   atacar o painel de partidas, ou trocar a régua do p95 (63 amostras, oscila de 7 a 22 ms
>   sem mudança de código) pela pior volta.
> - **`{a{b}`:** hoje a `}` seguinte fecha a `{` anterior, como todo leitor de PGN; a
>   alternativa engole menos mas muda a regra de cinco módulos.
> - A mensagem do `UNCLOSED_BRACE` diz "vale até o fim da linha" também quando o comentário
>   foi até a `}` de outro.

---

## Fase 39 — As decisões do dono das Fases 37 e 38 · ~1 dia

**Objetivo:** aplicar o que o dono decidiu sobre os pontos que as Fases 37 e 38 deixaram
abertos, e registrar o que ficou como está.

> Decisões do dono (2026-12-07):
> - **Converter para algébrica escreve sempre SAN em inglês:** fica como está.
> - **Lance lido com pouca confiança:** o gesto o pula e avisa.
> - **Botão direito sem seleção move o cursor:** fica como está.
> - **Comentário entre o lance e o `(`:** continua apresentando a variante.
> - **`{a {b} c`:** a `}` seguinte fecha a `{` anterior, com o aviso da Fase 38.
> - **Casas trocadas no diagrama em fonte:** viram aviso.
> - **Diagrama em fonte não jogável:** vira comentário de texto no PGN.
> - **Engasgo de digitação no livro de 1 MB:** otimizar o painel de partidas.
>
> **Concluída em 2026-12-07**, no branch `fase-39`:
> - **Converter para algébrica pula o palpite** (`4733ac9`): fica com o texto do livro o lance
>   com `needs_review` (abaixo de `CONFIDENCE_AUTO_APPLY`, a marca que a exportação já avisa)
>   e o lido pela continuação (`CONTINUATION_CONFIDENCE`). A mensagem conta os convertidos e
>   os que ficaram para conferir. Toda tradução de descritiva também é `AUTO_CORRECTED`, então
>   pular esse código inteiro desligaria o gesto.
> - **`DIAGRAM_COLORS_SWAPPED`** (`29be3e1`): o token do diagrama leva as casas trocadas, e o
>   parser avisa sem mudar a posição.
> - **Diagrama não jogável** (`58aa734`): a marca `[#]` passou para depois da validação; no
>   bloco inválido entra `{Diagrama não jogável: <posição>}`, que o `chess.pgn` lê sem erro.
> - **Mensagem do `UNCLOSED_BRACE`** (`524012a`): diz se o comentário foi até o fim da linha
>   ou até a `}` de outro comentário.
>
> Medido:
> - **Suíte:** 2 063 → 2 073 testes, verde em cada um dos 4 commits numa worktree limpa, na primeira tentativa; ruff e `mypy` limpos; catraca da `ui/` em 126; portões de CRAP, duplicação e CONF passam.
> - **O painel de partidas já atualizava só as linhas que mudam** (`RowState`, R-401). Os
>   14,1 ms por chegada são ~2,1 ms de resumos, ~1,9 ms de varredura e ~10 ms pintando as
>   linhas que mudaram de verdade (≈2 200 numa chegada do preenchimento). Nada entrou:
>   - fatiar a pintura piorou a régua oficial: p95 19,4 → 34,2 ms e pior volta 30,6 → 56,0
>     ms, com as faixas sem se tocar (9 rodadas alternadas, máquina a 25 % de carga);
>   - resumos posicionais e menos escrita por linha poupam ~1,3 ms no micro-bench e nada
>     ponta a ponta (p95 19,3 → 19,3).
> - Medida ponta a ponta nesta máquina só vale com a carga conferida antes: com outras
>   sessões rodando, a pior volta ia a 130–490 ms nas duas versões.
>
> O que ficou aberto — decisão do dono:
> - **O engasgo do livro de 1 MB:** um `QListWidget` com 4 273 itens mostra ~30 linhas e
>   pinta as 2 200 que mudaram. Opções: modelo sob demanda (`QAbstractListModel` +
>   `QListView`, ~10 dos 14 ms, redesenho do painel); entregar o preenchimento em lotes
>   (`parse_worker`, menos chegadas sem tocar o painel); atacar `ChessPanel.on_game_parsed`
>   (6,5 ms) e `ParsePipeline.adopt` (2,8 ms); ou aceitar.
> - ~~A exportação avisa só de `needs_review`; o gesto de converter também respeita a leitura
>   pela continuação. Igualar as duas é decisão do dono.~~ Fase 42.
>
> O que ficou aberto:
> - ~~Dois diagramas seguidos no meio da partida (o primeiro não espera lances adiante) e o
>   roque deduzido de rei e torre nas casas de origem, da Fase 37.~~ Fase 42.
> - `test_engine.py::test_closing_a_hung_engine_ends_its_process` falha com a CPU disputada
>   (passou 35 de 35 sozinho).

---

## Fase 40 — Preenchimento em lotes · investigada, nada entregue

**Objetivo:** decisão do dono — entregar o preenchimento de fundo em lotes, para a interface
receber menos chegadas enquanto ele roda no livro de 1 MB.

> **Investigada em 2026-12-07; nada entrou.** A premissa não se sustenta: `ParsePipeline.fill`
> percorre o livro dentro de um só job e entrega **uma** análise, no fim; preenchimento
> cancelado não entrega nada.
>
> Medido (cenário oficial, 11 s, máquina a ~13 %):
> - **Chegadas à interface:** 4 pedidos ao `WorkerHost`, 2 preenchimentos cancelados sem
>   emitir, 2 chegadas. Dentro da janela do teste há **1**, a resposta do debounce à
>   digitação (`fill=False`); o resultado do preenchimento cai em ~11 s, fora dela.
> - **O p95 por tecla não é a análise:** de 66 voltas, a pior (41 ms) é a chegada única; as
>   quatro seguintes (29, 17, 15 e 12 ms) são voltas de tecla sem chamada de análise dentro.
>   O p95 é a 5.ª maior, isto é, trabalho do `QPlainTextEdit` num documento de 1 MB.
> - **Lotes de 250 ms pioram tudo** (2 rodadas alternadas por lado, 12,5 % de carga): p95
>   20,1 → 29,7 ms, pior volta 44,5 → 104,2 ms (reprova o teto de 100), chegadas 1 → ~20,
>   preenchimento 12,9 → 16,5 s. Cada chegada custa ~15–20 ms fixos (resumos, varredura do
>   painel, `adopt`), e os lotes multiplicam esse custo.
> - As 9 rodadas e o teste oficial 3 vezes de cada lado não foram feitos: outra sessão
>   manteve a máquina a 99–103 % e o preenchimento só alcançava 70 das 4 273 partidas. As
>   contagens acima não dependem de carga.
>
> O que ficou aberto — decisão do dono:
> - **Aceitar** (pior volta 44 ms, dentro dos 50); **atacar a pintura** do painel
>   (`QAbstractListModel` + `QListView`, Fase 39); **lotes assumindo o preço**, em troca de
>   progresso visível durante os ~13 s (medir lotes de 1–2 s antes); ou **rever a régua**,
>   medindo o editor separado da análise.
> - `test_worker_host.py::test_shutdown_never_deletes_a_running_thread` reprova com a CPU
>   saturada (100 ms para a thread pegar o job); passa sozinho.

---

## Fase 41 — O editor por tecla, medido separado da análise

**Objetivo:** decisão do dono (Fase 40) — medir o que roda a cada tecla no livro de 1 MB,
separado da análise, achar o que cresce com o documento e entregar código só se a medição
aprovar.

> **Feita em 2026-12-07; 1 commit de código.** A régua foi **ciclos de cpu da thread**
> (`QueryThreadCycleTime`): outra sessão manteve a máquina a 97–116 % a fase inteira, e o
> relógio media a carga. `time.thread_time()` não serve no Windows (passos de 15,6 ms).
>
> - **O que roda por tecla:** três ligações (`textChanged`, `contentsChange`,
>   `cursorPositionChanged`), lista fechada. `insertText` é 95–98 % da volta. Duas
>   populações: 56 teclas em 60 custam ~3 ms de cpu na rodada instrumentada; **4 custam
>   ~23 ms** e decidem o p95 — são as que refazem o painel de xadrez (`render_board` 4,6 ms,
>   `pgn_view.setHtml` 1,5 ms, `_replay` 0,75, `_mark_cursor` 0,63). Coletor de lixo 0,1 %;
>   autosave fora da janela do teste.
> - **Era defeito, não só custo:** o painel procurava o lance do cursor nos offsets da
>   análise de **antes** das teclas. Digitar `Nf3 Nc6 Bb5 a6 ` levava o tabuleiro de `a5` a
>   `Be3`, `a4` e `Nbd2`; 12 a 14 das 15 primeiras teclas mostravam outro lance.
> - **Entregue (`b3f1ebb`):** com a análise mais velha que o texto o painel não segue o
>   cursor; a análise que chega serve o movimento guardado. A marca vem do `contentsChange`
>   (o Qt o emite antes do `cursorPositionChanged`). Preço visível: tabuleiro, prévia, árvore
>   e lance corrente acertam ao fim do debounce (~400 ms no livro de 1 MB, 150 ms nos
>   pequenos). Teste novo reprova sem a correção.
> - **Antes → depois**, 9 rodadas alternadas, cpu: p95 por tecla **7,96 → 1,38 ms**
>   ([7,34–8,55] e [1,17–1,49]), pior tecla 14,7 → 4,7, soma de 60 teclas 106 → 64 ms, painel
>   refeito 5 → 2 vezes. Sem preenchimento: p95 6,69 → 1,11. Mediana se sobrepõe (~1 ms).
> - **O tamanho do livro não é a causa:** o custo por tecla é o mesmo em 100 KB, 500 KB e
>   1 MB; o `QPlainTextEdit` cru custa ~0,09 ms nos três. O que varia é quantas teclas
>   atravessam um lance.
> - **O relógio oficial ficou por medir** com a máquina livre (3 rodadas de cada lado). Uma
>   execução a 101 % de carga reprovou no relógio (p95 21,4 ms); palpite, não medição, de que
>   cai abaixo dos 16 ms. Portões verdes, CRAP incluído; suíte 2 074 na primeira tentativa.
>
> O que ficou aberto — decisão do dono:
> - **Busca binária em `find_segment_at`**, o único O(documento) que resta nos caminhos
>   quentes: 259,8 µs → 0,6 µs no 1 MB, mesma resposta; ~1 ms por chegada de análise. ~5
>   linhas; não entrou porque fica abaixo do ruído da régua.
> - **`render_board` e a prévia** continuam custando ~6 ms sempre que o lance mostrado muda
>   de verdade (seta, clique, árvore): SVG desenhado direto e prévia por nó, mudança grande.
> - **Autosave** grava o projeto inteiro a cada 200 caracteres: 15,4 ms de cpu por volta no
>   livro de 1 MB, que a régua de 60 teclas nunca vê.
> - **Separar a régua** em orçamento do editor (hoje 1,38 ms de cpu no p95) e da chegada de
>   análise (Fases 38 e 39).
> - Sob carga reprovaram e passam sozinhos ou em grupo: `test_engine` (motor travado),
>   linearidade da prosa, `test_record_alignment` e, novo na lista,
>   `test_book_open_budget.py::BookFillTests::test_the_rest_of_the_book_is_filled_in_the_background`.

---

## Fase 42 — As decisões do dono: regra única na exportação, diagramas seguidos e roque

**Objetivo:** implementar três decisões do dono tomadas em 2026-12-07, que estavam abertas
desde as Fases 37 e 39.

> **Feita em 2026-12-07; 3 commits de código.**
>
> - **Regra única (`2686a3a`) — "exportar avisa dos dois":** a regra do lance lido sem certeza
>   sai do gesto Converter para `core/move_reading.py` (`read_with_doubt`), e a exportação de
>   uma partida passa a usá-la. O diálogo vira "Leituras por conferir" e diz os dois motivos
>   (corrigido abaixo do limiar, ou lido pela continuação). Exemplo: em `2. a3 Bg4 3. C3B, BXC`
>   o `C3B` sai `Nf3` pela continuação, com confiança 0,93 e `needs_review` falso, e o aviso
>   antigo não o via. 5 testes; 2 reprovam sem a mudança.
> - **Dois diagramas seguidos (`8e80ddb`) — "os dois esperam":** o diagrama que não confere
>   vira uma fila em ordem de texto; cada um procura nos 10 meio-lances adiante onde confere,
>   mesmo com outro logo depois, e o fim da partida fecha todos. Tirar um `[#]` do meio dos
>   comentários corrige o índice dos que ainda esperam. 7 testes; 6 reprovam sem a mudança.
> - **Roque deduzido (`b0f449b`) — "deduzir e avisar":** `deduced_castling` em `font_diagram`;
>   a partida que começa de um diagrama com algum direito deduzido ganha o aviso
>   `DIAGRAM_CASTLING_DEDUCED` (warning), com as letras e o que querem dizer. Sem direito,
>   sem aviso. 7 testes; 3 reprovam sem a mudança.
>
> O que ficou aberto — decisões do dono, achadas pelos agentes:
> - **Exportação:** o payload estrutural (`export_service`, versão 1) segue marcando só
>   `needs_review`; para ferramenta externa ver a regra inteira seria chave nova, com a versão
>   subindo. ~~A exportação do **livro** não avisa de lance duvidoso nenhum, nem de
>   `needs_review`.~~ (Fase 97.) O laudo gravado ao lado do arquivo não registra os lances
>   confirmados. ~~No editor, o lance lido pela continuação sai verde ("corrigido"), não
>   amarelo.~~ (Fase 97.)
> - **Diagramas:** dois diagramas da mesma posição deixam `{[#]} {[#]}` no mesmo lance; a
>   conferência fica no **primeiro** lance que confere (numa repetição, a primeira); o
>   diagrama que nunca confere mantém o `[#]` onde o texto o pôs.
> - **Roque:** partida que parte de `[FEN]` de cabeçalho não avisa; o relógio de meio-lances
>   (0) e o en passant (`-`) do diagrama seguem deduzidos calados.
> - **Defeito anterior, corrigido na Fase 77:** diagrama com `[#]` antes do primeiro lance da linha
>   (cabeçalho `[FEN]` mais diagrama impresso antes dos lances) que confere adiante sai com
>   **duas** marcas: `add_move` copia `pending` para `comments_before` e a marca só sai da
>   lista antiga. Reproduzido igual no master de antes.
> - `services/export_service.decide_export` não tem chamador fora do próprio teste.
> - Suíte por commit 2 079 → 2 086 → 2 093, portões verdes, CRAP incluído. A 1.ª tentativa
>   de `2686a3a` e de `b0f449b` reprovou com a máquina carregada por outra sessão (saída não
>   guardada) e a 2.ª passou; os agentes viram reprovar só os testes de tempo já conhecidos.

---

## Fase 43 — Livros reais: o diagrama no ponto dele e o livro em partidas

**Objetivo:** corrigir a montagem das partidas que o teste com quatro livros reais mostrou
(2026-12-08: Hansen, *Catastrophes & Tactics 9*; de la Villa, *100 Finais*; Nimzovitsch,
*Meu Sistema*; *Playing the Stonewall Dutch* — 1 440 páginas, 1 525 diagramas, pelo caminho
Reconhecer PDF inteiro → Converter texto de livro → `.plez` → Exportar livro). Antes: 35–40 %
de `UNRECOGNIZED_MOVE` e menos da metade dos lances no PGN.

> **Feita em 2026-12-08; 4 commits de código.**
>
> - **Diagrama no ponto dele (`cd81808`):** `full_pdf_document` escrevia a página inteira e só
>   depois os blocos `[FEN]` dela, e os lances da página N partiam do diagrama da página N−1.
>   Novo `core/page_order.py`: o diagrama entra antes do primeiro bloco de texto da coluna dele
>   que começa abaixo do topo dele, fora da faixa de cabeçalho/rodapé. O reconhecimento grava
>   `text_offset` por diagrama (os blocos de `get_text("blocks")` somam exatamente o texto
>   gravado, medido nas 1 440 páginas); registro sem o campo fica no fim da página, como antes.
>   1 510 de 1 525 diagramas posicionados. 20 testes.
> - **Separador na última linha do trecho (`9603c6c`):** defeito antigo achado no caminho — o
>   `=== título ===` logo antes de um bloco de cabeçalhos sumia calado. 1 teste.
> - **Resultado fora da variante (`1ed033c`):** a regra 6 (variante pela numeração) prendia o
>   `1-0` final num parêntese, e a partida exportava `[Result "*"]`. 1 teste.
> - **Livro em partidas (`e08d258`) — decisões do dono "cabeçalhos PGN" e "o resultado encerra
>   a partida":** novo `core/book_games.py`, antes de `_split_regions`. `Game # 9`, `GAME 3`,
>   `Partida 17`, `FINAL 4` abrem partida, e as linhas seguintes preenchem White, Black,
>   WhiteElo, BlackElo, ECO, Event e Date só quando casam; o resultado que fecha a linha
>   (hífen, travessão, ½) encerra a partida. 325 títulos e 273 resultados nos quatro livros,
>   sem falso positivo achado; 13 resultados citados no meio da linha recusados. Ligado pela
>   opção `exercises_to_games`, cujo rótulo agora diz o que ela faz. 16 testes.
> - **Os quatro livros, antes → depois:** não reconhecidos 19 377 → 13 175 (−32 %); lances no
>   PGN 13 118 → 22 020 (+68 %); Hansen 897 → 4 291. Seis partidas conferidas à mão (cabeçalhos,
>   primeiro e último lance, resultado) e cinco diagramas no ponto certo. Saídas em
>   `testes-livros/fase-43/`, fora do repositório.
> - Suíte por commit 2 094 → 2 095 → 2 111 → 2 131, todas na 1.ª tentativa; portões verdes,
>   CRAP incluído.
>
> O que ficou aberto:
> - ~~**Diagrama no meio da partida** ainda abre partida nova (Hansen: 278 segmentos para 146
>   partidas).~~ Fase 44.
> - ~~**Lado a jogar** do diagrama vem do padrão em 61 de 126 no Hansen e barra os lances
>   seguintes.~~ Fase 44.
> - **Casas marcadas viram peça** (*100 Finais*, p. 41) e 88–98 % dos diagramas ficam pendentes
>   de revisão mesmo certos.
> - ~~15 diagramas sem posição (página sem texto, ou coluna estreita que não sobrepõe o
>   diagrama): ficam no fim da página. Reserva só por altura arriscaria página de duas colunas.~~
>   Fase 49: 12 dos 15.
> - ~~`FINAL N` abre partida no *100 Finais*; o título do capítulo embaixo dele fica como
>   comentário, não em `Event`.~~ Fase 49. A linha de evento vai para `Event` mesmo quando é só a cidade.
> - "Partidas que não conferem" não compara através desta fase: segmentos sem lance (que
>   passam de graça) caíram de 427 para 117.
> - Ambiente: a `.venv` do projeto não tem o extra `diagram-ocr`, e o teste usou a do
>   ChessVisionOFF_Puro, sem OCR de texto; livros escaneados ficaram de fora.

---

## Fase 44 — O diagrama do meio da partida e o lado a jogar

**Objetivo:** as duas pendências da Fase 43 nos livros reais, com quatro decisões do dono
tomadas em 2026-12-09: o diagrama cuja posição a partida alcança "vira marca [#]"; o lado a
jogar que o reconhecimento chutou é "deduzido e avisado"; o diagrama confirmado pelos lances
sai "aceito sozinho" na revisão; a prévia mais lenta da conversão de livro é "aceita".

> **Feita em 2026-12-09; 6 commits de código.**
>
> - **Diagrama vira marca (`050f990`):** novo `core/diagram_merge.py`, no fim de
>   `convert_book_text`. O segmento aberto por bloco `DiagramOCR` cuja colocação de peças é a
>   de um dos últimos 10 meio-lances da linha principal da partida anterior perde o bloco e
>   ganha `{[#]}` depois do lance que leva à posição; as partes viram uma partida, em cadeia.
>   Segmento aberto por separador nunca junta. Variante não conta (23 junções a mais, 13 delas
>   a 8 lances ou mais do fim). 22 testes.
> - **Lado deduzido (`a274fc2`):** o bloco do diagrama ganha `[DiagramOCRSide "<side_source>"]`;
>   só `default` é adivinhado (bloco sem a tag não deduz). O parser escolhe entre a vez lida, a
>   trocada e a trocada com o número impresso, pelos lances legais e depois pela pontuação de
>   âncora de variante, e avisa `DIAGRAM_SIDE_DEDUCED`. Régua independente (a vez verdadeira
>   pelas partidas do próprio livro): 108 certas, 6 erradas, número do lance certo em 105 de
>   108. As erradas são do livro que oferece alternativa ao lance que o diagrama já mostra
>   jogado. 17 testes.
> - **Revisão acha a marca (`0b4cdec`):** a junção destruía a âncora (`Site` + `DiagramOCR`) e o
>   duplo clique escrevia uma segunda cópia do bloco, cortando a partida em edição. O comentário
>   do diagrama vai junto da marca; `diagram_text.place_in_text` (no lugar de `has_block`) acha o
>   bloco ou a marca; `sync_reviewed_blocks` conta à parte os juntados.
> - **Aceito sozinho (`e5252b2`):** `side_source = "moves"` entra em `CONFIRMED_SOURCES` com
>   `"manual"`, e `apply_confirmed_fen` grava a FEN inteira da partida no lance da marca; a
>   política da R-505 julga de novo. Só registro pendente muda; rejeição humana fica. Aplicar a
>   conversão aceita os registros e aplica o texto num Ctrl+Z só. 17 testes.
> - **CRAP (`a928717`, `dab46af`):** `_rewrite` (cc 11) e `sync_reviewed_blocks` (cc 15) passaram
>   do limite com a tag do lado e a passada pelas marcas; partidas em funções pequenas, sem
>   mudança de comportamento.
> - **Os quatro livros** (os `.jsonl` da Fase 43): não reconhecidos 13 175 → 10 218 (19 377 no
>   começo, −47 %); lances no PGN 22 020 → 23 658; Hansen 278 → 171 segmentos para 146 partidas
>   (164 exportadas), pendentes de revisão 123 → 19; 156 diagramas viraram marca e saíram aceitos,
>   nenhum ilegal e nenhum com a colocação trocada. Saídas em `testes-livros/fase-44/`.
> - Suíte por commit 2 153 → 2 170 → 2 183 → 2 201 → 2 201 → 2 201, todas na 1.ª tentativa;
>   portões verdes, CRAP incluído.
>
> O que ficou aberto:
> - ~~**Roque:** todo diagrama lido sai com roque `-` (`infer_castling_rights` do OCR), então `O-O`
>   depois de um diagrama é ilegal.~~ Fase 45.
> - ~~**Frase que diz o lado:** "How should White best continue?" e "What is Black's best
>   continuation?" desempatam os 6 erros da dedução, mas `core/side_to_move.py` só conhece
>   "Black to move".~~ Fase 45.
> - ~~**Lado lido e contrariado pelo lance:** 33 de 268 diagramas não `default`; ficam calados.~~ Fase 46.
> - ~~**Desfazer** a conversão devolve o texto e deixa o registro aceito (decisão de revisão nunca
>   esteve na pilha de desfazer). 8 registros já aceitos pela política da leitura não recebem a
>   FEN da partida; `castling_source` fica como a leitura o deixou.~~ Fase 48 (o desfazer).
> - ~~**Âncora da marca** é (página, número) do comentário, sem o nome do PDF: dois PDFs no mesmo
>   projeto com o mesmo par não se distinguem (o pior caso deixa de escrever um bloco).~~ Fase 48.
> - ~~Diagrama rejeitado que virou marca não entra na quarentena da exportação.~~ Fase 46.
> - A prévia do diálogo de conversão: ~0,8 → ~5,9 s por clique no Stonewall (aceito pelo dono).
> - ~~`docs/SPEC_V3.md` 6.3/6.4 não lista `"moves"` nem `CONFIRMED_SOURCES` (o `"manual"` também
>   nunca esteve lá).~~ Fase 47.
> - Casas marcadas viram peça (*100 Finais*, p. 41); ~~15 diagramas sem posição na página~~ (Fase 49).

---

## Fase 45 — O roque do diagrama, a pergunta que diz o lado e o número de lance

**Objetivo:** duas pendências da Fase 44, com duas decisões do dono de 2026-12-09: o roque do
diagrama de PDF é "deduzido da posição" (com aviso, como o diagrama de fonte da Fase 42), e a
partida que parte de um diagrama "adota o número impresso" de lance. Primeira fase do pedido
do dono de levar as Fases 45 a 50 até o merge.

> **Feita em 2026-12-09; 4 commits de código.**
>
> - **A pergunta diz o lado (`cfefefe`):** `side_to_move.asked_side`, fonte `question` (a mais
>   fraca): só oração terminada em `?` com o lado como sujeito de quem vai jogar ("How should
>   Black best continue?", "What is White's best move?", "Como as brancas devem...?"). Lida por
>   grupo de legenda; não desmente lance numerado da legenda. Hansen re-reconhecido: `default`
>   61 → 23; régua da vez verdadeira 83 certas/26 erradas → 99/10, nenhuma certa virou errada;
>   48 disparos em 39 651 linhas dos quatro livros, todos do grupo do próprio diagrama. 25 testes.
> - **Roque deduzido (`1dbfdd8`, `92db2fe`):** a FEN do registro leva o roque inferido
>   (`provenance.castling_deduced`; `fen_castling`, da O-04, saiu); o bloco ganha
>   `[DiagramOCRCastling "1"]` e o parser avisa `DIAGRAM_CASTLING_DEDUCED`. Revisão humana cala
>   a tag. `record_fen` dá o roque também ao registro já gravado, sem reler o PDF. 275 avisos;
>   roques não reconhecidos logo depois de diagrama 270 → 145 (os 145 restantes têm casas
>   ocupadas ou vez trocada); contra as partidas do próprio livro, 91 de 93 deduções iguais.
> - **Número impresso (`999cbb1`):** `_renumbered_start` decide sozinho "pegar o número impresso
>   se a vez confere", para a vez deduzida da Fase 44 e para todo `[FEN]` com tag `DiagramOCR`.
>   `[FEN]` posto à mão e a posição inicial padrão não renumeram; sem aviso (só o contador muda).
>   A partida no lance 1 lia as citações seguintes como continuação. 401 de 1 360 partidas de
>   diagrama renumeradas, todas só no número. 14 testes.
> - **Os quatro livros:** não reconhecidos 10 218 → 8 675 (19 377 no começo, −55 %); lances no
>   PGN 23 658 → 24 198. Saídas em `testes-livros/fase-45/`.
> - Suíte por commit 2 229 → 2 249 → 2 256 → 2 271, todas na 1.ª tentativa; portões verdes, CRAP
>   incluído.
>
> O que ficou aberto:
> - ~~Citação coletada engole `(` e deixa o `)` sem variante: `UNBALANCED_PAREN` +11 nos quatro
>   livros (`_citation_end`).~~ Fase 46.
> - Stonewall p. 489: o diagrama no lance 20 seguido de uma conclusão que recomeça em `1.d4`
>   vai para o lance 1 (1 de 401). Adotar o impresso só quando a FEN está no lance 1 acertaria
>   esse e erraria 5.
> - Pronome sem lado ("Elas podem vencer?", 30 e tantas no *100 Finais*) e pergunta no passado
>   ("What did Black miss?") não decidem. Decisão do dono de 2026-12-09: o pronome continua sem decidir.
> - `[DiagramOCRSide]` e `[DiagramOCRCastling]` vão para o PGN exportado. Decisão do dono de
>   2026-12-09: manter.
> - `semantics.infer_castling_rights` e `font_diagram.deduced_castling` são a mesma regra em
>   dois lugares; `_first_move_number_after` (fonte) e `_printed_start_number` (PDF) leem o
>   número impresso de formas diferentes.

---

## Fase 46 — A citação e o parêntese, o lado contrariado e o rejeitado confirmado

**Objetivo:** a pendência da citação aberta na Fase 45 e duas decisões do dono de 2026-12-09
sobre itens abertos da Fase 44: o diagrama cujo lado lido o lance contraria vai "à revisão", e o
diagrama rejeitado que a partida confirma é "juntado e avisado".

> **Feita em 2026-12-09; 3 commits de código.**
>
> - **Citação (`50d3275`):** `_citation_end` varria os tokens plana: `)` encerrava a citação em
>   qualquer profundidade e `(` não encerrava nada. A citação engolia o `(`, e o `)` voltava sem
>   variante aberta (`UNBALANCED_PAREN`) ou fechava calado uma variante de verdade.
>   `_variation_pair_end` faz a citação saltar o par inteiro; `(` sem par a encerra antes dele.
>   Quatro livros: `UNBALANCED_PAREN` 236 → 44; não reconhecidos 8 675 → 7 983; partidas que
>   exportam limpas 793 → 819. A linha principal perde 293 lances, que são lances citados indo
>   para o comentário. 3 testes.
> - **Lado contrariado (`0157030`):** `merge_confirmed_diagrams` lê o primeiro lance da partida
>   que parte de cada bloco não juntado, só quando a vez foi lida da página
>   (`diagram_text.side_was_read`). Contraria quando o outro lado pode jogar o lance e, além
>   disso, o número impresso o dá ao outro lado ou a vez lida não o joga. O registro ganha
>   `side_contradicted`, e a R-505 ganha `ReviewReason.SIDE_CONTRADICTED` (rótulo na fila:
>   "lance contraria o lado"). A posição não muda, e decisão humana não é sobreposta.
>   `accept_merged_diagrams` virou `apply_diagram_verdicts`, e `BookImportReport.diagram_verdicts`
>   leva todos os vereditos. Quatro livros: 12 voltam à fila (1/1/0/10), 8 deles saindo de aceito
>   pela máquina; a régua da vez verdadeira não acha leitura certa entre eles. A regra da medição
>   da Fase 44 daria 23, com 2 falsos positivos conferidos à mão (lance que nenhum lado joga: o
>   livro repetindo a abertura, ou uma continuação oferecida). 22 testes.
> - **Rejeitado confirmado (`6d7f39c`):** `split_by_the_mark` separa os rejeitados pela mesma
>   pergunta da quarentena (`place_in_text(...).merged`); `confirm_diagram_export` avisa que a
>   posição virou marca `{[#]}` e que a partida vai ao PGN. 5 testes.
> - Suíte por commit 2 274 → 2 296 → 2 301, todas na 1.ª tentativa; portões verdes.
>   Saídas em `testes-livros/fase-46/`.
>
> O que ficou aberto:
> - ~~44 `)` soltos do texto do PDF, fora de citação (decisão do dono: a conversão descarta; Fase 47).~~
>   Fase 47: a premissa era falsa (o `(` existia); conserto no analisador.
> - ~~`_is_backward_reference` toma por citação um lance de partida quando o livro reimprime um
>   número já passado (Hansen Game 8): a citação deveria pedir mais evidência que "número menor".~~ Fase 48.
> - ~~`SPEC_V3.md` 5.4 (a citação e os parênteses) e 6.4 (`SIDE_CONTRADICTED`, `moves`) por pôr em dia.~~ Fase 47.
> - O laudo `.report.txt` da exportação conta os rejeitados sem separar os que viraram marca.
> - O lado contrariado custa +0,4 s (+7 %) na conversão do Stonewall.

---

## Fase 47 — O parêntese que o analisador desfazia, o separador comprido e a SPEC

**Objetivo:** os 44 `UNBALANCED_PAREN` que a Fase 46 deixou nos quatro livros. O dono decidiu
primeiro que "a conversão descarta" o `)` solto; a medição mostrou que a premissa era falsa e,
com o custo medido das duas variantes na conversão, o dono decidiu "consertar o analisador".

> **Feita em 2026-12-09; 3 commits.**
>
> - **`)` da variante sem âncora (`77d8acf`):** nos 44 casos o `(` existe e casa.
>   `_open_variation` avisa `ORPHAN_VARIATION` sem empilhar quadro, e o `)` do mesmo par
>   chegava a `_close_variation` com a pilha vazia. `_ParseState.ignored_opens` conta os `(`
>   descartados, e o `)` deles é consumido calado. Quatro livros: `UNBALANCED_PAREN` 15/0/24/5
>   → 0, com o PGN byte a byte igual. Descartar na conversão custaria 49 lances da linha
>   principal (descartando o par) ou 28 lances ilegais (descartando só o `)`). 4 testes.
> - **Separador comprido (`7d04977`):** `_continues_paragraph` não perguntava se a linha de
>   cima era separador. Um `=== ... ===` que batesse na margem colava a linha de baixo, e as
>   duas partidas saíam como uma. Latente: 0 de 285 separadores chegam ao limiar. 1 teste.
> - **SPEC (`4ffd9ab`):** 5.4/R-204 (a citação e os parênteses), 5.8
>   (`DIAGRAM_CASTLING_DEDUCED`), 6.3 (o roque deduzido; a SPEC dizia o contrário do código),
>   6.4 (`SIDE_CONTRADICTED`, `castling_deduced`), 6.5 (a legalidade sobrepõe a declaração
>   textual; a SPEC a punha como a mais fraca) e 6.6 nova (o número de lance impresso).
> - Suíte por commit 2 305 → 2 306 → 2 306; portões verdes. Saídas em `testes-livros/fase-47/`.
>
> O que ficou aberto:
> - Os 44 `ORPHAN_VARIATION`: em 34 deles o bloco `[FEN]` do diagrama corta a partida no meio
>   do parágrafo, e a variante seguinte perde o lance a que se ancorava.
> - ~~A vez decidida por pergunta se registra como `text` (`semantics._declared_source`)~~ (Fase 50),
>   e `"database"` está no vocabulário de `side_source` sem que nada a emita.

---

## Fase 48 — O Ctrl+Z da conversão, a âncora com o PDF e a partida retomada

**Objetivo:** três itens abertos das Fases 44 e 46, sem decisão nova do dono: o Ctrl+Z da
conversão de livro não devolvia os registros de diagrama, a marca `{[#]}` não sabia de que PDF
era, e a reimpressão de lances já jogados virava citação.

> **Feita em 2026-12-09; 3 commits de código.**
>
> - **Ctrl+Z da conversão (`c4089a8`):** o editor desfaz pelo `QTextDocument`, que não tem onde
>   guardar mudança fora do texto. `ui/controllers/record_undo.DiagramRecordUndo` pendura a
>   mudança dos registros na altura da pilha do texto (`availableUndoSteps`): cair abaixo dela
>   desfaz, subir de volta refaz, e `undoCommandAdded` descarta o refazer. Trocar de projeto
>   esquece a pilha. Decisão manual de revisão continua fora. 7 testes pela janela real; custo
>   de 38 ms por conversão no Stonewall.
> - **Âncora com o PDF (`5d5e2bd`):** pior que o previsto. Com dois PDFs no mesmo (página,
>   número), a junção emitia duas edições no mesmo trecho e `apply_edits` comia lances entre as
>   marcas. O comentário da marca leva o PDF na origem (`mark_comment`, `with_pdf_in_origin`,
>   tirado do `[Site]` do bloco). O comentário do bloco não leva: escrito antes da conversão,
>   ele entra na largura de coluna que `join_wrapped_lines` infere (`max(len(line))`), e o
>   nome longo do Hansen mudava a remontagem dos parágrafos (medido: 105 juntados em vez de
>   108). Marca antiga casa pela página. Os quatro livros têm os mesmos números; só o `.pgn`
>   cresce pelo nome.
> - **Partida retomada (`79b8ed7`):** o número reimpresso nomeia um meio-lance da linha ativa,
>   o trecho repete a linha até o último lance jogado e o lance seguinte é legal: é retomada, a
>   repetição vira comentário com o alerta `info` novo `GAME_RESUMED`. Repetir só parte da
>   linha continua sendo citação (alternativa). Das 736 citações dos quatro livros, as 25 que
>   repetem lance foram conferidas uma a uma: 10 retomadas, 15 alternativas. Lances no PGN
>   23 644 → 23 671. O teste da R-704 trocou a entrada (a forma antiga é a da retomada).
> - Suíte por commit 2 312 → 2 323 → 2 328; portões verdes. Saídas em `testes-livros/fase-48/`.
>
> O que ficou aberto:
> - `join_wrapped_lines` conta na largura da coluna as linhas que o próprio programa escreveu.
> - Texto antigo com dois PDFs no mesmo (página, número): nenhuma das marcas é reescrita.
> - Retomada depois de análise que entrou na linha principal (Stonewall seg. 110, Hansen
>   seg. 14): a repetição não chega ao fim da linha. A raiz é a variante irmã impressa sem `(`.
> - `GAME_RESUMED` fora da tabela de alertas da SPEC (5.8).

---

## Fase 49 — O título do capítulo no `Event` e o diagrama posicionado pela altura

**Objetivo:** dois itens abertos da Fase 43, com decisões do dono de 2026-12-09: o título do
capítulo embaixo de `FINAL N` vai para o `Event` ("juntar no Event"), e o diagrama sem texto
na coluna dele ganha posição pela altura ("reserva por altura").

> **Feita em 2026-12-09; 2 commits de código.**
>
> - **Título no `Event` (`5f4a5b0`):** `book_games._opening_without_players`: sob título de
>   `TITLED_SECTION_WORDS` (só `final`) sem linha de jogadores, até duas linhas sem lance
>   (`candidates.looks_like_move`; enfeite, cabeçalho e resultado recusados) viram
>   `[Event "FINAL 4 — <título>"]`. A segunda linha só entra se continua a primeira (hífen,
>   minúscula ou dígito). Escrito como tag e não no `===`: título longo no separador batia na
>   margem. `Partida N` sem jogadores ficou de fora (os 3 casos do *Meu Sistema* são nomes de
>   jogador mal lidos). Os 100 títulos conferidos à mão; 119 comentários a menos, nenhum lance
>   muda. 10 testes.
> - **Reserva por altura (`95f3e67`):** `page_order.diagram_text_offset`: sem bloco na coluna do
>   diagrama, vale o primeiro bloco de corpo que começa abaixo do topo dele (`_first_below`).
>   12 dos 15 ganham posição (8 exercícios do *100 Finais*, a pergunta passa a vir depois da
>   posição; 4 sumários do *Stonewall*), nenhum perde, os outros 1 510 iguais; os 3 restantes
>   estão em páginas sem corpo. O worker de verdade nas páginas afetadas dá os mesmos offsets.
>   No *Stonewall*, um diagrama a mais juntado, PGN +93 lances e +17 não reconhecidos (linhas
>   do sumário lidas a partir da posição do capítulo). 5 testes.
> - Suíte por commit 2 339 → 2 343; portões verdes. Saídas em `testes-livros/fase-49/` (os
>   `.jsonl` com `text_offset` recalculado pela regra nova).
>
> O que ficou aberto:
> - `GameMarks.titles_without_headers` passou a significar "sem jogadores", e a nota da
>   conversão ainda diz que essas partidas "ficaram só com o título".

---

## Fase 50 — A origem "da pergunta do livro", o número de prosa, a promoção sem `=` e a variante que fecha

**Objetivo:** duas decisões do dono de 2026-12-09: a vez decidida pela pergunta ganha "origem
própria", e o número de prosa é "corrigido na conversão". A segunda expôs dois defeitos antigos,
e o dono mandou "consertar os dois" na mesma fase. Última fase do pedido de levar as Fases 45 a
50 até o merge.

> **Feita em 2026-12-09; 5 commits de código.**
>
> - **Origem `question` (`7da8ad7`, `5730784`):** `semantics._declared_source` trocava toda
>   origem fora de `_TEXT_SOURCES` por `text`, e `question` não estava lá. Agora o registro e a
>   tag gravam `question`. `side_source_label` é o lugar único dos rótulos (`moves`, o valor mais
>   comum no Hansen, ganhou o seu). A fila mostra `w (da pergunta do livro)`, e a busca casa o
>   valor cru e o rótulo. Toda regra de "a vez saiu da página?" já tratava `question` como as
>   outras leituras. Hansen re-reconhecido: só `side_source` muda, em 45 registros. Registros
>   antigos continuam `text`.
> - **Número de prosa (`f2853bf`):** `Chapter 6.` e `Final 9.` abriam citação falsa (11 casos,
>   91 lances). A guarda `_guarded_number` só era perguntada pelo número grudado num lance
>   descritivo; `_guarded_number_tokens` a pergunta também pelo número solto com ponto.
>   `NOT_A_MOVE_NUMBER_BEFORE` ganha final, section e paragraph. Dos 329 números soltos dos
>   quatro livros, os 157 com palavra encostada são todos prosa.
> - **Promoção sem `=` (`740b9e6`):** `e1N` ia para o comentário no conversor e virava `e1` + NAG
>   `N` no tokenizador. Agora `[a-h](x[a-h])?[18][peça]` é promoção: peão nenhum chega à 1.ª ou
>   à 8.ª fila sem promover, então `Re8N` continua sendo novidade. 48 grafias mudam de tipo, todas
>   promoção.
> - **Variante alternativa fecha (`0a19712`):** `_Spine` desempatava sempre a favor do nível mais
>   fundo, e `21...Ke7` continua tanto `21.Re1` quanto `21.g4`. `_Level.holds` guarda o lance que
>   a variante substitui e só a mantém aberta depois do ponto em que a linha de fora retoma. Há
>   três exceções tipográficas, todas medidas (grupo de rótulos, trecho que começa por prosa,
>   dois-pontos que anuncia continuação). `add_group` agora fecha variante, nunca abre. Partida
>   110 do *Meu Sistema*: 2 → 75 lances.
> - **Os quatro livros:** não reconhecidos 8 000 → 7 822 (19 377 no começo das Fases 43–50,
>   −60 %); lances no PGN 23 764 → 24 197; linha principal 14 882 → 15 301; partidas que
>   exportam limpas 816 → 830. Saídas em `testes-livros/fase-50/`.
> - Suíte por commit 2 346 → 2 350 → 2 353 → 2 360 → 2 367, todas na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - ~~A marca de novidade grudada no lance (`2.Nf3N`) vira prosa na conversão: são 77 grafias
>   diferentes no *Stonewall*.~~ (Fase 51)
> - ~~A promoção sai no PGN sem `=`, como o livro a escreve (python-chess lê; outros programas
>   talvez não). `candidates.PROMOTION_RE` não traduz a promoção sem `=` de outro idioma (`e1C`).~~ (Fase 51)
> - ~~Uma alternativa continuada na linha de baixo sem dois-pontos fecha cedo (*Meu Sistema*,
>   p. 152). `A) 5.Bf4!?` repete o lance da linha principal e sai duplicado.~~ (Fase 51)
> - ~~`lance`, `move` e `jugada` ficaram fora da tabela de palavras de referência (18 números
>   soltos). O ponto opcional da tabela também nega o número depois de "desse final.".~~ (Fase 51)

---

## Fase 51 — Palavras de referência, promoção `=Q`, novidade `$146`, alternativa na linha de baixo e o índice do livro

**Objetivo:** os quatro itens abertos da Fase 50, com três decisões do dono de 2026-12-09: a
promoção sai no padrão `f8=Q` (o sinal de xeque fica o do livro), a novidade colada vira lance +
`$146`, e as linhas de índice e abertura de capítulo viram comentário.

> **Feita em 2026-12-09; 7 commits de código.**
>
> - **Palavras de referência (`23fd2f5`, `8bdfed3`):** `lance`, `move` e `jugada` entram em
>   `NOT_A_MOVE_NUMBER_BEFORE`; os 18 números soltos dos quatro livros atrás delas são todos prosa
>   ("após o lance 9.", "won on move 88."). A tabela se divide em `_REFERENCE_NOUN` (sem ponto
>   entre palavra e número) e `_REFERENCE_ABBREVIATION` (`p.`, `fig.`, ponto opcional): o ponto que
>   fecha a frase deixa de negar o número de lance seguinte ("desse final. 2 P-K4"; 92 → 0 na
>   tabela, latente nos quatro livros porque o número estava grudado no lance).
> - **Alternativa na linha de baixo (`6471154`):** `_announces_more` virou `_runs_on`: o trecho
>   que acaba em prosa sem ponto final (letra ou dois-pontos) continua a alternativa. Regra lida das
>   237 decisões dos quatro livros pela última letra (185 ponto, 32 letra, 16 marca de página, 4
>   glifo), sem sobreposição. Partida 93 do *Meu Sistema* (p. 152): 27 → 49 lances na linha
>   principal; partida 110 continua com 75.
> - **Promoção `=` (`c2a088e`):** o caminho do token já legal em `parser._build_move_node`
>   guardava a grafia do livro (python-chess aceita `f8Q`); agora passa por
>   `candidates.standard_promotion`, que insere só o `=`. `PAWN_TO_LAST_RANK` é o lugar único da
>   regra "peão na 1.ª ou 8.ª fila promove", lido por tokenizer, conversor e `PROMOTION_RE` (que
>   passa a traduzir `bxa8C` sem `=`). 38 promoções sem `=` no movetext → 0.
> - **Novidade `$146` (`13b3b30`):** `_NAG_ALT` do conversor só tinha os glifos seguros e não
>   conhecia `nag_table.suffix_nag_pattern()`; o átomo `c5N` falhava e a palavra levava o trecho
>   para o comentário. 62 `$146` no *Stonewall*; 19 grafias viram alerta de lance (o lance agora é
>   visto e não pode ser jogado ali) e 14 seguem em prosa.
> - **Índice vira comentário (`7916f0e`, `d0611a1`):** a linha com rótulo que acaba em número de
>   página solto (`A) 5.Bf4!? Game 7 58`) é entrada de índice: 260 nos quatro livros, todas no
>   *Stonewall* (aberturas de capítulo e o `Variation Index`), contra 151 títulos de seção que
>   acabam em lance. `_Chunk.listing` manda a linha inteira para comentário. A frase que anuncia as
>   seções ("with A) 8.a4, B) 8.Bb2 and C) 8.Ne5") não joga os lances: `_announced_by_a_label`
>   pergunta pelo `)` que o parágrafo não abriu. Lance repetido no mesmo ponto da linha: 24 → 1.
> - **Os quatro livros:** não reconhecidos 7 822 → 7 694; lances no PGN 24 197 → 24 085 (o
>   *Stonewall* perde os 450 lances do índice); linha principal 15 301 → 15 428; partidas
>   exportadas 1 745 → 1 740 (4 diagramas a mais juntados); exportadas menos reprovadas no
>   round-trip 839 → 846, nenhuma partida que exportava limpa passou a reprovar. python-chess lê
>   todas, 0 erro. Saídas em `testes-livros/fase-51/`. (O "830" da Fase 50 media outra coisa; pela
>   conta exportadas − reprovadas a Fase 50 dá 839.)
> - Suíte por commit 2 367 → 2 369 → 2 372 → 2 376 → 2 380 → 2 383 → 2 386 → 2 390, todas na
>   1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - ~~`5.Nh3` impresso antes do título `A) 5.Bf4!?` (*Stonewall*, p. 107) entra na linha como
>   segundo quinto lance; virar variante do título pede olhar o grupo de baixo, e `add_group` fecha
>   variante mas nunca abre.~~ (Fase 52) Sobram 149 meios-lances que não avançam no *Stonewall* (eram 219).
> - ~~O teste `test_a_label_group_closes_the_alternative_it_left_behind` ainda afirma um duplicado,
>   com uma página que o livro não imprime; é o único guarda de "o grupo fecha a alternativa".~~ (Fase 52)
> - ~~Novidade: 19 lances com `N` que não se jogam ali e 14 grafias ainda em prosa (regra de citação).~~
>   (Fase 52: 14 → 6 em prosa; os 19 alertas não são da regra de citação.)
>   `4.0-0N` (roque com zeros) não fecha átomo; 0 casos nos livros.
> - `jugada` entrou sem caso medido (0 nos livros), por simetria com as outras palavras em espanhol.
> - ~~51 casos de "o lance 2.exd5" (número grudado no lance depois da palavra) continuam lance pela
>   regra da Fase 50; o dano não foi medido.~~ (Fase 52)

---

## Fase 52 — A nota lateral vira variante do título, o lance só nomeado e o meio-lance seguinte

**Objetivo:** os itens abertos da Fase 51, com a decisão do dono de 2026-12-10: a nota lateral
impressa acima do título vira "variante do título".

> **Feita em 2026-12-10; 4 commits de código.**
>
> - **Nota lateral vira variante do título (`9399040`):** `_Spine._take_side_note` tira do fim da
>   linha os parágrafos que começam no meio-lance do grupo, e `add_group` os põe entre parênteses
>   logo depois do primeiro lance do grupo: `5.Bf4!? ( 5.Nh3 {...} )`. Regra lida dos 139 grupos de
>   rótulo dos quatro livros: em 14 o lance do rótulo já está na linha; em 8 um parágrafo começa
>   nesse meio-lance, e 6 viram variante (as 2 de fora são rótulos que o leitor de PDF quebrou,
>   `A3 )`). Os 6 restantes dos 14 têm o lance dentro de uma frase que o chama de linha. 6 páginas
>   do *Stonewall*; meios-lances que não avançam 149 → 142. `add_group` agora abre variante.
> - **Teste do guarda (`f652d69`):** `test_a_label_group_closes_the_alternative_it_left_behind`
>   usa uma página no formato que o livro imprime e não espera mais duplicado. O guarda é real: 30
>   grupos dos quatro livros fecham variante em `add_group`.
> - **Lance só nomeado (`c20506a`):** "o lance 3...d6 é incômodo" jogava o lance (55 casos com
>   `lance`/`move`; 37 chegavam ao movetext, 22 legais e jogados sem alerta). `_is_citation`
>   ganha `_named_and_not_played_on`: a palavra encostada nomeia o lance e a página não continua a
>   partir dele. 27 de 49 viram prosa; os 4 lances a jogar de verdade estão entre os 22 que ficam.
>   `LiveTextNormalizer.MOVE_NOUN` é a lista única, lida por `_REFERENCE_NOUN`.
> - **Meio-lance seguinte na frase (`e5da74d`):** o nível guardava `started: bool`, e uma vez
>   promovido qualquer trecho, todo trecho cercado de prosa virava citação — inclusive o meio-lance
>   que segue o último jogado ("and now 13...b6N seems easiest"). O nível guarda o último
>   meio-lance jogado, e a numeração da página decide: o seguinte continua, outro número cita.
>   Novidades jogadas no *Stonewall* 62 → 71; em prosa 14 → 6, todas citações que o livro marca.
> - **Os quatro livros:** não reconhecidos 7 694 → 7 634; lances no PGN 24 085 → 24 597;
>   linha principal 15 428 → 15 522; exportadas menos reprovadas no round-trip 846 → 868, nenhuma
>   que exportava limpa passou a reprovar. python-chess lê as 1 740, 0 erro. Saídas em
>   `testes-livros/fase-52/`. Citações rebaixadas 1 338 → 973; as três maiores perdas de nós são
>   páginas com as duas colunas intercaladas pelo OCR.
> - Suíte por commit 2 390 → 2 396 → 2 396 → 2 400 → 2 403, todas na 1.ª
>   tentativa; portões verdes.
>
> O que ficou aberto:
> - 79 títulos de seção que recomeçam num lance que a linha já passou (o grosso dos 142 meios-lances
>   que não avançam no *Stonewall*): pede decidir onde a partida termina. (Fase 53: são 74; a
>   decisão "capítulo = uma partida" foi medida e não se alcança, ver Fase 53.)
> - Novidade: 8 alertas são o primeiro lance de uma variante aberta onde ele não pode ser jogado; 5
>   são citação com número para trás (`CITATION_COLLECTED`), que hoje vai para comentário.
>   (Fase 53: os 8 não vêm dos títulos; 7 estão em parêntese do próprio livro e em 6 o lance da
>   linha antes do `(` já vinha quebrado.)
> - ~~Rótulo quebrado pelo leitor de PDF (`A3 )`, `B6 )`) vira `{)}`.~~ (Fase 53: não era o leitor.)
> - Partida do *100 Finais* (p. 291) exporta com FEN de diagrama lido a 6,8 % e marcado para
>   revisão. (Fase 53: causa medida; o dono pediu um editor de posição completo, Fase 54.)
> - No Hansen, a página `15.Rad1 and now: a) … b) … c)` não dá âncora própria a cada ramo (+1 não
>   reconhecido). (Fase 53: regra pronta e retida, ver Fase 53.)

---

## Fase 53 — O rótulo dentro da frase, o rótulo da linha que continua, os títulos e o FEN duvidoso

**Objetivo:** os itens abertos da Fase 52. Duas decisões do dono de 2026-12-10: os títulos de seção
do *Stonewall* seguiriam "capítulo = uma partida", e o FEN duvidoso pede "um editor de posição
completo para eu corrigir" (Fase 54).

> **Feita em 2026-12-10; 2 commits de código.**
>
> - **Corpo do rótulo na frase (`b26eb3b`):** a premissa da Fase 52 era falsa: o texto cru dos
>   quatro livros não traz nenhum `A3 )`. O corpo numerado do rótulo (`A2`, `B5`) tem forma de
>   lance solto, a vírgula entre dois anúncios não é separador, e `_promote_adjacent_moves` o
>   promovia ao lado de `3.Bg5`; ele levava o próprio `)`, que `_balance_parens` devolvia como
>   `{)}`, e tirava de `_announced_by_a_label` a prosa que ela pede. `_heads_a_printed_label` é o
>   lugar único da forma `<corpo>)` na frase, lido pelas duas etapas. 11 corpos, todos do
>   *Stonewall*. `{)}` 8 → 3 (os 3 do *Meu Sistema* são parêntese de prosa partido pela página).
> - **Rótulo da linha que continua (`f754860`):** só a irmã do grupo (R-803) levava o rótulo ao
>   texto; `_render_group` põe o da primeira também. Comentários de rótulo no texto convertido
>   8 → 147, no PGN 7 → 74 (33 ficam num lance não reconhecido que a exportação deixa de fora).
>   Nenhum outro número mudou, partida por partida.
> - **Títulos de seção que recomeçam (medido, decisão não alcançável):** são 74, todos no
>   *Stonewall*; 71 viram citação. Causa: cada bloco de diagrama abre região e `_Spine` nova, e o
>   capítulo cai em 835 pedaços. A regra que junta o diagrama à linha já existe
>   (`diagram_merge.merge_confirmed_diagrams`, 180 de 1 525), e com o capítulo emendado o teto
>   medido é: Hansen 109 de 126 diagramas na linha, *Stonewall* 61 de 813, *Meu Sistema* 11 de
>   240, *100 Finais* 0 de 346. Forçar o capítulo numa partida no *Stonewall* custaria 5 574 lances
>   exportados e +2 651 não reconhecidos; 0 dos 74 títulos passariam a variante. Janela na ordem de
>   leitura da página: medida, piora os quatro livros (limpas 872 → 851). O dono pediu investigar
>   por que 686 posições de diagrama do *Stonewall* não estão em linha nenhuma (Fase 55).
> - **FEN duvidoso (medido):** a confiança vem da etapa de OCR (mínimo das 64 casas); os 6,8 % da
>   p. 291 são a casa que o decodificador reparou. Causa: algarismos impressos nas casas (casas
>   correspondentes, "valor das casas") lidos como peças — o classificador não tem classe de
>   glifo. 101 das 1 740 partidas começam num FEN abaixo de 0,80 (52 com lances). O aviso de
>   revisão fica acima do bloco, isto é, no fim da partida anterior; 192 se perdem.
> - **Ramos `a) b) c)` do Hansen:** a regra (dois ou mais ramos no mesmo meio-lance numerado)
>   separa 2 listas de 14 enumerações de prosa, e a árvore sai certa, mas perde 7 meios-lances
>   porque `_continues_paragraph` gruda `15.Rad1!` à linha de cima. Retida até isso mudar.
> - **Os quatro livros:** não reconhecidos 7 634 → 7 622; lances no PGN 24 597 → 24 602; linha
>   principal 15 522 → 15 523; exportadas 1 740; limpas 868 → 872, nenhuma que exportava limpa
>   passou a reprovar. python-chess lê as 1 740, 0 erro. Saídas em `testes-livros/fase-53/`.
> - Suíte por commit 2 403 → 2 404 → 2 406, ambas na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - ~~686 dos 813 diagramas do *Stonewall* mostram posição que nenhuma linha convertida alcança.~~
>   (Fase 55: o 686 vinha da sonda; 538 são o livro abrindo posição.)
> - ~~Ramos `a) b) c)`: a âncora gruda no parágrafo de cima.~~ (Fase 59)
> - ~~Aviso de revisão do diagrama no fim da partida anterior (192 perdidos).~~ (Fase 56)
> - O desempate de orientação (`TightMarginFallback`) usa a confiança de casa reparada, que é ruído;
>   medido: 18 de 52 trocariam de orientação sem mudar nenhuma exportação. Não mexido.
> - A tabela da p. 17 do *100 Finais* passa pelo detector de imagem como diagrama. (Fase 59: a
>   leitura sai marcada "leitura inválida".)

---

## Fase 54 — Editor de posição completo

**Objetivo:** o pedido do dono de 2026-12-10 diante das 101 partidas que começam num FEN que o
reconhecedor reprova: "um editor de posição completo para que eu possa corrigir". Decisões do
dono no mesmo dia: a fila abre pela menor confiança, e a posição ilegal passa com um sim.

> **Feita em 2026-12-10; 5 commits de código.**
>
> - **Editor de posição (`ce998fc`):** `core/position_draft.py` (modelo sem Qt: paleta, roque
>   que só se marca com rei e torre na casa, en passant só nas casas que o `Board.status()`
>   aceita, motivos da ilegalidade em português) e `ui/position_editor.py`
>   (`PositionEditorDialog`: paleta de 12 peças, mover e apagar; arrastar entre casas; botão
>   direito ou arrastar para fora apaga; FEN nos dois sentidos; vez, roque, en passant,
>   relógios; posição inicial, limpar, inverter, copiar e colar FEN; recorte da página do PDF ao
>   lado). Substitui `DiagramReviewDialog`, o editor casa a casa, com os testes adaptados.
> - **Fila de diagramas (`8f41e93`, `823d721`):** faixa "Confiança de/até" (antes só havia piso,
>   que escondia as ruins) e "Ordem", que abre em "menor confiança primeiro"; "Revisar próximo"
>   pega a mais duvidosa.
> - **Posição inicial da partida (`41b56db`):** menu do livro, "Editar posição inicial…", grava
>   `[SetUp "1"]`/`[FEN]` por `action_set_start_fen` (Ctrl+Z desfaz). Antes de gravar, reanalisa a
>   partida com o cabeçalho novo; se os alertas sobem, pergunta, dizendo de quanto a quanto, e
>   nenhum lance é apagado.
> - **Elo inteiro (`9a1968c`):** teste do caso real (algarismo lido como peão): a correção na
>   fila chega ao `[FEN]` do texto, a `[DiagramOCRReview "0"]`, ao PGN exportado, e a partida é
>   reanalisada sem erro. Nada de produção faltava no elo.
> - **Posição ilegal (`823d721`):** OK pergunta "A posição é ilegal (motivo): gravar assim
>   mesmo?"; só desliga com texto que ainda não é FEN. O registro gravado mantém o motivo na fila.
> - Suíte por commit 2 406 → 2 447 → 2 452 → 2 459 → 2 460 → 2 462, todas na 1.ª tentativa;
>   portões verdes, nada novo em allowlist.
>
> O que ficou aberto:
> - ~~No fluxo "PDF inteiro" o texto da página entra acima do bloco do diagrama: os lances ficam na
>   partida anterior e a correção não os revalida.~~ (Fase 56: o texto já entrava no lugar; era o
>   comentário de revisão.)
> - ~~Os botões padrão dos diálogos saem em inglês ("Cancel"): a tradução do Qt não é carregada
>   em nenhum diálogo do programa.~~ (Fase 58)

---

## Fase 55 — Os 686 diagramas fora da linha e a junção completa

**Objetivo:** a decisão do dono de 2026-12-10 ("investigar os 686"): por que 686 dos 813 diagramas
do *Stonewall* mostram posição que nenhuma linha convertida alcança. Depois, a decisão "juntar e
ressincronizar" e, medido o custo, "junção completa".

> **Feita em 2026-12-10; 4 commits de código.**
>
> - **O 686 vinha da sonda:** as sondas da Fase 53 chamavam `TolerantParser.parse` sem as bandeiras
>   de `parse_worker`; a que decide é `start_side_guessed` (697 dos 813 blocos trazem
>   `[DiagramOCRSide "default"]`). Pelo caminho do programa são 581. Classificados os 686: 538 são o
>   livro abrindo posição (a FEN é o pai do 1.º lance impresso abaixo, retomada no lance ≥ 5 em 520),
>   105 eram a comparação medindo outra coisa, 41 lance perdido a montante, 2 FEN mal lida, 0 tronco
>   impresso uma vez. Mediana de confiança dos 686: 0,995.
> - **A junção lia a vez chutada (`5334275`):** `diagram_merge._Reader.main_line` tinha a mesma
>   omissão dentro do programa. Diagramas juntados 180 → 227.
> - **O corpo parte da marca (`859ea4f`):** com o diagrama achado antes do fim da linha
>   (`plies_back > 0`), `absorb` punha o corpo abaixo do bloco no fim da linha, e não na posição
>   da marca; no *Stonewall* p. 295/296, 25 nós sumiam calados. `_Reader.body_continues_from_the_mark`
>   (jogável na marca e número impresso, ou injogável no fim) põe o corpo entre `( )` na marca. 22 das
>   48 junções com `plies_back > 0`. A "ressincronização" pedida não existe: as 13 partidas que
>   deixaram de exportar limpas absorveram, todas, um trecho que já reprovava.
> - **Comentário com a marca (`2566806`):** depois da Fase 56 o comentário fica abaixo do bloco; a
>   junção o leva junto da marca `{[#]}`: 110 → 226 de 226.
> - **Bandeiras de `parse` num lugar (`728fbbe`):** `ParseFlags`/`parse_flags` montam as bandeiras a
>   partir do cabeçalho para `parse_worker` e `diagram_merge`; PGN byte a byte igual.
> - **Os quatro livros:** não reconhecidos 7 642 → 7 605; lances no PGN 24 618 → 24 684; linha
>   principal 15 534 → 15 410 (67 meios-lances passam a variante, onde o livro os imprime);
>   exportadas 1 740 → 1 694; limpas 874 → 834 (decisão do dono, com o custo medido: partidas que
>   eram separadas absorvem trechos que já reprovavam; nada é apagado calado). python-chess lê as
>   1 694, 0 erro. Saídas em `testes-livros/fase-55/`.
> - A linha do comentário na largura da coluna (`join_wrapped_lines`, Fase 56) foi medida e não
>   corrigida: tirá-la da conta custa 185 lances, porque 374 trechos caem abaixo do mínimo de 60.
> - Suíte por commit 2 477 → 2 480 → 2 485 → 2 488 → 2 488, todas na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - 82 blocos em que "o primeiro token não era o lance" (citação na prosa tomada por lance) e 43 do
>   *Stonewall* a um lance da linha de cima.

---

## Fase 56 — O comentário do diagrama entra na partida do próprio FEN

**Objetivo:** a decisão do dono de 2026-12-10 ("corrigir numa fase") sobre o fluxo "PDF inteiro",
onde o texto da página parecia entrar acima do bloco do diagrama.

> **Feita em 2026-12-10; 1 commit de código.**
>
> - **A premissa era falsa:** o texto da página já entra no lugar certo (`core/page_order.py`
>   grava `text_offset`, e `page_segments` fatia a página ali; 1 522 dos 1 525 diagramas têm o
>   campo, os 3 sem ele são páginas sem camada de texto). A sonda da Fase 54 montava o registro à
>   mão, sem o campo, e caía no caminho de reserva.
> - **O que estava acima do bloco era o comentário de revisão (`52dcab4`):** como o bloco abre
>   partida, o comentário era movetext da partida anterior — 0 de 1 525 na partida do próprio
>   `[FEN]`. `ui/controllers/full_pdf.py` o escreve depois do bloco; `diagram_text._block_comment`
>   procura embaixo e depois em cima (projetos já gravados); `_merged_place` exclui também o
>   comentário encostado embaixo. Fluxo PDF inteiro: 0 → 1 525 na partida certa. Conversor de
>   livro: comentários que chegam ao PGN 1 264 → 1 409 (perdidos 261 → 116).
> - **Os quatro livros:** não reconhecidos 7 622 → 7 642 (+20: `COMMENT` é vizinho de notação, e
>   as legendas `F1`…`F20` do *100 Finais* e linhas do *Meu Sistema* vizinhas do comentário viram
>   lance — antes a mesma promoção acontecia no fim da partida anterior); linha principal 15 523 →
>   15 534; exportadas 1 740; limpas 872 → 874. python-chess lê as 1 740, 0 erro. Saídas em
>   `testes-livros/fase-56/`.
> - Suíte 2 462 → 2 465 na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - ~~116 comentários em partida de diagrama sem lance (legendas de exercício); o dono decidiu
>   exportar a posição.~~ (Fase 57)
> - ~~Nos 180 diagramas juntados o comentário deixa de ficar encostado na marca `{[#]}`.~~ (Fase 55)
> - A linha do comentário entra na conta da largura da coluna em `join_wrapped_lines` (mediana 76
>   caracteres contra 34 da prosa do *Meu Sistema*).
> - O marcador `{ PDF pagina N }` dos 51 diagramas em offset 0 cai na partida anterior.

---

## Fase 57 — A posição sem lances leva a legenda ao PGN

**Objetivo:** a decisão do dono de 2026-12-10 ("exportar posição") para os 116 comentários que
ficavam fora do PGN, em partidas de diagrama sem lance nenhum.

> **Feita em 2026-12-10; 1 commit de código.**
>
> - **A premissa era falsa:** a posição sem lances já era exportada (`[SetUp "1"]`, `[FEN]`, `*`);
>   a regra única é `parse_worker.build_games_for_export` (lances, resultado ou cabeçalho). Perdia-se
>   a legenda: `GameAST` não tinha lugar para comentário fora de lance, e o `pending` do parser
>   morria com o estado. (Os 49 da Fase 53 e os 116 são populações diferentes.)
> - **Legenda da posição (`2d7112d`):** `GameAST.comments` guarda a prosa só quando não há lance,
>   há posição (`[FEN]`) e há prosa; `render_game_movetext`, `render_game_html` e
>   `build_structural_json` a escrevem. "Exportar esta partida…" (`ui/controllers/export.py`) tinha
>   regra própria e recusava a posição que o livro exportava; agora pergunta também por `[FEN]`.
>   Comentários no PGN 1 409 → 1 525, perdidos 116 → 0; as 106 partidas sem lance e sem `[FEN]`
>   (título de capítulo, marca de página) ficam como estavam — com elas, +149 KB de prosa iria
>   para partidas que não são posição.
> - **Os quatro livros:** nenhum outro número muda (não reconhecidos 7 642, linha principal 15 534,
>   exportadas 1 740, limpas 874, python-chess 0 erro); a lista de partidas limpas é a mesma.
>   Saídas em `testes-livros/fase-57/`.
> - Suíte 2 465 → 2 477 na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - As 106 partidas sem lance e sem `[FEN]` saem como `*` sem a prosa; `PROSE_WITHOUT_MOVES` ainda
>   dispara nelas e não separa "não é partida" de "partida sem lance".

---

## Fase 58 — Diálogos em português

**Objetivo:** o item aberto da Fase 54: os botões padrão de todo diálogo ("Cancel", "Yes", menu de
contexto dos campos de texto) saíam em inglês, porque nenhuma tradução do Qt era carregada.

> **Feita em 2026-12-10; 1 commit de código.**
>
> - **Tradução do Qt na abertura (`da82cec`):** `services/qt_translation.install(app)` carrega o
>   `qtbase_pt_BR.qm` de `QLibraryInfo` e instala o `QTranslator` como filho da aplicação (sem isso
>   o Python o coletaria); `__main__` o chama logo depois de criar a `QApplication`. Locale fixo em
>   pt-BR: o sistema desta máquina já é pt-BR e o diálogo saía em inglês — faltava o tradutor, não o
>   locale; `interface_locale` das preferências lista idiomas de notação e nada o lê.
> - **Pacote:** o gancho do PyInstaller já coleta `qtbase_*.qm`; o exe leve construído do código
>   mostra o `.qm` no `--diagnostico`, e `tools/ci/smoke_exe.py` reprova o exe sem ele (medido
>   tirando o arquivo). A roda manylinux do `uv.lock` também traz o `.qm`.
> - Botões que saem: Cancelar, OK, Sim, Não, Salvar, Fechar, Abrir, Descartar; menu do campo de
>   texto: Desfazer, Refazer, Recortar, Copiar, Colar, Excluir, Selecionar tudo.
> - Suíte 2 488 → 2 495 na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - Os diálogos de arquivo são os nativos do Windows e seguem a língua do Windows.
> - `ui/main_window.py` executado direto (atalho de desenvolvimento) não instala o tradutor.

---

## Fase 59 — Leitura inválida e os ramos `a) b) c)`

**Objetivo:** dois itens abertos da Fase 53: o diagrama que não é posição (tabela, casas com
algarismo) chega ao dono como tabuleiro; e os ramos `a) b) c)` do Hansen, retidos. Decisões do dono
de 2026-12-10: testar o leitor do ChessVisionOFF nos diagramas marcados (resultado: "portar pesos e
leitura", Fase 60) e "as três" correções dos ramos, com o custo medido.

> **Feita em 2026-12-10; 4 commits de código.**
>
> - **"Leitura inválida" (`d98f3e1`):** `ReviewReason.INVALID_READING` e
>   `provenance.reading_is_not_a_position`: exército além do inicial (`fen_utils.army_excess` > 1) ou
>   mais de 5 casas com confiança < 0,50; limiares em vãos do histograma. Age no registro gravado
>   (projetos antigos ganham o motivo sem novo OCR); fila e editor o mostram sem código novo. 33 de
>   1 525 marcadas, e o recorte de cada uma conferido: 33/33 não são a posição impressa (tabelas,
>   algarismos nas casas, estrelas e setas, dois diagramas num recorte, tabuleiro miúdo do Hansen).
>   PGN dos quatro livros byte a byte igual. O leitor do ChessVisionOFF, testado nas 33: 25 certas
>   (o daqui: 0), 30 de controle idênticas.
> - **Linha que volta atrás abre parágrafo (`6e1ecfe`):** `_restarts_the_analysis`: a linha cujo
>   primeiro lance numerado está atrás do último do parágrafo não o continua, salvo frase aberta.
>   8 326 junções medidas; 58 viram quebra, lidas uma a uma — todas o livro recomeçando.
> - **Ramos de letra minúscula (`d7bd6c7`):** a regra da Fase 53 (dois ou mais ramos no mesmo
>   meio-lance numerado), 2 listas nos quatro livros, ambas no Hansen.
> - **O ponto final não é o outro lado da frase (`cac34cd`):** `_the_sentence_goes_on`: o ponto
>   colado ao último lance do parágrafo fazia o trecho virar citação, e a citação do parser levava
>   junto as variantes `b)` e `c)`. Hansen p. 15: 46 → 62 nós, `b)`/`c)` irmãs sob o `15.Rad1`.
> - **Os quatro livros:** não reconhecidos 7 605 → 7 790; lances no PGN 24 684 → 24 972;
>   linha principal 15 410 → 15 409; exportadas 1 694 → 1 696; limpas 834 → 823 (decisão do dono:
>   as 11 que deixam de ser limpas ganharam nós, nenhuma perdeu lance). python-chess lê as 1 696, 0
>   erro. Saídas em `testes-livros/fase-59/`.
> - Suíte por commit 2 495 → 2 513 → 2 516 → 2 520 → 2 521, todas na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - A espinha não pendura o recomeço que vem antes do início do próprio trecho: 7 casos no
>   *Stonewall* em que `( 10...h4 11.Nc3 )` cai no fim da linha em vez de no lance 10.
> - Algarismo impresso na casa e recorte com dois diagramas: nem o leitor do ChessVisionOFF os lê.

---

## Fase 60 — O leitor do ChessVisionOFF

**Objetivo:** a Fase 59 testou o leitor do ChessVisionOFF nas 33 leituras marcadas "leitura
inválida": 25 certas, contra 0 do leitor daqui. Decisão do dono de 2026-12-10: "portar pesos e
leitura".

> **Feita em 2026-12-10; 3 commits de código.**
>
> - **Pesos (`0be2996`):** `models/piece_classifier.pt` passa a ser o checkpoint de 15 431 amostras
>   (`augx`), com casa marcada no treino; mesma arquitetura e mesmas 13 classes na mesma ordem.
>   Só os pesos: 33 leituras ruins de 0/7/26 (certa/parcial/errada) para 12/11/10.
> - **Código de leitura (`feb1b99`):** piso de probabilidade de rei no decodificador (não inventa
>   mais rei), teto de 600 expansões no lugar do relógio, desempate de orientação "de pé",
>   `tighten_board` (grade 8×8 dentro da moldura dupla do Hansen) e o pacote de recall da
>   detecção. `AMBIGUOUS_ORIENTATION` passa a vir do veredito da cascata: com o piso de rei a
>   margem perdeu o vão em que o 0,10 fora calibrado, e pelo limiar antigo 10 leituras certas
>   sairiam de "aceita".
> - **"Leitura inválida" recalibrada (`ed92eaf`):** a estrela não vira mais bispo, então a regra
>   ganha a terceira medida, o tabuleiro vazio; os dois limiares ficam onde estavam, agora
>   medidos no classificador novo. Marca 10, precisão 10/10.
> - **As 33 leituras ruins:** 25 certas / 4 parciais / 4 erradas, o placar do ChessVisionOFF. 30
>   de controle idênticas. Nenhuma das 8 que sobram sai da fila.
> - **Os 1 525 diagramas relidos:** 1 522 (as 3 tabelas deixam de ser lidas, nenhum diagrama
>   novo); FEN mudou em 80, rotação em 19; confiança mínima < 0,80: 162 → 17; aceitas 123 → 143.
> - **Os quatro livros** (com as leituras novas, que trocam as da Fase 43): não reconhecidos
>   7 790 → 7 553; lances no PGN 24 972 → 25 210; linha principal 15 409 → 15 531; exportadas
>   1 696 → 1 689 (4 diagramas órfãos do Hansen entram na partida a que pertencem); limpas
>   823 → 829. *100 Finais*: não reconhecidos 1 172 → 906. python-chess lê as 1 689, 0 erro.
>   Saídas em `testes-livros/fase-60/`.
> - Suíte por commit 2 521 → 2 521 → 2 520 → 2 521, todas na 1.ª tentativa; portões verdes.
>
> O que ficou aberto:
> - ~~Hansen p. 50: o leitor novo acerta o bispo de b5 e lê a dama branca de d1 como preta; a
>   partida cai de 10 lances para 1 (fica na fila, confiança 51,8 %).~~ (Fase 62)
> - ~~90,6 % das leituras seguem pendentes, 1 274 de 1 379 só por "lado a jogar incerto": a fila
>   mistura "não sei de quem é a vez" com "não sei ler isto".~~ (Fase 61; a conta certa é 956
>   só pelo lado.)
> - O meio-diagrama (dois tabuleiros num recorte) sai como posição plausível; pegá-lo é medida
>   de detecção, não de leitura.

---

## Fase 61 — O lado a jogar à parte

**Objetivo:** a fila de revisão misturava "não sei de quem é a vez" com "não sei ler isto", e
todo diagrama pendente dizia "revisão necessária" no texto. Decisões do dono de 2026-12-10:
"Fila e textos"; e, medido que 369 das pendentes esperam pelo roque deduzido, "deixar como
está" (o roque segue sendo pendência de leitura).

> **Feita em 2026-12-10; 1 commit de código (`b6f9160`).**
>
> - **A conta:** das 1 379 pendentes dos quatro livros, **956** esperam só pelo lado (a Fase 60
>   dizia 1 274, que é quantas *têm* o lado entre os motivos). Das 423 outras, 369 têm o roque
>   deduzido (100 só ele) e 54 pedem de fato que se confira a leitura.
> - **Fila:** o filtro "Estado" ganha "Pendentes de leitura" (onde a fila abre) e "Só lado a
>   jogar"; "Pendentes" e "Todos" continuam. A contagem diz as duas pendências da fila inteira.
> - **Resumo do PDF inteiro:** "N pendente(s) de revisão, M só pelo lado a jogar".
> - **Comentário do diagrama:** "lado a jogar incerto" no lugar de "revisão necessária" quando o
>   lado é o único motivo; `[DiagramOCRReview]` continua "1". O comentário que um projeto
>   gravado antes escreveu continua valendo como gerado (`_Generated.legacy`): sem isso, decidir
>   a vez na fila deixava o bloco inteiro como estava, o FEN junto.
> - **Os quatro livros:** números iguais aos da Fase 60; no PGN, dos 1 190 "revisão necessária",
>   868 viram "lado a jogar incerto" e 322 continuam. Saídas em `testes-livros/fase-61/`.
> - Suíte 2 521 → 2 530 na 1.ª tentativa; portões verdes.

---

## Fase 62 — Os dois reis em xeque

**Objetivo:** a regressão que a Fase 60 deixou no Hansen, p. 50. Decisão do dono de
2026-12-10: investigá-la.

> **Feita em 2026-12-10; 1 commit de código (`75002cb`).**
>
> - **A causa:** tabuleiro miúdo e borrado; a rede dá à dama de d1 0,68 de preta e 0,32 de
>   branca. Com o bispo branco de b5 dando xeque ao rei de e8, a dama preta põe o rei de e1 em
>   xeque também: nenhuma vez fecha. O decodificador só aplicava regras que não dependem do lado
>   a jogar e por isso deixava o xeque de fora; com os dois reis em xeque a regra volta a não
>   depender dele.
> - **A regra:** `TipoDeViolacao.REIS_EM_XEQUE` (`DecodeRules.kings_in_check`). O reparo mexe em
>   quem dá xeque e no caminho até o rei; o rei encostado no outro fica com `REIS_SE_TOCAM`.
> - **Os 1 522 diagramas relidos:** só a p. 50 muda, para `R2QK2R` (a posição impressa), com
>   confiança 0,32 (casa reparada, fica na fila). A partida volta inteira (`10.Bb5+ {[#]} 10...Ke7
>   ... 15.Nc4`), e o diagrama entra nela como marca.
> - **Hansen:** não reconhecidos 273 → 264; lances no PGN 4 464 → 4 473; linha principal
>   3 692 → 3 701; exportadas 160 → 159 (o diagrama órfão entrou na partida); round-trip
>   reprovado 24 → 23. Os outros três livros não mudam. Saídas em `testes-livros/fase-62/`.
> - Os 343 testes do OCR passam (4 novos); suíte e portões verdes.

---

## Fase 63 — O tabuleiro dividido

**Objetivo:** o 8×8 que alguns livros imprimem com um traço grosso no meio e um fragmento de
posição de cada lado. Decisão do dono de 2026-12-11: **ler cada metade** — cada parte vira um
diagrama à parte, com as casas das outras partes vazias; como fragmento ela quase nunca tem
os dois reis e vai para a fila por "falta o rei", e isso está aceito.

> **Feita em 2026-12-11; 2 commits de código (`49a5b98`, `0def426`).**
>
> - **O sinal:** uma fronteira interna k/8 é *sólida* quando alguma linha, dentro de ±3 % do
>   lado em volta dela, é escura (< 100) em ≥ 95 % do comprimento. O tabuleiro está dividido
>   naquele eixo quando a **central** é sólida e nenhuma outra é. Não conta pixel nenhum, e por
>   isso vale igual no `board_rgb` embutido (321 px) e no de contorno (800 px) — contar
>   espessura perdia três recortes cujo traço tem 1 pixel cheio a 321.
> - **Por que só a central:** a p. 32 do *100 Finais* é um tabuleiro **inteiro** com dois traços
>   de anotação em 5/8 (delimitam a zona do quadrado do peão). Traço sólido fora do meio também
>   é anotação, e não há como separá-los pelo traço.
> - **Nos 1 522 recortes** (21 308 fronteiras) a regra dispara em 12 eixos e só neles: os 11
>   recortes divididos, conferidos a olho. Os quatro livros relidos: 1 522 registros viram
>   1 535, 11 mudam, 13 nascem, nenhum outro muda nem num campo.
> - **As 24 partes, conferidas a olho** contra o recorte da sub-caixa: 24 de 24 certas, todas
>   com rotação 0 e confiança mínima ≥ 0,9994. Quatro recortes que saíam a 180° (p. 78, 110 d1,
>   111 d0, 125) ficam de pé; a p. 83 vai de 3,8e-07 de confiança mínima para 0,9998 e a
>   p. 126 d1 de 2,8e-12 para 0,9996.
> - **Numeração:** a primeira parte fica com o índice do candidato e as outras entram depois do
>   último candidato da página, para nenhum `source_id`, `record_key` ou âncora
>   `[DiagramOCR "n"]` passar a apontar para outro diagrama. O `bbox_pdf` de cada parte é a
>   sub-caixa dela, e o aviso vai em `detection_warnings` (que a busca da fila passou a ler).
> - **Os lances vão à metade que o texto nomeia (`0def426`).** O livro imprime um trecho de
>   lances para as duas metades, e ele virava o corpo da última escrita (sempre a da direita).
>   Decisão do dono de 2026-12-11, "ler a legenda": a **última** metade nomeada ("à esquerda",
>   "à direita") antes do primeiro lance numerado recebe os lances (`page_order._named_part_last`).
>   A última e não a primeira: na p. 111 o texto diz "À direita segue… À esquerda não é tão
>   imediato… 1.Rxa5", e os lances são da esquerda. Dos cinco divididos com lances (p. 78, 83,
>   110, 111 e 126) a regra acerta os cinco; antes a p. 78 e a p. 111 iam à metade errada.
> - **Livros:** Hansen e Stonewall iguais; *100 Finais* 428 → 431 partidas sem mudar um lance;
>   *Meu Sistema* 309 → 319 partidas, não reconhecidos 3 592 → 3 581, lances no PGN
>   5 086 → 5 097, linha principal 3 218 → 3 227. Saídas em `testes-livros/fase-63/`.
> - Os 351 testes do OCR passam (8 novos); suíte 2 530 → 2 535; portões verdes.
>
> O que ficou aberto:
> - *Meu Sistema* p. 77 e p. 112 são divididos de verdade, mas o **recorte** sai deslocado meia
>   coluna e o traço cai em 5/8; continuam lidos como uma posição só. O defeito ali é do
>   recorte, não da divisão.

---

## Fase 64 — A linha desde o lance 1 numa partida de diagrama

**Objetivo:** a maior causa corrigível dos lances não reconhecidos. Antes de escolher, uma
medição classificou os 7 533 `UNRECOGNIZED_MOVE` dos quatro livros da Fase 63. Só **2 966**
são primeiras falhas; os outros 4 567 (61 %) vêm arrastados de uma falha anterior, sem nenhum
lance jogado entre as duas. A régua honesta é a das primeiras falhas.

| Causa | 1ªs falhas | Arrastados |
|---|---:|---:|
| Posição fora de alcance (diagrama lido errado, posição só em prosa) | 1 904 | 3 277 |
| **Linha desde o lance 1 dentro de partida de diagrama** | 337 | 645 |
| Meio-lance perdido no texto | 448 | 426 |
| Lado a jogar do diagrama | 226 | 128 |
| Linha reancorada por número impresso | 51 | 91 |

> **Feita em 2026-12-11; 1 commit de código (`2f0079b`).**
>
> - **O defeito:** o livro cita a abertura inteira ("1.Nf3 Nc6 2.e3…") dentro de uma partida
>   que começa num diagrama, e o conversor a fecha entre parênteses. Nenhuma posição da partida
>   joga aqueles lances, e cada lance virava `UNRECOGNIZED_MOVE`.
> - **Pendurar a linha na posição inicial foi medido e recusado.** Os lances jogariam, mas
>   uma variante tem de partir da posição do lance a que se prende. No PGN exportado, o
>   python-chess quebra no *Meu Sistema* e acusa 13 erros no *Stonewall*.
> - **Decisão do dono (2026-12-11), "comentário sem erro":** quando a prévia joga melhor da
>   posição inicial do que da âncora escolhida, e dali joga pelo menos 4 meios-lances,
>   o `( … )` inteiro vira comentário com `CITATION_COLLECTED` (info)
>   (`parser._initial_position_citation_end`). A guarda dos 4 meios-lances separa a abertura
>   citada do estudo de final que, por acaso, joga um lance dela.
> - **Livros:** não reconhecidos 7 533 → 7 088 (*Meu Sistema* 3 581 → 3 164, *Stonewall*
>   2 782 → 2 754; *100 Finais* e Hansen iguais). O python-chess segue com 0 erro. A linha
>   principal perde 13 lances, e os 13 eram falsos: o primeiro lance de uma citação
>   ("1.d4 **d5**") jogado na partida por acaso. Os lances no PGN caem de 5 097 para 4 933 no
>   *Meu Sistema*, porque o que a variante mal ancorada jogava por acaso agora fica no
>   comentário. Saídas em `testes-livros/fase-64/`.
> - 5 testes novos em `test_citations.py`.
>
> O que ficou aberto:
> - **Meio-lance perdido no texto:** 448 primeiras falhas. 253 têm reparo de um meio-lance
>   verificado (o token e os dois lances seguintes voltam a jogar), 108 com solução única.
> - **Posição fora de alcance:** é a maior causa, mas vem do diagrama lido errado ou da posição
>   que só existe na prosa. Não tem conserto de parser.
> - A medição descartou, com número: prosa tomada por lance (22 tokens em 37 785), OCR da
>   notação (3 casos), direitos de roque do diagrama (0 recuperados) e reancorar pelo número
>   impresso (0 de 6 932 passam a guarda).

---

## Fase 65 — O lance que falta antes do lance recusado (descartada)

**Objetivo:** a segunda causa da Fase 64, o meio-lance perdido no texto (448 primeiras
falhas). O livro deixa cair um lance, o tabuleiro fica meio lance atrás, e o lance seguinte é
recusado. Já existia `parser._missing_move_candidates`, que propõe o lance que falta no aviso
de número impresso (`MOVE_NUMBER_MISMATCH`), mas nunca o aplica sozinho.

> **Medida e descartada em 2026-12-11; nenhum código entrou.**
>
> - **Aplicar o reparo sozinho foi medido e recusado pelo dono.** Inserir o lance único que
>   faz o recusado e os seguintes jogarem, e trocar o lance anterior quando outro serve:
>   não reconhecidos 7 088 → 6 696 (−392). Mas o preço eram uns 54 lances que o livro não
>   imprime entrando na partida e uns 33 lances impressos trocados por outros. Só a inserção:
>   −242.
> - **Decisão do dono (2026-12-11), "só sugerir no erro":** o `UNRECOGNIZED_MOVE` da primeira
>   recusa, sem número impresso na frente, traria o lance que falta com "Aceitar". Feito e
>   medido nos quatro livros, com testes e mutantes das duas guardas, e descartado:
>   - só **21** dos 7 088 erros receberam a sugestão (*Meu Sistema* 5, *Stonewall* 14,
>     *100 Finais* 1, Hansen 1);
>   - em pelo menos 5 dos 12 conferidos ela estava errada: repetia o lance impresso logo
>     antes ("5.Bc4 Be7" propunha "Bc4 Be7"). Ali o defeito é a variante presa no ponto
>     errado, não um lance perdido;
>   - a análise ficou 33 % mais lenta (9,5 s → 12,6 s no *Meu Sistema* e no *Stonewall*,
>     duas rodadas de cada).
> - **Por que o número da Fase 64 enganou:** os 253 reparos verificados e os 108 únicos
>   foram contados com retrovisor, sobre a falha já classificada. No parser, a leitura por
>   Levenshtein já "conserta" o lance seguinte em caráter provisório (`AMBIGUOUS_MOVE`), e a
>   primeira recusa cai mais adiante, onde o tabuleiro já não está só meio lance atrás.
>
> O que ficou aberto:
> - **Lado a jogar do diagrama:** 226 primeiras falhas e 128 arrastados.
> - O meio-lance perdido segue como está: o aviso de número impresso continua sendo o único
>   lugar que propõe o lance que falta.

---

## Fase 66 — A vez tirada do lance da legenda

**Objetivo:** a causa "lado a jogar do diagrama" da Fase 64 (226 primeiras falhas e 128
arrastados). Antes de mexer, a medição mostrou que o nome engana.

> **Feita em 2026-12-12; 1 commit de código.**
>
> - **O que a causa era de fato:** o oráculo da Fase 64 testava a vez trocada **antes** do
>   meio-lance perdido, e todo lance perdido que não mexe na linha seguinte caía ali. Das 241
>   primeiras falhas com esse reparo, só 27 acontecem na posição do próprio diagrama; as
>   outras 214 são do meio da linha, a mesma família da Fase 65. E 106 das 241 só conferiam o
>   próprio lance, sem os dois seguintes.
> - **O defeito corrigível:** a vez de um diagrama vem da leitura com uma origem
>   (`[DiagramOCRSide]`), e o parser só a trocava pelo primeiro lance do livro quando ela era
>   chute (`default`, Fase 44). O `caption-move` (D-14) tira a vez do primeiro lance numerado
>   da legenda; no *Stonewall* a legenda costuma trazer o lance que levou ao diagrama, e a vez
>   saía trocada.
> - **Oráculo nas cinco origens lidas:** `caption-move` troca 11 partidas do *Stonewall*,
>   todas confirmadas pelo número impresso; `question` troca 1 no Hansen (−50 erros);
>   `text` troca 1 no *100 Finais* e erra ("Mas é a vez das brancas: 1.Kc1!" depois de
>   `1...Kb2`); `legality` e `text-page-scope` não trocam nenhuma.
> - **Decisão do dono (2026-12-12), "só caption-move":** `diagram_text.side_was_guessed`
>   responde sim para `default` e `caption-move`. Texto e pergunta do livro continuam valendo.
> - **Livros:** *Stonewall* não reconhecidos 2 754 → 2 722, `AMBIGUOUS_MOVE` 805 → 794, linha
>   principal 5 911 → 5 934, lances no PGN 10 506 → 10 538. *Meu Sistema*, *100 Finais* e
>   Hansen com o PGN idêntico. O python-chess segue com 0 erro. Saídas em
>   `testes-livros/fase-66/`.
> - 3 testes novos e 1 ajustado em `test_diagram_side_deduced.py`.
>
> O que ficou aberto:
> - A `question` do Hansen (p. 25: a pergunta fala da posição depois de `11.c4`, e o diagrama
>   é de antes) fica como está, com o erro que já tinha.
> - O lado a jogar deixou de ser causa à parte: o que sobra nele é meio-lance perdido ou
>   variante presa no ponto errado.

---

## Fase 67 — O traço divisor fora do meio

**Objetivo:** o que a Fase 63 deixou aberto. *Meu Sistema* p. 77 e p. 112 são tabuleiros
divididos e continuavam lidos como uma posição só (dois reis pretos na p. 112, as duas
leituras giradas 180°).

> **Feita em 2026-12-12; 1 commit de código.**
>
> - **O diagnóstico da Fase 63 estava errado.** O recorte não sai deslocado meia coluna: é o
>   livro que imprime o traço em 5/8, cinco colunas de um lado e três do outro. A legenda e o
>   texto dizem "à direita", e as peças da direita estão em f–h.
> - **Os cinco eixos com traço fora do meio** nos 1 522 recortes eram três casos: *100 Finais*
>   p. 32, traço nos dois eixos, anotação de um tabuleiro inteiro; *Meu Sistema* p. 77 e
>   p. 112, divididos de verdade; *Meu Sistema* p. 194, a ala da dama e o centro com as duas
>   colunas depois do traço vazias.
> - **A regra (`board_split._off_center_cut`):** um traço só, num eixo só, divide ali se houver
>   peça dos dois lados. A casa com peça é a que tem a média de cinza do miolo a mais de 2 da
>   mediana das casas da mesma cor (`_occupied_cells`). Medido: casa vazia a 0,5, a mais apagada
>   com peça (peão branco na hachura) a 3,9. A diferença para o ladrilho vazio não serve,
>   porque a hachura de duas casas vazias raramente cai na mesma fase. O traço central continua
>   como estava.
> - **Releitura dos quatro livros:** 1 535 → 1 537 registros, só p. 77 e p. 112 mudam, e as
>   quatro partes saem certas casa a casa, com confiança mínima ≥ 0,9997 e de pé.
> - **Livros:** *Meu Sistema* 319 → 321 partidas, não reconhecidos 3 164 → 3 153, lances no PGN
>   4 933 → 4 944, linha principal 3 218 → 3 223. Os lances vão à metade da direita, que é a
>   que o texto nomeia (`1.Kf3 Kg7 2.Kf4 Kf6` na p. 77, `1.Nxg7 Bxg7 2.f6` na p. 112). Os
>   outros três livros saem com o PGN idêntico, e o python-chess segue com 0 erro. Saídas em
>   `testes-livros/fase-67/`.
> - Testes do OCR 351 → 354 (3 novos, 1 renomeado); os três mutantes (sem a guarda do lado
>   vazio, sem a do outro eixo, sem o traço fora do meio) reprovam.

---

## Fase 68 — A posição fora de alcance, medida

**Objetivo:** a maior causa que sobrava na Fase 64, a posição fora de alcance (1 904
primeiras falhas e 3 277 arrastados), que se supunha ser diagrama lido errado. Só medição.

> **Medida em 2026-12-12; nenhum código entrou.** Sobre as saídas de `testes-livros/fase-67/`.
>
> - **O diagrama lido errado é pouco.** Das 2 822 primeiras falhas, 755 têm reparo local (a
>   vez trocada, um meio-lance, voltar alguns lances). Das que sobram, só 604 estão na linha
>   principal de uma partida de diagrama. Ali, trocar **uma** casa do diagrama faz a linha
>   jogar com uma troca só em 34 (18 de peça que faltou) e com 2 ou 3 trocas em mais 36. Em
>   436 nenhuma casa serve.
> - **A legenda "Posição após 35...Re6"** traz o lance que levou ao diagrama, já jogado nele,
>   e o parser tenta jogá-lo de novo: 22 primeiras falhas e 20 arrastadas, só no *Meu Sistema*.
> - **O achado grande é a leitura provisória.** Quando o lance impresso não é legal, o parser
>   joga em caráter provisório o lance legal mais parecido (`AMBIGUOUS_MOVE`). São 1 835 nos
>   quatro livros, e 40 % das primeiras falhas sem reparo local têm uma delas a menos de
>   120 caracteres antes. Em 1 264 os dois lances impressos seguintes não jogam depois dela; só
>   198 são confirmadas por eles; 373 não têm lance seguinte. Ela não conserta a linha: joga um
>   lance que o livro não imprimiu, e a recusa aparece mais adiante.
> - **O gabarito confirma.** O *Najdorf Bg5 Revisited* (o PGN oficial da editora fica fora do
>   repositório) convertido só pelo texto dá 374 leituras provisórias: 312 caem numa posição
>   que não existe no PGN oficial, e nas 62 que existem o lance lido é o do livro só em 4, todas
>   `e4` da posição inicial de um exercício, por acaso.
> - **Os quatro livros vêm da camada de texto do PDF.** O lance impresso é copiado, não lido por
>   OCR: quando ele não joga, quem está errado é o tabuleiro.
> - **Sem a leitura provisória** (contrafactual): não reconhecidos 7 045 → 8 979, primeiras
>   falhas 3 315 → 3 245, e uns 1 835 lances falsos saem do PGN.
> - **Decisão do dono (2026-12-12), "provisória vira recusa":** é a Fase 69.
>
> O que ficou aberto:
> - A legenda "Posição após" (42 erros no *Meu Sistema*).
> - As 436 falhas na linha principal de diagrama que nenhuma casa conserta, e as 993 dentro de
>   variantes, seguem sem causa única.

---

## Fase 69 — A leitura por semelhança vira recusa

**Objetivo:** o achado da Fase 68. Quando o lance impresso não é legal, o lance legal mais
parecido (Levenshtein) não entra mais na partida, nem em caráter provisório.

> **Feita em 2026-12-12.**
>
> - **A regra:** a recusa vale para toda leitura cuja melhor hipótese vem do Levenshtein. Ela
>   fica no `UNRECOGNIZED_MOVE`, a um "Aceitar", e aprender a correção continua igual.
> - **O que segue provisório:** a leitura duvidosa de outras fontes (descritiva ambígua,
>   leitura inglesa num livro em português) não muda.
> - **Fiel ao SPEC:** o §7.2 já dizia que o Levenshtein gera candidato e nunca autoriza
>   sozinho. A tabela do §2.3 dizia que de 0,60 a 0,89 o lance não se aplica.
> - **Nos quatro livros** (`testes-livros/fase-69/`):
>   - Os não reconhecidos sobem: *Meu Sistema* 3 153 → 3 807, *Stonewall* 2 722 → 3 606,
>     *100 Finais* 906 → 1 176, *Hansen* 264 → 351.
>   - O PGN perde 1 840 lances (678, 864, 251 e 47), quase exatamente os 1 834 lances por
>     semelhança que eram jogados. Os lances seguintes já caíam antes.
>   - O python-chess segue com 0 erro nos quatro.
> - **No gabarito:** no *Najdorf* convertido só pelo texto, os lances do PGN que existem no PGN
>   oficial sobem de 288 para 345, e os que não existem caem de 665 para 295. A precisão vai
>   de 30 % para 54 %.
> - **Testes:** os que usavam `Bh5`→`Bb5` como leitura duvidosa agora aceitam e aprendem a
>   hipótese a partir do erro, ou usam a descritiva ambígua (`C3B`, `N-B3`). Os testes da
>   regra reprovam sem ela. Suíte 2 543, portões verdes.

---

## Fase 70 — O lance da legenda "Posição após"

**Objetivo:** o que a Fase 68 deixou aberto. A legenda `Diagrama 5 – Posição após 6.Bd2` nomeia o
lance que o diagrama já mostra jogado, e o programa o jogava de novo.

> **Feita em 2026-12-12; decisão do dono: "Legenda 'Posição após'".**
>
> - **O defeito:** a legenda virava comentário, mas o lance dela ficava de fora. A regra geral
>   de citação o lia como o meio-lance seguinte da linha de cima.
>   - Na partida do diagrama, ele era jogado na posição onde já estava jogado.
>   - Sem diagrama, o número repetido abria uma variante falsa, e a continuação ia para dentro
>     dela.
> - **A regra** (`_named_by_a_position_caption`): o lance numerado logo depois de `Posição
>   após`/`Position after` volta à prosa, só ele. A linha continua desse lance, então o lance
>   seguinte (`4...Ne4!`) é o primeiro da partida, não outra citação.
> - **Só com maiúscula, que é a forma da legenda.** Na prosa corrida do *Stonewall*, `leads to a
>   quiet position after 23.Nxh4 Qxh4` é a linha seguindo dali. A primeira versão, sem a
>   maiúscula, custava 29 lances ao PGN desse livro.
> - **Nos quatro livros** (`testes-livros/fase-70/`):
>   - *Meu Sistema*: não reconhecidos 3 807 → 3 594; lances no PGN 4 266 → 4 391; linha
>     principal 2 896 → 2 913.
>   - A partida a menos (321 → 320) é o diagrama 52, que agora a própria linha confirma
>     (`32.Bxe6 {[#]}`). Era uma partida separada, duplicada.
>   - Os outros três livros saem com o PGN idêntico; o python-chess segue com 0 erro nos quatro.
> - **Testes:** cinco testes novos com posições inventadas, incluindo a partida do diagrama no
>   parser. Eles reprovam sem a regra, sem a maiúscula e sem a linha continuar do lance nomeado.
>   Suíte 2 548, portões verdes.

---

## Fase 71 — O título que fecha a página

**Objetivo:** a medição sobre a Fase 70 achou 29 partidas do *Meu Sistema* começando no meio,
sem diagrama e sem posição (268 lances não reconhecidos). A causa é o quadro do título.

> **Feita em 2026-12-13; o dono pediu para continuar as implementações.**
>
> - **O defeito:** o quadro do título (`Partida 4 / Lee - Nimzovitsch / Ostende, 1907 / Abertura
>   do Peão da Dama`) sai no fim do texto da página em que a partida começa, depois do rodapé. A
>   partida nova era aberta ali, no meio da outra.
>   - A metade de cima ficava sem cabeçalho, colada na partida anterior.
>   - A de baixo começava no lance 33, sem posição.
> - **A regra** (`book_games.mark_games`): a regra vale quando o bloco do título é o fim da página
>   e a página seguinte continua uma partida (o primeiro lance numerado não é o `1.`). Nesse caso
>   o título vai para o começo da partida que começou nesta página.
>   - Esse começo é o separador do resultado da partida anterior.
>   - Sem resultado impresso, é a última linha da página que abre no `1.`.
>   - O nome da abertura vai junto.
> - **O título no pé da página cuja partida começa no `1.` da página de baixo** fica onde está:
>   ele é da partida de baixo.
> - **Nos quatro livros** (`testes-livros/fase-70/` → `testes-livros/fase-71/`):
>   - *Meu Sistema*: não reconhecidos 3 594 → 3 167; lances no PGN 4 391 → 5 222; linha
>     principal 2 913 → 3 521.
>   - O livro tem 19 partidas a menos (320 → 301): eram as metades.
>   - Os outros três livros saem com o PGN idêntico; o python-chess segue com 0 erro nos quatro.
> - **O que ficou:** quando o resultado da partida anterior vem logo antes do título e a página
>   de baixo continua o comentário dela (`Após 24...Qxe6 o mate é forçado`), o título fica onde
>   estava. A regra não sabe de qual partida aquele comentário é.
> - **Testes:** quatro testes novos com texto inventado. Eles reprovam sem a regra, sem a
>   conferência do `1.` e sem a linha do `1.`. Suíte 2 552, portões verdes.

---

## Fase 72 — O lance acima do diagrama

**Objetivo:** depois da Fase 71 não sobrou causa grande e única nos livros. O maior achado foi o
lance impresso sozinho logo acima do diagrama, que virava variante falsa da partida de cima.

> **Feita em 2026-12-13; o dono escolheu esta entre as opções da medição.**
>
> - **O defeito:** no *Stonewall* o lance da linha principal sai sozinho numa linha (`11...Ng4!`),
>   e o diagrama vem logo embaixo com a posição **de antes** dele.
>   - Deixada acima do bloco, a linha ficava com a partida de cima, onde voltava ao lance 11 no
>     fim de uma variante e virava variante falsa ou lance recusado.
>   - A partida do diagrama perdia o lance que diz de quem é a vez: o lado ficava no chute das
>     brancas, e o lance de baixo saía da posição errada.
> - **A regra** (`core/diagram_lead.py`, no começo de `convert_book_text`): a linha de lances logo
>   acima do bloco passa para baixo dele quando os lances jogam da posição do diagrama, na vez
>   que o primeiro número diz.
>   - A vez lida da página e contrária ao lance não é trocada.
>   - A prosa acima do diagrama fica onde está.
> - **Nos quatro livros** (`testes-livros/fase-71/` → `testes-livros/fase-72/`):
>   - *Stonewall*: 333 das 813 linhas acima de um diagrama passaram. Não reconhecidos
>     3 606 → 2 044; lances no PGN 9 674 → 11 195; linha principal 5 606 → 6 121.
>   - O livro sai com 112 partidas a menos (793 → 681): com o lance no lugar, os diagramas se
>     juntam à própria linha.
>   - Nos outros três livros nenhuma linha joga da posição do diagrama, e o PGN sai idêntico.
> - **A medição tinha previsto pouco** (75 variantes falsas, 31 recusas): a maioria das linhas
>   não estava entre parênteses, e sim jogada na linha de cima como se fosse dela.
> - **Testes:** seis testes novos com partida inventada. Eles reprovam sem a regra, sem a
>   conferência dos lances, sem a guarda da vez lida e sem a exigência do número. Suíte 2 558,
>   portões verdes.

---

## Fase 73 — A resposta sozinha na linha

**Objetivo:** a medição sobre a Fase 72 achou 187 lances entre chaves no *Meu Sistema*
(`14.Bxg6+ {hxg6} 15.Qxg6+`): a resposta das pretas saía como comentário.

> **Feita em 2026-12-13; o dono escolheu esta entre as opções da medição.**
>
> - **O defeito:** a coluna do *Meu Sistema* é estreita, e o livro imprime o par de lances
>   partido em linhas curtas: `14.Bxg6+` numa, `hxg6` na de baixo.
>   - Linha curta não bate na margem, e cada uma virava um parágrafo próprio.
>   - O `hxg6` sozinho no dele não tinha lance vizinho e ia para a prosa; a linha seguia sem a
>     resposta das pretas.
> - **A regra** (`book_import._rejoin_lone_replies`, em `_to_chunks`): a linha que é só um lance
>   sem número volta ao parágrafo de cima quando ele acaba num lance numerado das brancas.
>   - Linha que não é lance, ou que vem depois de prosa ou de um lance das pretas, fica onde
>     estava.
> - **Nos quatro livros** (`testes-livros/fase-72/` → `testes-livros/fase-73/`):
>   - *Meu Sistema*: não reconhecidos 3 167 → 2 569; lances no PGN 5 222 → 5 781; linha
>     principal 3 521 → 3 841; lances entre chaves 187 → 18.
>   - Mais 4 diagramas se juntam à própria linha (15 → 19), e o livro sai com 4 partidas a menos
>     (301 → 297).
>   - Os outros três livros saem com o PGN idêntico.
> - **Testes:** seis testes novos com texto inventado. Eles reprovam sem a regra, sem a exigência
>   do lance das brancas e sem a do lance sozinho. Suíte 2 564, portões verdes.

---

## Fase 74 — As notas depois do resultado

**Objetivo:** a medição sobre a Fase 73 achou partidas do *Meu Sistema* ainda começando no meio,
sem posição. A maior delas, Johner - Nimzovitsch, somava 147 lances recusados.

> **Feita em 2026-12-14; o dono escolheu esta entre as opções da medição.**
>
> - **O defeito:** a regra da Fase 71 punha o título do pé da página no lugar do separador que o
>   resultado da partida anterior escreveu. Entre o resultado e o `1.` da partida nova vinham as
>   notas finais da que acabou (`1–0 / Após 25...Bg7 26.Ne5+ Bxe5 / ... / 1.d4 Nf6`), e com o
>   título antes delas a partida nova começava no lance 25.
> - **A regra** (`book_games._game_begun_on_this_page`): quando há lance numerado entre o
>   separador e a linha do `1.`, o título vai para a linha do `1.`
>   (`_notes_after_the_result`).
>   - Sem lance entre os dois, a prosa que apresenta a partida continua com ela, como na Fase 71.
> - **Nos quatro livros** (`testes-livros/fase-73/` → `testes-livros/fase-74/`):
>   - *Meu Sistema*: não reconhecidos 2 569 → 2 424; linha principal 3 841 → 3 862;
>     Johner - Nimzovitsch de 1 para 20 lances.
>   - O livro sai com 2 partidas a mais (297 → 299): as notas finais ficam num trecho só delas,
>     depois do resultado. Lances no PGN 5 781 → 5 764.
>   - Os outros três livros saem com o PGN idêntico.
> - **O que ficou:** o título no pé da página cuja partida começa só no meio da página seguinte,
>   depois das notas da anterior (Tarrasch - Mieses, 26 recusas), continua antes das notas.
> - **Testes:** um teste novo com texto inventado, e o teste do título agora exige que a prosa de
>   apresentação fique com a partida. Eles reprovam sem a regra e com a regra sempre ligada.
>   Suíte 2 565, portões verdes.

---

## Fase 75 — O xeque impresso como cruz

**Objetivo:** a medição sobre a Fase 74 achou, no *Playing the Stonewall Dutch*, lances legais
dentro de comentários: `23.Qe6 {† Kg7 24.Qe5 † Qf6 25.Qxf6 †} Kxf6`. Eram 29 primeiras recusas,
que arrastavam outras 225.

> **Feita em 2026-12-16; o dono escolheu esta entre as opções da medição.**
>
> - **O defeito:** a fonte da Chessage imprime o xeque como cruz colada ao lance (`23.Qe6†`).
>   Solta, a cruz não é lance nem palavra, e `_classify` a dava por prosa. Com dois xeques
>   seguidos, a resposta e o lance do meio ficavam entre duas "palavras", e
>   `_demote_citations` os lia como citação e os punha no comentário.
> - **A regra** (`book_import._DAGGER_CHECK_RE`, em `_repair_glyphs`): a cruz colada ao fim de um
>   lance vira `+`. Vale depois da casa, da promoção (`d1=Q†`) e do roque com letra ou com zero.
>   - Depois de outra letra a cruz é nota de rodapé da prosa (`note†`) e fica como está.
> - **Nos quatro livros** (`testes-livros/fase-74/` → `testes-livros/fase-75/`):
>   - *Stonewall*: não reconhecidos 2 044 → 1 698; lances no PGN 11 195 → 11 793; linha
>     principal 6 121 → 6 478. As 530 cruzes viram `+`, e nenhuma sobra no PGN.
>   - O livro sai com 5 partidas a menos (681 → 676): são 5 diagramas a mais juntados à
>     partida deles (202 → 207), agora que os lances depois deles são legais.
>   - Os outros três livros não usam a cruz e saem com o PGN idêntico.
> - **Testes:** 5 testes novos com texto inventado (`DaggerCheckTests`), que reprovam sob cinco
>   mutantes: sem a regra, com a cruz depois de qualquer letra, e sem cada um dos casos de
>   roque e de promoção. Suíte 2 570, portões verdes.

---

## Fase 76 — A partida que recomeça do lance 1 depois do diagrama

**Objetivo:** a medição sobre a Fase 75 achou, no *Meu Sistema*, partidas de diagrama cujo
primeiro lance é o `1.` de uma partida desde o começo (`O diagrama 135 mostra uma posição que
surge após os lances: 1.e4 e5 2.Nf3 ...`). Lidos a partir da posição do diagrama, nenhum
desses lances é legal, e a partida inteira era recusada.

> **Feita em 2026-12-16; o dono escolheu esta entre as opções da medição.**
>
> - **A regra** (`diagram_lead.restart_games_after_diagrams`, logo depois de
>   `move_leads_into_diagrams`): quando o primeiro lance numerado depois do bloco é o `1.` das
>   brancas, os dois primeiros lances saem da posição inicial e o primeiro não sai do diagrama,
>   o separador `=== ===` entra antes do `1.`, partindo a linha se preciso.
>   - O diagrama fica com a prosa que o apresenta.
>   - A entrada de índice com rótulo (`A) 1.d4 e6 2.Nf3 f5 252`) fica como está: partida, ela
>     deixava de ser lida como índice.
>   - A busca para no cabeçalho ou no separador seguinte, com título ou sem.
> - **Nos quatro livros** (`testes-livros/fase-75/` → `testes-livros/fase-76/`):
>   - *Meu Sistema*: 14 partidas abertas; não reconhecidos 2 424 → 2 235; linha principal
>     3 862 → 4 045; lances no PGN 5 764 → 6 077; partidas 299 → 310.
>   - *Stonewall*: 3 partidas abertas (aberturas de capítulo); não reconhecidos 1 698 → 1 689;
>     linha principal 6 478 → 6 507.
>   - *Hansen*: 1 partida aberta e os mesmos lances (o reparo `initial` já a lia).
>   - *100 Finais*: PGN idêntico.
>   - De bônus, 3 diagramas a mais se juntam à partida deles (*Meu Sistema* 19 → 20,
>     *Stonewall* 207 → 209).
> - **O que ficou:** as variantes de lances anteriores ao diagrama, penduradas na raiz da
>   partida dele (no *Stonewall*, 60 primeiras recusas e 150 com as arrastadas), não têm
>   conserto claro: a parte da partida a que elas pertencem ficou antes do diagrama.
> - **Testes:** 9 testes novos com texto inventado (`GameRestartedAfterTheDiagramTests`), que
>   reprovam sob nove mutantes. Suíte 2 579, portões verdes.

---

## Fase 77 — A marca dupla do diagrama antes do primeiro lance

**Objetivo:** a medição sobre a Fase 76 mostrou que o que resta de recusas nos quatro livros
está espalhado, e o dono mandou procurar melhorias fora do conversor. Do levantamento das
listas "O que ficou aberto", o defeito confirmado e reproduzível de menor custo era o da
Fase 42: partida de `[FEN]` com o diagrama impresso antes do primeiro lance, que confere
adiante, saía com duas marcas (`{[#]} 1... e5 2. Nf3 {[#]} Nc6`).

> **Feita em 2026-12-16; 1 commit de código.**
>
> - **O que o conversor ainda tinha, medido e deixado:** das 1 584 primeiras recusas dos
>   quatro livros, nenhuma família grande tem conserto claro. A variante que começa repetindo
>   o lance já jogado (`8.c5+- ( 8.c5 Kd8 )`, 138 variantes) já entra sem erro; as 50 falhas
>   contadas dentro delas vêm de outras causas. O retorno à partida anunciado em prosa
>   ("Voltemos à partida") dá 8 casos. O resto é texto embaralhado por coluna, lance perdido e
>   variante de lance anterior ao diagrama.
> - **A causa:** o `[#]` entrava nos comentários de antes do primeiro lance (`add_mark` guarda
>   a lista e a posição), `_ParseState.add_move` copiava a lista para o lance, e
>   `_move_diagram_mark` apagava a marca da lista antiga, que ninguém mais lê.
> - **A correção:** `add_move` passa a lista inteira ao lance, sem cópia. A marca sai de onde o
>   livro a pôs e entra depois do lance que o diagrama mostra.
> - **Livros:** os quatro PGNs idênticos aos da Fase 76 (o caso não aparece neles). Saídas em
>   `testes-livros/fase-77/`.
> - **Teste:** 1 novo em `test_font_diagram.py`, que reprova com a cópia de volta. Suíte
>   2 580, portões verdes.
>
> O que ficou aberto, do mesmo levantamento:
> - `services/worker_host.run_process` não fecha o pipe de stderr do filho, e se a leitura
>   falha no meio o filho segue rodando (o teste mostra `ResourceWarning`).
> - ~~A exportação do livro não avisa de lance duvidoso; no editor, o lance lido pela
>   continuação sai verde, não amarelo (Fase 42).~~ Feito na Fase 97.

## Fase 78 — A linha de comando

**Objetivo:** o dono pediu uma linha de comando completa, com IA local, Claude e Codex.
Decisões dele em 2026-12-17: os comandos `converter`, `verificar`, `exportar` e `motor`; a IA
para consertar recusas, para o modo agente e para limpar comentários; os provedores chamados
pelas CLIs instaladas (`claude -p`, `codex exec`) e pela API local do Ollama e do LM Studio,
sem dependência nova; o texto do livro só sai da máquina com opção explícita na linha de
comando, e só o trecho necessário. Esta fase faz a linha de comando sem IA, que é a base das
outras.

> **Feita em 2026-12-17; 2 commits de código.**
>
> - **O documento do PDF inteiro sem Qt:** `full_pdf_document` passou, sem mudança, do
>   controlador da janela para `services/pdf_document.py`. O controlador importava
>   `QtWidgets` no topo, e a linha de comando monta o livro pela mesma função.
> - **`cli.py`:** `pgn-live-editor <comando>` despacha antes de criar a `QApplication`; sem
>   comando a janela abre como sempre. Os quatro comandos chamam as funções da janela: o
>   conversor de livro com os vereditos dos diagramas, a análise, a exportação do livro (com a
>   quarentena) e a varredura do motor. O projeto `.plez` entra com o idioma, o dicionário e
>   os alertas silenciados dele. O PDF passa pelo mesmo `--worker full-pdf` da janela, com o
>   progresso traduzido no `stderr`.
> - **Saída:** um alerta por linha (`arquivo:linha:coluna: severidade CÓDIGO: mensagem
>   [texto]`), com `--json` um objeto só. O `raw_start` do alerta já conta do início do
>   documento: o primeiro protótipo somava o início da partida e errava a posição de 40% dos
>   alertas, conferidos contra o texto nos livros. Código de saída 0, 1 (o `verificar` achou
>   erro) ou 2 (entrada ou opção inválida).
> - **Livros:** os quatro, convertidos pela linha de comando a partir das páginas
>   reconhecidas, saem com o PGN idêntico ao da Fase 77; o `exportar` do projeto que ela grava
>   também.
> - **Testes:** 33 novos em `test_cli.py`, com texto inventado; 16 mutantes, todos mortos. O
>   `cli.py` entra no mypy. Suíte 2 613, portões verdes.
>
> O que ficou aberto:
> - O `.exe` é `--windowed` e não tem console: a linha de comando é a do programa instalado
>   pelo `uv` ou pelo `pip`.
> - Os vereditos dos diagramas no `converter` só têm a prova dos quatro livros, sem teste
>   unitário próprio.
> - **Próximas fases, na ordem combinada:** 79, a camada de IA (provedores, opção de nuvem,
>   teste de conexão); 80, a IA propõe a leitura do lance recusado e o python-chess decide se
>   é legal; 81, a limpeza de comentários; e o modo agente sobre o `--json` desta fase.

## Fase 79 — A camada de IA

O dono pediu a IA local e o Claude na linha de comando. A nuvem entra só com opção
explícita. Esta fase faz o provedor, a regra de privacidade e o teste de conexão; consertar
recusas é a Fase 80.

Medição antes do desenho, com uma pergunta inventada ("P4R" recusado; qual é o SAN?):

| Provedor | Tempo | Resposta |
|---|---|---|
| Ollama `gemma4:e2b-it-qat` | 11–26 s | errou uma de duas (disse d4) e cerca o JSON com ```json |
| LM Studio `gemma-4-12b-qat` | mais de 300 s | raciocina antes: 300 tokens deram 43 s, sem resposta |
| Claude CLI (padrão da assinatura) | 5 s | acertou (e4) |

Decisões do dono:
- O padrão local é o Ollama com o gemma4.
- O Claude usa o Sonnet por padrão.
- O Codex fica para depois, porque não está instalado nesta máquina.

> **Feita em 2026-12-17; 2 commits de código.**
>
> - **`services/executables.py`:** `which_executable` e `path_directories` saíram, sem
>   mudança no corpo, do `engine_service`, que importa o Qt. O motor e a CLI do Claude são
>   achados pelo nome com a mesma proteção contra um executável plantado na pasta corrente
>   (S-15).
> - **`services/ai_providers.py`** (sem Qt, sem dependência nova):
>   - O Ollama e o LM Studio falam a mesma rota de chat no formato da OpenAI, então um
>     cliente `urllib` só serve aos dois.
>   - O Claude roda pela CLI `claude -p` na assinatura do dono, sem ferramentas, sem MCP, sem
>     sessão gravada e numa pasta temporária.
>   - Cada falha vira uma frase para a pessoa: servidor fechado, HTTP, tempo limite, modelo
>     que gasta a resposta pensando, CLI fora do PATH, recusa do Claude.
>   - O `extract_json` tira o objeto do primeiro `{` ao último `}`, o que resolve a cerca
>     ```json e a frase em volta.
> - **Privacidade:**
>   - O `ia.json` só aceita provedor local como padrão. Um `claude` escrito à mão volta ao
>     padrão local, com aviso no log, e a gravação recusa a nuvem.
>   - O Claude só entra com `--provedor claude`.
>   - A linha de comando avisa no `stderr` antes de mandar algo para a nuvem.
> - **`ia testar|modelos`:**
>   - O `testar` pede um JSON fixo, de texto inventado, e confere a volta.
>   - O `--salvar` grava como padrão só um provedor local que passou no teste.
>   - Falha sai com o código 1.
> - **Na máquina:** todos responderam com conexão ok.
>
>   | Provedor | Tempo |
>   |---|---|
>   | Ollama gemma4 | 14 s |
>   | LM Studio gemma-3-4b | 20 s |
>   | LM Studio gemma-4-12b | 41 s |
>   | Claude sonnet | 3,5 s |
> - **Testes:**
>   - 30 novos em `test_ai_providers.py`, com servidor e CLI falsos.
>   - Dos 21 mutantes, 20 morreram. O vivo mostrou uma condição redundante no
>     `extract_json`, que foi removida.
>   - Suíte 2 643, portões verdes.
>
> O que ficou aberto:
> - O Codex não tem provedor; quando estiver instalado, ele entra como o Claude, por
>   `codex exec`.
> - O teste de conexão confere que o modelo segue o formato, não que ele lê xadrez. A
>   qualidade da leitura é medida na Fase 80, com a legalidade decidida pelo python-chess.
> - O LM Studio não tem modelo padrão: o modelo vem de `--modelo` ou do `--salvar`.

## Fase 80 — A IA conserta recusas

O plano era que a IA propusesse a leitura do lance recusado e que o python-chess decidisse
se ela é legal. A medição mudou o desenho.

**Medição** (os quatro livros da Fase 79):

- **As recusas:** dos 5 451 lances recusados, 2 063 são o primeiro de uma cadeia; os outros
  são consequência dele.
- **O lance recusado está bem escrito:** em 99% dos casos é SAN bem formado, e o que o
  recusa é só não ser legal naquela posição. O erro de leitura costuma estar antes: um lance
  lido errado, um lance repetido, a vez trocada.
- **Força bruta sem IA:** trocar o lance recusado por cada lance legal da posição, em 100
  recusas, quase nunca conserta a partida. Qualquer lance legal do lado certo já tira um
  erro, então a regra "menos erros" sozinha aceitaria lance inventado.
- **IA local:** o gemma4 do Ollama esgotou os tokens pensando em 23 de 24 perguntas. Com o
  raciocínio desligado, respondeu as 24, mas só inventava lances.
- **Claude Sonnet** (24 trechos curtos, com o sim do dono): 8 correções deixavam a linha
  legal. Só 3 tinham cara de leitura; as outras 5 trocavam vários lances ou inventavam um.

**Decisões do dono:** proposta estrita, só correção que pareça erro de OCR, e nunca aplicada
sozinha.

> **Feita em 2026-12-18; 2 commits de código.**
>
> - **Modelo local sem raciocínio:** `local_reasoning` no `ia.json`, padrão `none`, vai ao
>   servidor local como `reasoning_effort`. O gemma-4-12b do LM Studio passou de 41 s para
>   3 s no `ia testar`.
> - **`services/ai_repair.py`** (sem Qt):
>   - **O que a IA recebe:** a primeira recusa de cada cadeia, com o trecho da linha em
>     volta dela (3 lances antes, 3 depois) e a posição antes do trecho. Ela devolve o
>     trecho reescrito.
>   - **Quando a reescrita vira proposta:** só se passar pelas duas regras.
>     - *Parece erro de OCR:* troca um lance só, em até 2 letras, ou apaga um lance que
>       aparece de novo no trecho.
>     - *A linha fica legal:* reanalisada a partida, não sobra erro do trecho ao fim da
>       linha, e a partida fica com menos erros.
>   - **Recusa que não é perguntada:** a que tem menos de 2 lances depois dela na linha.
>     Numa variante de um lance só, qualquer lance legal "conserta"; foi assim que o Sonnet
>     propôs Kf6→Kf7.
> - **`consertar`:**
>   - Só mostra as propostas.
>   - `--aplicar` grava num arquivo novo (`-o`) e nunca na entrada.
>   - Com `--provedor claude`, avisa quantos trechos vão à nuvem.
>   - `--limite` (10 por padrão) diz quantas recusas perguntar.
> - **Medição pelo código final:**
>
>   | Provedor | Recusas perguntadas | Propostas | Descartadas pela regra |
>   |---|---|---|---|
>   | Claude Sonnet | as 24 da medição | 4 (Nd7→Nbd7, e5 repetido apagado, Ng6→Ng5, Kf6→Kf7) | 2 |
>   | gemma4 local | 80 (20 por livro) | 0 | 2 |
>
>   A proposta Kf6→Kf7 é a da variante de um lance, que a regra dos 2 lances agora nem
>   pergunta. Nos quatro livros há 1 325 recusas com lances depois para confirmar e 738 sem.
>   Os PGNs convertidos são idênticos aos da Fase 79.
> - **Testes:**
>   - 24 novos em `test_ai_repair.py`, com partida inventada e IA falsa.
>   - 2 novos em `test_ai_providers.py`.
>   - 25 de 25 mutantes mortos.
>
> O que ficou aberto:
> - **Rendimento:** a correção de OCR pega pouco; o Sonnet deu proposta em cerca de 1 de
>   cada 8 recusas. As correções estruturais ficam de fora de propósito: reabrir parênteses
>   de uma variante, ou inserir um lance perdido. Uma delas, do Sonnet, parecia certa (a
>   variante 20...Nh8 posta entre parênteses), mas a regra não tem como separar a certa da
>   inventada.
> - **Custo:** com o Claude, perguntar todas as 1 325 recusas levaria umas 5 horas (cerca de
>   14 s por pergunta) e gastaria o limite da assinatura. O `--limite` e o `--partida`
>   existem para isso.
> - **Painel:** a proposta ainda não aparece no painel de alertas da janela, só na linha de
>   comando.
> - **Próximas:** a Fase 81, a limpeza de comentários; e o modo agente.

## Fase 81 — A limpeza dos comentários

A Fase 78 deixou a limpeza de comentários como papel da IA. A medição mostrou outro defeito,
maior, que não precisa de IA.

**Medição** (os quatro livros da Fase 80):

- **Frase partida em comentários:** no *Meu Sistema*, 10 164 comentários eram o meio de uma
  frase: `{não havendo portanto} {motivo para pressa.}`. Nos outros três livros quase não
  acontece; o que há de comentários colados ali é índice, título e marca de página.
- **A causa:** a coluna do *Meu Sistema* tem uns 45 caracteres, e a página da frente chega a
  114. `join_wrapped_lines` mede a margem pela linha mais larga do texto, e nenhuma linha da
  coluna chega perto dela.
- **Erro de ortografia do OCR:** raro. Das 24 palavras suspeitas sorteadas (palavra rara a
  uma letra de uma palavra comum do livro), só `coluns` era erro. O gemma4 local deixou as
  outras 23 em paz e trocou `coluns` por `colunas` (o certo era `coluna`), a 2 s por pergunta.
- **Juntar as linhas antes da conversão:** perde lances. O parágrafo decide onde abre a
  variante. O protótipo que juntou a prosa da coluna estreita perdeu 173 lances em 17
  partidas de diagrama, e o lance citado no meio da prosa (`seria 8.exd4 - quando`) deixava de
  ser lido.

**Decisões do dono:** juntar a prosa no conversor, sem IA; nenhum lance a menos.

> **Feita em 2026-12-18; 1 commit de código.**
>
> - **`core/comment_joins.py`:** depois da conversão, só se juntam comentários colados, com
>   só espaço entre eles, que já são do mesmo lance. A junta exige duas coisas: o primeiro
>   comentário não fecha a frase, e o segundo começa com palavra minúscula que não é lance de
>   peão.
>   - **Ficam separados:** a marca de página, o comentário do diagrama e o `{[#]}`, que não
>     recebem prosa; e o índice e o título, que começam com maiúscula.
>   - **Palavra partida por hífen:** é remontada pelo vocabulário do próprio livro.
>     - `pos-|sibilidades` perde o hífen, porque `possibilidades` aparece no texto.
>     - `constituindo-|se` o guarda, porque `se` é pronome.
>     - `casa-|chave` também o guarda, porque `casa` é palavra do livro.
> - **Livros:** nenhum lance muda; os nós de cada partida são os mesmos nos quatro.
>   - *Meu Sistema*: os comentários caem de 16 795 para 7 678, e as frases partidas de 10 164
>     para 1 099. As que sobram são quase todas título, índice ou marca de página.
>   - Nos outros três livros entraram 8 juntas: um título em duas linhas, um endereço, uma frase.
> - **Testes:** 31 novos em `test_comment_joins.py`, com texto inventado; 20 de 20 mutantes
>   mortos. O teste da alternativa da página 139 do *Meu Sistema* passa a esperar a frase
>   inteira num comentário.
>
> O que ficou aberto:
> - **O cabeçalho corrido da página dentro da prosa:** `...que podem dispor na} {Meu Sistema
>   - A. Nimzovitsch}`. A linha do cabeçalho do livro não sai como mobília de página.
> - **A palavra partida por hífen dentro do parágrafo:** nos livros de coluna larga, a junção
>   de linha deixa `recon- quistando` e `dark- squared` com o espaço (73 no *Meu Sistema*, 47 no
>   *Stonewall*). A regra do vocabulário daria conta, mas mudaria a saída dos quatro livros e
>   fica para uma fase própria.
> - **Ortografia com IA:** o gemma4 serve para isso, mas há poucos erros a corrigir. Fica fora
>   até o dono pedir.
> - **Próxima:** o modo agente.

## Fase 82 — O padrão de cabeçalho do livro

O conversor reconhece o cabeçalho de quatro livros por regras fixas (`book_games`): `Game # 9`,
`GAME 3`, `Partida 17` e `FINAL 4`. Cada livro novo imprime o cabeçalho do seu jeito, e ali os
jogadores e o evento viram comentário:

```
12
Kasparov,G – Karpov,A
World Championship, Moscow 1985 (16)
Sicilian Defence [B44]
```

saía `{Kasparov,G - Karpov,A} {World Championship, Moscow 1985 (16)}` e `[White "?"]`.

**Decisão do dono:** em vez de o programa adivinhar, a pessoa ensina o formato de cada livro.
Três etapas: o núcleo (formato, leitor e CLI), o diálogo na janela que monta o padrão a partir
da seleção, e a sugestão do padrão pela IA, que propõe e a prévia decide.

> **Etapa 1, o núcleo: feita em 2026-12-18.**
>
> - **`core/header_patterns.py`:** uma linha do padrão por linha impressa, com cada tag entre
>   chaves: `{White} – {Black}`. O texto fora das chaves é literal, com as folgas da página:
>   espaço casa com espaço, pontuação aceita espaço dos lados, traço casa com traço, letra não
>   olha maiúscula.
>   - **Cada tag lê o que ela pode ser:** `{Date}` lê data ou ano (e a temporada `1971/72`
>     vira `1971`), `{WhiteElo}` três ou quatro dígitos, `{ECO}` o código, `{Round}` um número,
>     `{White}`/`{Black}` texto que começa por letra. É o tipo da data que deixa
>     `{Event} {Date}` ler um evento de várias palavras. Tag desconhecida lê qualquer texto;
>     `{_}` lê e descarta.
>   - **Linha opcional** pode faltar; entre as linhas cabe o enfeite de página (o mesmo
>     `FILLER_LINE_RE` de `book_games`, que agora o importa daqui).
>   - **Linha com lance numerado nunca é cabeçalho.** Sem isso, `{Opening}` opcional lia
>     `1.e4 c5 2.Nf3` como nome de abertura e a partida perdia os lances.
>   - **O "quase":** a primeira linha casou e uma obrigatória de baixo não. Só conta com duas
>     linhas casadas, porque `{Round}` sozinho casa com todo número solto do livro.
> - **Conversor:** `BookImportOptions.header_patterns`. O padrão vem antes das formas medidas,
>   que continuam valendo onde ele não lê nada; sem padrão a saída é a de sempre.
> - **Projeto:** `ProjectState.header_patterns`, cru como os registros de diagrama; padrão que
>   não dá para ler é avisado na barra de status e os outros seguem. A conversão da janela
>   (Ctrl+Shift+L e a página do PDF) usa o padrão do projeto.
> - **CLI:** `cabecalhos ENTRADA` é a prévia, sem converter: os blocos lidos com as tags e os
>   "quase" com a linha que falhou; sai com 1 se nada foi lido. O padrão vem de
>   `--padrao-cabecalho` (`.json` com um padrão ou uma lista, ou um `.plez` que tenha um) ou de
>   `--linha`/`--opcional`. `--gravar PROJETO.plez` o guarda no projeto. `converter` aceita as
>   mesmas opções e grava o padrão no `--projeto`.
> - **Testes:** 41 novos em `test_header_patterns.py` e 10 em `test_cli.py`, com nomes
>   inventados.
>
> O que ficou aberto:
> - **As quatro formas medidas como padrões de fábrica:** a regra fixa tem o que um padrão
>   ainda não tem (o título que fecha a página no *Meu Sistema*, o subtítulo do `FINAL N`), e
>   fica como está até o padrão dar conta dos quatro livros com a mesma saída.
> - **Etapa 2:** o diálogo que monta o padrão a partir da seleção no editor, com a prévia.
> - **Etapa 3:** a IA sugere o padrão a partir da seleção.

> **Etapa 2, o diálogo: feita em 2026-12-18.**
>
> - **Estrutura > Ensinar padrão de cabeçalho pela seleção...** (Ctrl+Shift+H, também no
>   botão direito). A seleção vale pelas linhas inteiras que toca; sem seleção, a barra de
>   status pede uma.
> - **`ui/header_pattern_dialog.py`:** uma linha da tabela por linha impressa, com o padrão
>   sugerido ao lado, a marca de opcional e a coluna **Lê** (as tags que a linha do padrão lê
>   ali, "não lê esta linha" ou o erro). Embaixo, a prévia no livro inteiro: os blocos lidos e
>   os "quase", e se o padrão lê o próprio exemplo; duplo clique seleciona a linha no editor.
>   - Linha do padrão vazia fica fora dele. Linha que não dá para ler bloqueia a gravação, mas
>     não a prévia, que segue com o resto.
>   - Com padrões já no projeto, a pessoa escolhe somar ou substituir, e a prévia conta com
>     o que a conversão vai usar.
>   - Gravar só muda o projeto (`header_patterns`, com o asterisco no título); o texto muda
>     na conversão de livro, com a prévia dela.
> - **`suggest_pattern`** (core): rodada sozinha, título numerado (`Game # 9`, `PARTIDA 7`),
>   jogadores com Elo e ECO, evento com data (e a rodada entre parênteses), abertura com ECO,
>   comentarista (`Notas de ...`). Tag já lida em cima vira `{_}`. O ano decide entre evento
>   e título: `Lisboa 1960` é evento, não a partida 1960. O cabeçalho acaba no primeiro lance.
>   Linha sem forma conhecida vira `{_}`, que agora vale sozinho numa linha ("qualquer linha
>   aqui"), menos na primeira.
> - **As linhas do editor:** a prévia conta linha como o editor, só no `\n`. O `splitlines`
>   também quebrava no `\x0c` do PDF, e a linha 40 da prévia deixaria de ser a 40 do editor.
> - **Testes:** 15 novos em `test_header_patterns.py` (sugestão, `{_}` sozinho, linhas do
>   editor) e 18 em `test_header_pattern_ui.py` (diálogo e fluxo na janela, até a conversão).
>
> O que ficou aberto:
> - ~~**Editar ou apagar um padrão gravado** sem um exemplo selecionado: hoje se substitui todos.~~
>   Feito na Fase 92.
> - **Etapa 3:** a IA sugere o padrão a partir da seleção.

> **Etapa 3, a IA sugere o padrão: feita em 2026-12-18.**
>
> - **`services/ai_header_pattern.py`:** a pergunta leva as regras do padrão, o exemplo como
>   lista JSON e até três cabeçalhos do livro que o padrão atual quase leu. A resposta passa
>   pela regra **linha a linha**:
>   - a IA só mexe onde a sugestão por regra **chutou** (`SuggestedLine.guess`): a primeira
>     linha copiada como está, `{Opening}` opcional, `{_}`, número sozinho fora do padrão;
>   - a linha dela só entra se ler a sua linha impressa. Tag que já tem dono vira `{_}`, e a
>     da regra tem a vez. O padrão que resulta precisa valer e ler o exemplo;
>   - com linha recusada, uma segunda pergunta leva a resposta e o motivo. Fica a rodada que
>     mudou mais linhas. Erro do provedor (sem resposta, tempo esgotado) não pergunta de novo.
> - **Janela:** o botão **Sugerir com a IA (provedor modelo)** aparece quando há modelo local
>   gravado no `ia.json`, que nunca guarda a nuvem. Roda num `WorkerHost`; troca só as linhas
>   que a pessoa não mexeu e diz quais mudou, em quanto tempo, e (na dica) o que recusou.
>   Fechar o diálogo descarta a resposta, mas não interrompe o servidor.
> - **CLI:** `cabecalhos LIVRO --exemplo N-M` mostra o padrão sugerido para essas linhas e a
>   prévia com ele; `--ia` pede a melhora, com `--provedor`/`--modelo` como no `consertar`. A
>   nuvem avisa no stderr o que sai: as linhas do exemplo e quantos cabeçalhos parecidos.
>   `--json` traz `sugestao` (linhas, `da_ia`, `notas`, `segundos`, `erro_ia`).
> - **Medido** em três cabeçalhos inventados, no Ollama da máquina:
>   - a resposta inteira do gemma4 de 2B (15 a 45 s) não leu o exemplo em nenhum dos três:
>     `{Round}: {Round}`, `{White},G – {Black},A`. Com a pergunta em linhas numeradas, ele lia
>     o número da linha como parte do cabeçalho; por isso o exemplo vai como lista JSON;
>   - o de 4B acertou um em três, levando de 40 a 90 s, e estourou o prazo de 180 s em dois;
>   - aceita linha a linha, sem limite ao chute, o 2B **piorava** linhas certas da regra, o
>     que deu a regra do chute. Com ela, o 2B nunca piora a sugestão e às vezes acerta o que a
>     regra não sabe (`1921` como `{Date}`, `Havana` como `{Site}`), sobretudo na segunda
>     rodada. Também erra lendo `1921` como `{Round}`: a coluna Lê mostra antes de gravar;
>   - o Claude não foi medido: a CLI dele não está logada nesta máquina.
> - **Testes:** 33 em `test_ai_header_pattern.py` (chute, conferência, pergunta, segunda
>   rodada, perguntador da janela, CLI) e 7 em `test_header_pattern_ui.py` (botão em segundo
>   plano, linha mexida que fica, falha, cabeçalhos parecidos), com provedor falso.
>
> O que ficou aberto:
> - ~~**A primeira linha que a regra copia como está**~~ (`(23) Capablanca, J.R. - Lasker, Em.`)
>   só lia aquela partida: feito logo depois, abaixo.
> - **Medir com o Claude e com um modelo local maior** antes de dizer quanto a IA ajuda.
> - ~~**Editar ou apagar um padrão gravado** sem um exemplo selecionado.~~ Feito na Fase 92.

> **A regra aprende `(rodada) Branco - Preto`: feito em 2026-12-18.**
>
> - A linha de jogadores aceita a rodada na frente, com a pontuação impressa: `(23)`, `[23]`,
>   `23.` ou `23` seguido de espaço, e `( 23 )` com espaço dentro. A sugestão fica
>   `({Round}) {White} - {Black}` (com Elo e ECO, se houver) e deixa de ser chute: a IA não
>   mexe mais nela.
> - Marca quebrada (`(23 Ferraz`, `23) Ferraz`) continua chute: a linha é copiada como está.
>   Rodada já lida numa linha de cima vira `({_})`.
> - No livro de rascunho da medição da etapa 3, o padrão sugerido passou de 1 bloco lido (o
>   próprio exemplo) para 2, sem IA.
> - **Testes:** 4 novos em `test_header_patterns.py`. Os testes da IA trocaram o exemplo de
>   linha desconhecida por `Partida 23: Ferraz, G. x Quintela, A.` (jogadores separados por
>   "x"), que a regra continua sem conhecer.
> - ~~**Ainda chute:** o ECO sozinho (`[D61]`) e o ano sozinho (`1921`)~~: feitos logo depois,
>   abaixo.

> **A regra aprende o ECO sozinho e o ano sozinho: feito em 2026-12-18.**
>
> - **ECO sozinho:** `[D61]`, `(C00)`, `B44` e `B44.` viram `[{ECO}]`, `({ECO})`, `{ECO}`,
>   `{ECO}.`, opcionais como a abertura (menos na primeira linha). O ECO é testado antes do
>   título: `D61` tem a forma de `Partida 17`, e viraria `D{Round}`. O ponto final impresso
>   fica no padrão; sem ele, `{ECO}` não lia o próprio `B44.`.
> - **Ano sozinho:** um número de `1500` a `2099` numa linha que não é a primeira vira
>   `{Date}`, se a data ainda não foi lida. Antes ficava fora do padrão, como número de
>   página. A página de verdade segue enfeite: `{Date}` pede quatro dígitos, e a leitura
>   tenta a linha do padrão antes de pular a linha como enfeite, então `88` entre o evento e
>   o ano é pulado e `1922` é lido. Na primeira linha, o número sozinho segue `{Round}`; um
>   segundo ano, com a data já lida, segue fora do padrão.
> - No livro de rascunho da medição, o padrão sugerido agora lê rodada, jogadores, data e ECO
>   das duas partidas, sem IA. Só `Havana` segue chute (`{Opening}` opcional).
> - **Testes:** 6 novos em `test_header_patterns.py`. Os testes da IA trocaram de novo as
>   linhas desconhecidas: `Mestre: Silva` e `Árbitro: Costa` no lugar do ano e do ECO.
> - ~~**Ainda chute:** a cidade sozinha (`Havana`)~~: feita logo depois, abaixo.

> **A regra aprende a cidade sozinha: feito em 2026-12-18.**
>
> - Pela palavra, `Havana` tanto pode ser cidade quanto o nome da abertura que o livro
>   imprime abaixo dos jogadores. O que decide é o **vizinho**: a linha só de palavras logo
>   acima ou abaixo do ano sozinho (lido como `{Date}`; linha em branco não conta) vira
>   `{Site}`, obrigatória e não mais chute.
> - A linha precisa ter até quatro palavras (`Rio de Janeiro`, `Wijk aan Zee`), nenhum dígito
>   e nenhuma palavra de abertura (`Defesa`, `Defence`, `Gambito`, `Ataque`, `Variante`,
>   `Sistema`...): `Defesa Francesa` antes do ano segue `{Opening}`. Só vale onde a regra ia
>   chutar: `Notas de Fulano` antes do ano segue comentarista.
> - Sem o ano ao lado, ou com a data já lida em cima, a linha de palavras segue `{Opening}`
>   opcional, como chute.
> - No livro de rascunho da medição, o padrão sugerido agora lê tudo pela regra, sem chute:
>   `({Round}) {White} - {Black}`, `{Site}`, `{Date}`, `[{ECO}]`.
> - **Testes:** 5 novos em `test_header_patterns.py`, e o de leitura do livro inteiro passou
>   a conferir a cidade da segunda partida.
> - **Ainda chute:** a cidade sem ano ao lado (`Lisboa` sozinha, ou com o ano na mesma linha
>   do evento). Ali a IA continua sendo quem ajuda.

> **A regra lê a cidade com o ano na mesma linha como `{Site} {Date}`: feito em 2026-12-18.**
>
> - Decidido pelo dono: `Havana 1921` é a cidade e o ano, não o evento. Antes a linha virava
>   `{Event} {Date}`. Agora `Havana 1921`, `Vilnius, 1912`, `Rio de Janeiro 1979`,
>   `Hastings 1895/96` e `Lisboa 1960 (3)` viram `{Site} {Date}` (com a vírgula e a rodada
>   impressas).
> - A parte antes do ano precisa passar pelas guardas da cidade sozinha (até quatro palavras,
>   sem palavra de abertura) e não ter **palavra de torneio**: `zonal`, `torneio`,
>   `championship`, `ch`, `open`, `aberto`, `memorial`, `olympiad`, `cup`, `liga`, `masters`,
>   `blitz`... Com ela, segue `{Event} {Date}` (`Ptuj zonal 1995`, `Aberto do Porto 1990`).
> - `World Championship, Moscow 1985 (16)` não muda: o evento antes da vírgula e a cidade
>   depois dela.
> - **Limite conhecido:** torneio com nome de patrocinador e sem palavra de torneio
>   (`Hoogovens Wijk aan Zee 1999`) vira `{Site}`. A pessoa corrige no diálogo.
> - **Testes:** 3 novos em `test_header_patterns.py`; seis expectativas antigas trocaram
>   `{Event}` por `{Site}`.

> **A regra lê o título com marca de número (`Partida N.º 61`): feito em 2026-12-18.**
>
> - Antes, só `Partida 17` e `Game # 9` viravam título; `Partida N.º 61` ficava fora do padrão.
>   Agora a marca entre a palavra e o número entra como texto fixo: `N.º`, `Nº`, `N°` (o grau
>   que o OCR troca pelo ordinal), `No.`, `Nr.`, `Núm.`. `Partida N.º 61` vira
>   `Partida N.º {Round}`.
> - **Ponto final do título:** `Jogo 3.` virava `Jogo {Round}`, que não lia a própria linha.
>   Agora vira `Jogo {Round}.`, como o número sozinho já fazia.
> - **Discutido e deixado de lado:** pôr o título em `{Annotator}`. Essa tag é o nome de quem
>   comenta a partida, e `{Annotator}` sozinho casaria com qualquer linha do livro. O número da
>   partida vai para `{Round}`, como nas formas medidas.
> - **Testes:** 1 novo em `test_header_patterns.py`, com oito formas impressas.

> **A regra lê o `x` entre os jogadores: feito em 2026-12-18.**
>
> - `E. GELLER x V. SMYSLOV` vira `{White} x {Black}`. O `x` (ou `X`) precisa de espaço dos dois
>   lados, como o traço: `Alex Smith` não é dois jogadores.
> - **Abertura com traço não é jogador:** `Peão Dama — Defesa Nimzovitch` tem traço com espaço
>   dos lados e virava `{White} — {Black}`, deixando os jogadores de verdade em `{_} x {_}`.
>   Linha com palavra de abertura (`defesa`, `gambito`, `ataque`...) não é mais a dos jogadores.
> - **Palavra de torneio sem ano:** `Torneio dos Candidatos` virava `{Opening}` opcional (chute).
>   Com palavra de torneio e sem palavra de abertura, agora vira `{Event}`.
> - O bloco inteiro do livro (`Partida N.º 61` / abertura / `GELLER x SMYSLOV` / `Torneio dos
>   Candidatos` / `Amsterdã, 1956`) sai sugerido sem chute e lê as sete tags.
> - **Testes:** 4 novos em `test_header_patterns.py`.

> **Gravar aplica o padrão ao bloco selecionado: feito em 2026-12-18.**
>
> - Antes, "Gravar no projeto" só guardava o padrão; as tags só apareciam depois do Ctrl+Shift+L.
>   A pessoa gravou, exportou e viu o bloco como comentário (`{Partida N.o 61 Peão Dama ...}`),
>   sem `[White]` nem `[Round]`.
> - **Decidido pelo dono:** gravar e aplicar no mesmo gesto. As linhas selecionadas viram o
>   bloco `[Tag "valor"]` que o padrão lê, num Ctrl+Z só (`header_patterns.apply_to_block`). O
>   enfeite entre as linhas e o que vem depois do cabeçalho na seleção ficam. Sem o `=== ===`
>   da conversão: o bloco de tags sozinho já abre a partida no editor.
> - **Só o bloco:** o resto do livro continua esperando o Ctrl+Shift+L. No livro em notação
>   descritiva da Partida N.º 61, converter o documento inteiro põe `4. ... BXC+` dentro de um
>   comentário, enquanto o editor lê esses lances direto. Por isso Gravar não converte o resto.
> - Padrão que não lê o bloco a partir da primeira linha, ou texto que mudou com o diálogo
>   aberto: o padrão é gravado e o texto fica como estava, com aviso na barra de status.
> - **Testes:** 2 em `test_header_patterns.py`, 2 em `test_header_pattern_ui.py` (com o Ctrl+Z).

> **A sugestão do padrão volta para baixo do portão do CRAP: feito em 2026-12-18.**
>
> - O CI do `master` ficou vermelho desde o push das regras da sugestão: o portão do CRAP em
>   `core/` (R-908) pegou `_suggest_line` (complexidade 34), `suggest_pattern` (19) e
>   `_beside_year` (10), todas com 100% de cobertura.
> - `_suggest_line` virou uma lista de leitores, um por forma (`_read_year`, `_read_number`,
>   `_read_eco`, `_read_event`, `_read_title`, `_read_players`, `_read_opening`,
>   `_read_annotator`), tentados na mesma ordem de antes, e o chute da linha que ninguém leu
>   (`_guess_line`). A ordem continua decidindo a linha de duas formas: `D61` e `Moscow 1960`
>   antes do título.
> - `suggest_pattern` passou o enfeite e a montagem de cada linha para `_left_out` e
>   `_suggested`; `_beside_year` virou `_year_above` ou `_year_below`.
> - Sem mudança de comportamento: os testes da sugestão não mudaram. A maior complexidade do
>   módulo agora é 9; o portão mede 0 funções com CRAP ≥ 10 em `core/`.
>
> **O portão de duplicação volta a passar: feito em 2026-12-18.**
>
> - Depois do conserto do CRAP, o CI do `master` seguiu vermelho no portão de duplicação
>   (R-909): 13 pares fora da allowlist, todos com uma função do padrão de cabeçalho. Sete
>   eram os leitores `_read_*` entre si, com o mesmo "casou? senão `None`" copiado em cada um.
> - Os leitores viraram a tabela `_FORMS`: a expressão, quem escreve a linha do padrão, se ela é
>   opcional, se guarda o ponto final e o que a expressão sozinha não decide. `_suggest_line`
>   casa a expressão num lugar só. A ordem das formas é a de antes.
> - O bloco `[Tag "valor"]` (`tag_block`) e as tags numa linha só (`tags_on_one_line`) moram em
>   `core/pgn_headers.py`, usados pelo conversor, pelo padrão, pela CLI e pelo diálogo.
> - Dois pares ficaram na allowlist, por coincidência de forma entre assuntos sem relação.
> - Sem mudança de comportamento: em 195 303 blocos inventados a sugestão é igual à de antes, e
>   os testes não mudaram.
> - **Em aberto:** `suggest_pattern` levanta `HeaderPatternError` quando a primeira linha do
>   exemplo só tem símbolos (`***`); `cabecalhos --exemplo` acaba em traceback. Já era assim antes.
>   Corrigido em 2026-12-19, no bloco abaixo.
>
> **O exemplo que começa por símbolos: corrigido em 2026-12-19.**
>
> - A linha só de símbolos (`***`, `———`) antes da primeira linha do padrão é enfeite e fica fora
>   dele, como a linha em branco; quem abre a partida é a linha de baixo. Antes ela virava texto
>   fixo, que o padrão recusa, e a recusa derrubava o comando e a janela, que usam a mesma função.
> - Exemplo só de símbolos: `cabecalhos --exemplo` diz numa frase que a sugestão não vale.
> - Em 150 000 blocos inventados, com muitos símbolos, nenhum levanta erro (antes, 49 977), e a
>   sugestão dos outros é igual à de antes.
> - **Em aberto:** na janela, quando a seleção começa por uma linha fora do padrão (`***` ou linha
>   em branco), o padrão é gravado e lê o livro, mas o diálogo diz que ele não lê o exemplo e o
>   bloco selecionado não vira cabeçalho. Com a linha em branco já era assim antes.
>   Corrigido em 2026-12-19, no bloco abaixo.

> **A seleção que começa fora do padrão: corrigida em 2026-12-19.**
>
> - O diálogo confere o exemplo, e a janela troca o bloco, a partir da linha onde o padrão
>   começa, e não mais da primeira linha selecionada. As linhas de cima (`***`, linha em branco,
>   marcador de página, ou a que a pessoa esvaziou na tabela) ficam no texto, acima do cabeçalho.
> - Como na conversão de livro, vale o primeiro cabeçalho de cima para baixo: um padrão já
>   gravado no projeto que lê desde uma linha de cima continua valendo.

## Fase 83 — O modo agente

A Fase 78 deixou o modo agente para o fim: saída JSON e comandos estáveis, para o Claude
Code ou o Codex dirigirem o programa sozinhos.

**Medição** (os quatro livros da Fase 81):

- **5 451 erros.** 65% têm um candidato que a janela aceita num clique. Cerca de 60% são
  cascata da primeira recusa e somem quando ela é consertada.
- **Pela linha de comando, o agente só conseguia ler.** Nenhum comando agia sobre um alerta
  num `.plez`. O `--json` não dizia qual alerta era cascata nem o trecho exato no texto (o
  `texto` vem normalizado: `Rf5#-` por `Rf5++-`). Também não dizia as ações que o alerta
  aceita, nem a posição do lance.
- **O protótipo** aceitou o melhor candidato fora da cascata, em rodadas. O *Hansen* caiu
  de 351 para 163 erros em cinco rodadas, a 0,6 s cada.

**Decisões do dono:** um comando `aplicar` com as ações da janela mais a troca livre de
texto; ele grava sempre num arquivo novo (`-o`); o agente aprende pelo README e por uma
skill pronta.

> **Feita em 2026-12-18; 4 commits de código e documentação.**
>
> - **O `--json` diz onde agir:** cada alerta traz:
>   - `id` (`inicio:fim:codigo`), `inicio`, `fim` e `trecho`, o texto como está no arquivo;
>   - `cascata`;
>   - `acoes`, as que o `aplicar` aceita; o achado do motor não oferece nenhuma;
>   - `sugestoes`, com o texto que o aceitar grava;
>   - `fen` e `legais`, só fora da cascata: na cascata, a posição guardada é a da primeira
>     recusa.
>
>   Todo objeto leva `versao: 1`, e com `--json` o erro de uso também sai como objeto.
> - **O `verificar` filtra:** `--partida N` e `--sem-cascata`. No *Stonewall*,
>   `--so-erros --sem-cascata` leva o `--json` de 3 MB para 960 KB.
> - **`services/agent_actions.py` e o comando `aplicar`:** fazem os gestos do painel de alertas
>   (aceitar, comentar, ignorar, aprender) e a troca livre. As ações vêm de uma lista JSON,
>   num arquivo ou na entrada padrão.
>   - Cada ação só vale se o alerta ainda existe na análise da entrada e oferece a ação.
>   - A troca só vale se o trecho esperado estiver lá.
>   - Duas ações no mesmo trecho: a segunda é recusada.
>   - Ignorar e aprender gravam no projeto e por isso só valem com `.plez`.
>   - O resultado vai para um arquivo novo do mesmo tipo e diz os erros antes e depois.
>   - Sai com 1 se recusou alguma ação; se recusou todas, não grava nada.
> - **README e skill:** a seção "Modo agente" e `docs/agente/pgn-live-editor/SKILL.md`.
> - **Livros:** os quatro PGN do `converter` são idênticos aos da Fase 81. Um agente de
>   mentira, só pela linha de comando, aceitou a primeira sugestão de cada raiz, em três
>   rodadas, sem nenhuma recusa:
>
>   | Livro | Erros: antes → depois |
>   |---|---|
>   | *Hansen* | 351 → 184 |
>   | *Villa* | 1 176 → 851 |
>   | *Meu Sistema* | 2 235 → 1 769 |
>   | *Stonewall* | 1 689 → 960 |
> - **O agente de verdade:** o Claude Code headless (Sonnet), com a skill, numa partida
>   inventada com três lances lidos errado.
>   - Na 1ª versão da skill, ele passou o texto pelo `converter`, que pôs `12. {Rte1}` em
>     comentário sem alerta. Depois comentou o `c6` para o erro sumir.
>   - A skill ganhou duas regras: comentar é só para prosa, e o `converter` é para o texto
>     corrido do livro.
>   - Na 2ª: 9 turnos, 35 s, US$ 0,21. Ele trocou `Bc6` por `Bc5` e `Bh4+` por `Bb4+` (a
>     sugestão do programa era `Bf4`). Deixou em aberto o `Re1` ambíguo, dizendo por quê.
> - **Testes:** 22 novos em `test_agent_actions.py` e 14 em `test_cli.py`, com texto
>   inventado; 30 de 30 mutantes mortos. Suíte 2 736, portões verdes.
>
> O que ficou aberto:
> - ~~**O `converter` cala o lance torto de peça:** `12. Rte1` vira `12. {Rte1}`, sem alerta.
>   Num livro, o lance some do PGN sem ninguém ver.~~ (Fase 87.)
> - ~~**Sugestão ambígua:** para `Rte1`, o programa sugere `Re1` quando as duas torres chegam a
>   e1. A sugestão não é legal como está escrita, e a análise a marca de novo.~~ (Fase 88: não se
>   reproduz.)
> - ~~**O `aplicar` não registra a decisão** no registro de reconhecimento nem conta a aceitação
>   para oferecer o "Aprender", como a janela faz. Livro grande não tem esses registros.~~
>   (Fase 90.)
> - **O Codex** não foi testado: a skill serve de `AGENTS.md`, mas nenhum agente do Codex rodou.

## Fase 84 — O item da fila de revisão abre o livro dele

O CRAP do programa inteiro apontou `ReviewController.focus_record` como a pior função da
interface entre as que a pessoa usa na revisão: nota 92, com 6% de cobertura. Nenhum teste
escolhia uma linha da fila.

**Medição:** ao escrever os testes apareceu o defeito. Com `outro.pdf` aberto, escolher um item da
página 2 de `livro.pdf` mostrava a página 2 do `outro.pdf`, sem aviso.

**Decisão do dono:** abrir o livro certo, em vez de só avisar. Abrir o livro também o torna o PDF
do projeto, e o OCR já lido do outro sai da memória.

> **Feita em 2026-12-19; 2 commits de código e testes.**
>
> - **O livro certo:** o caminho do item é comparado com o do PDF aberto. Dois livros com o mesmo
>   nome em pastas diferentes não se confundem. Se o arquivo do item não existe mais, vale o nome:
>   o livro mudou de pasta.
> - **Quando não troca:** livro que sumiu só avisa e deixa aberto o que estava. Com um intervalo
>   sendo lido por OCR, avisa e espera, porque trocar de PDF cancelaria a leitura.
> - **Nota:** `focus_record` virou quatro funções; CRAP 92 → 5 no máximo, 100% de cobertura.
> - **Testes:** 16 em `test_review_focus.py`; 24 de 25 defeitos plantados reprovam, e o que sobra
>   não muda o comportamento. Suíte 2 904, portões verdes.
>
> O que ficou aberto:
> - **A coluna "Origem" mostra a última página vista, não a de onde o trecho veio.** A cada
>   reanálise, `_with_provenance` carimba todos os itens com o livro e a página abertos no momento.
>   Depois de uma reanálise com outro livro aberto, o item passa a apontar para esse outro livro, e
>   o clique vai para lá.
> - ~~**PDF corrompido** ainda fecha o que estava aberto, com aviso: é o `PdfPanel.open_pdf`.~~
>   Feito na Fase 91.

---

## Fase 85 — A coluna "Origem" mostra de que página o trecho veio

A Fase 84 deixou aberto: a cada reanálise, todos os itens da fila recebiam o livro e a página
abertos no momento.

**Medição:** no projeto real do Balogh, os 6 054 itens pendentes diziam a mesma página, e nenhum
era dela. A página certa já está no texto: o leitor de PDF escreve `{ PDF página N }` antes de cada
uma. Nos quatro livros de teste, a marca acima do trecho deu a página certa em 8 389 de 8 390
palavras no texto reconhecido e em 8 223 de 8 322 no convertido; as erradas ficam a uma ou duas
páginas.

**Decisão do dono:** texto sem marca (digitado, colado ou mandado página a página pelo painel)
mostra "texto". Não se adivinha a página.

> **Feita em 2026-12-20; 1 commit de código e testes.**
>
> - **A página** vem da marca acima do trecho (`core/record_origin.py`). Os 6 054 itens do Balogh
>   ficam em 366 páginas, todos na página da marca.
> - **O livro** fica com a página, e não com o trecho: um lance corrigido com outro PDF aberto
>   continua no livro dele. Só página nova no texto recebe o livro aberto. Com a mesma página de
>   dois livros no texto, cada uma fica com o seu: passa para a que divide mais trechos.
> - **Livro que mudou de pasta:** ao abrir no endereço novo, as páginas dele passam para lá.
> - **PDF inteiro:** ao substituir o texto, as páginas do livro antigo são esquecidas; num projeto
>   novo, o livro é conhecido desde a primeira análise.
> - **Custo:** perto de 0,2 s a mais por análise no maior projeto (74 621 trechos).
> - **Testes:** 30 de 31 defeitos plantados reprovam, e o que sobra não muda o comportamento.
>   Suíte 2 941, portões verdes.
>
> O que ficou aberto:
> - ~~**A marca não diz o livro.** Um texto com marcas aberto junto do PDF errado fica ligado a esse
>   PDF, e abrir o certo depois não corrige. O mesmo acontece com Ctrl+Z depois de substituir o
>   texto pelo de outro livro.~~ Feito na Fase 89, para o texto lido a partir dela.
> - ~~Texto com mais de 500 mil caracteres continua sem fila.~~ Feito na Fase 96.

---

## Fase 86 — A mutação noturna volta a medir direito

O workflow `Mutacao` reprovava todo dia desde 2026-12-07, a primeira execução agendada: `parser`
entre 57 e 78 %, `candidates` em 78 % a partir de 10/12. O mínimo é 80 %.

**Medição:** quatro causas, três delas da própria medição.

- **A lista de testes envelheceu.** Ela era a palavra final e não mudou desde 5/12; 19 arquivos
  de teste importavam o `parser` e estavam fora dela.
- **Bytecode do mutante anterior.** O Python confere o `.pyc` pela data em segundos e pelo tamanho.
  Dois mutantes do mesmo tamanho no mesmo segundo rodavam com o código do primeiro: o mesmo
  commit dava 95 % num dia e 100 % no outro em `notation_detect`.
- **Mutante que não muda nada:** `return False` → `return None`.
- **Regras sem teste** de verdade.

> **Feita em 2026-12-21; 2 commits de código e testes.**
>
> - **`--importers`:** o mutante que escapa da lista enfrenta também os outros testes que importam
>   o módulo, achados na hora. O relatório conta quantos morreram só ali. A lista vira atalho.
> - **`write_mutant`** apaga o bytecode do módulo a cada mutante.
> - **Booleano devolvido** só é invertido, nunca trocado por `None`.
> - **Seis testes novos:** prosa entre o lance reimpresso e a continuação (sem a regra, o resto da
>   partida virava comentário), o `)` que sobra depois de um `(` ignorado, o aviso de quem joga no
>   diagrama sem número, o lugar do aviso de roque deduzido, o prefixo de OCR mais longo e o
>   dicionário trocado no meio do trabalho.
> - **Placar:** `parser` 92,5 %, `candidates` 90 %, `tokenizer` 91,2 %, `game_splitter` e
>   `notation_detect` 95 %, `normalizer` 87,5 %, `descriptive` 82,5 %. Os sete que escapam no
>   `descriptive` não mudam resultado nenhum.
>   Fora da amostra e antes dos testes novos, 85,5 % dos 138 mutantes de `candidates` e 84,2 % de
>   120 do `parser`.
> - **A ferramenta:** 16 defeitos plantados nela, todos pegos. Suíte 2 956, portões verdes.
>
> O que ficou aberto: a amostra é de 40 mutantes por módulo e muda quando o módulo muda, então o
> placar ainda anda alguns pontos de uma versão para outra.

## Fase 87 — O lance torto de peça entra na linha, com alerta

A Fase 83 deixou aberto: o `converter` punha `12. Rte1` num comentário, sem alerta.

**Medição:** o conversor de livro só via como lance o que tinha forma válida, e `Rte1` era uma
palavra de prosa. O lance sumia do PGN, e o alerta caía no lance seguinte, que passava a ocupar a
vez dele: em `6. Rte1 b5 7. Bb3`, o alerta era do `b5`. Sozinho no fim do parágrafo, `6. Rte1 b5`
ia inteiro para o comentário.

> **Feita em 2026-12-22; 1 commit de código.**
>
> - **A forma do lance lido errado:** letra de peça e minúscula, ou coluna, e depois a fila
>   (`Rte1`, `Qte2`, `Bxx4`, `Re11`, `e44`). Com número grudado, é notação; solta, só entra na
>   linha se encostar em notação, como qualquer lance solto. Lá o analisador a marca como não
>   reconhecida, com sugestão.
> - **O que continua prosa:** peça sem minúscula (`B12`, `C2`, rótulo e seção do livro), a forma
>   no meio da frase (`The Rte1 idea`) e palavra sem fila (`Cada`).
> - **Livros:** dos 38 livros de `analise-9-local`, só um muda, o de OCR mais sujo: três lances
>   lidos errado saem do comentário (`8...Nf61.`, `13...h62.`, `gryf6`). Nenhuma prosa virou
>   lance. O `converter` na partida da Fase 83 agora diz `'Rte1' não foi reconhecido`.
> - **Testes:** 8 novos em `test_book_import.py`, 5 falhavam antes. Suíte 2 964, portões verdes.
>
> O que ficou aberto: ~~a letra trocada por outra sem dígito (`Rel` por `Re1`) continua prosa; é
> erro de glifo, e decidir ali pede o léxico.~~ Feito na Fase 98.

## Fase 88 — A sugestão com duas peças iguais

A Fase 83 deixou aberto: para `Rte1`, o programa sugeria `Re1` com as duas torres chegando a e1.

**Medição:** não se reproduz.

- **Posições aleatórias:** 3 200 posições com duas torres ou dois cavalos chegando à mesma casa,
  com o lance escrito torto (`Rte1`, `Nnf3`, `Re1l`...). Nenhuma sugestão saiu inválida como está
  escrita, e aceitar cada uma deixa o lance limpo na nova análise.
- **A torre cravada:** o SAN não pede a coluna, e o programa sugere `Rc1`, que é o certo.
- **O livro que imprime `Re1+` sem a coluna:** recusado, com `Rae1+` sugerido.
- A sugestão sai de `board.san`, que já desambigua, e o resolvedor não mudou desde a Fase 83.
  A partida inventada daquela fase não ficou guardada, então não há como refazer o caso exato.

> **Feita em 2026-12-22; 2 commits de testes, nenhum de código.**
>
> - **Quatro testes** em `test_candidates_rules.py` fixam a desambiguação. O defeito plantado (o
>   SAN sem a coluna) é pego por três; o quarto, o da cravada, não depende dela.
> - **O bloco `__main__`** voltou ao fim de quatro arquivos de teste. Classes novas tinham
>   entrado depois dele: o pytest as rodava, mas rodar o arquivo direto as deixava de fora.

---

## Fase 89 — A marca de página diz de que livro ela é

A Fase 85 deixou aberto: `{ PDF página N }` não nomeia o livro. Um texto aberto ao lado do PDF
errado ficava ligado a ele, e abrir o certo depois não corrigia. O mesmo acontecia com Ctrl+Z
depois de substituir o texto pelo de outro livro.

> **Feita em 2026-12-23; 1 commit de código e testes.**
>
> - **A marca** passa a ser `{ PDF livro.pdf - página N }`, no PDF inteiro, na leitura de intervalo
>   e na linha de comando. Só o nome do arquivo entra, sem a pasta. O número fica no fim porque é
>   por ele que o conversor sabe que a marca não é frase do livro.
> - **O livro** é o que a marca diz, com qualquer PDF aberto. O endereço é o que a página já tinha,
>   o do PDF aberto ou o de um livro visto na mesma sessão, sempre com o mesmo nome. Sem nenhum
>   deles, o item guarda só o nome, e escolhê-lo avisa que o livro não foi encontrado em vez de
>   mostrar a página de outro.
> - **O conversor** não conta mais a marca na largura da coluna nem os parênteses do nome do
>   arquivo. Sem isso, um nome comprido mudou a conversão de 2 dos 38 livros, e um nome com `(`
>   sem fechar mudou a de todos.
> - **Medição:** 38 livros (20 páginas de cada) com 9 nomes de arquivo, entre eles nomes com lances
>   e com parênteses abertos: conversão, idioma, alertas e contagem de lances iguais aos da marca
>   sem nome.
> - **Testes:** os 12 defeitos plantados reprovam. Suíte 2 981, portões verdes.
>
> O que ficou aberto:
> - Texto lido antes desta fase tem a marca sem nome e segue a regra da Fase 85. Para ele nomear o
>   livro, é preciso ler o PDF de novo.
> - Dois livros com o mesmo nome de arquivo, em pastas diferentes, não se distinguem pela marca.

---

## Fase 90 — O `aplicar` guarda o que a janela guarda

A Fase 83 deixou aberto: o `aplicar` não registrava a decisão nem contava a aceitação para
oferecer o "Aprender".

**Medição:** na janela real, sem tela, cada gesto num alerta `Bh5`:

- **Aceitar** soma 1 no contador `Bh5→Bb5`, e a terceira aceitação pergunta se grava no
  dicionário. O registro de reconhecimento não guarda nada: a nova análise vem antes, e o
  token já mudou de grafia.
- **Comentar** não guarda nada além do texto.
- **Ignorar** marca o registro do token como ignorado e põe o token na lista do projeto.

O `aplicar` só fazia a lista de ignorados. Um livro tratado por um agente nunca chegava à
terceira aceitação, e a fila de revisão continuava mostrando o token ignorado como pendente.

> **Feita em 2026-12-23; 1 commit de código e testes.**
>
> - **Aceitar** conta no projeto, como a janela: só a leitura corrigida, não o lance que faltava
>   inserido. Na terceira vez, a saída avisa, e o `--json` traz `aprender_sugeridos` (texto,
>   lance, vezes). Nada entra no dicionário sem uma ação `aprender` (decisão do dono). Se a
>   mesma lista já pede para aprender a correção, não avisa.
> - **Ignorar** marca o registro do token, pelo trecho e pela grafia; o de mesma grafia em
>   outro lugar fica como estava. A janela, ao abrir o projeto, leva a decisão para a análise
>   nova.
> - **Texto** (`.txt`, `.pgn`) não tem projeto onde contar, e a saída não avisa nada.
> - **Ponta a ponta:** três rodadas do `aplicar` de verdade, cada uma aceitando um `Qz7` de
>   outra partida: o contador vai a 1, 2 e 3, e só a terceira avisa. A janela abre o último
>   projeto com o contador em 3 e o `Zz9` ignorado na fila.
> - **Testes:** 10 em `test_agent_actions.py` e 5 em `test_cli.py`. Dos 9 defeitos plantados,
>   8 reprovam; o que sobra troca o lance pelo texto escrito, que são iguais sempre que a
>   aceitação conta. Suíte 2 996, portões verdes.
> - **README e skill** dizem o que o `aplicar` guarda e o que fazer com o aviso.
>
> O que ficou aberto: ~~o aviso pede `aprender` num alerta com o mesmo trecho. Se a terceira
> aceitação foi a última ocorrência no texto, não sobra alerta para pedir, e a correção só
> entra no dicionário pela janela.~~ Feito na Fase 93.

---

## Fase 91 — O PDF que não abre não fecha o livro aberto

A Fase 84 deixou aberto: escolher um PDF corrompido fechava o que estava aberto, "com aviso".

**Medição:** o livro fechava, e com ele iam o OCR já lido e a leitura em andamento. O aviso quase
nunca aparecia:

- **Abrir o PDF do livro...** jogava fora a mensagem do `open_pdf`: o livro sumia sem explicação.
- **Abrir projeto:** "Projeto aberto" vinha depois e cobria o aviso. O de PDF alterado desde o
  último salvamento sumia do mesmo jeito.
- **PDF inteiro:** o resumo do resultado cobria o aviso.

> **Feita em 2026-12-24; 1 commit de código e testes.**
>
> - **O livro aberto fica:** o arquivo novo é provado num leitor à parte antes de entrar no da
>   tela. Se não abre, página, intervalo, OCR lido e leitura em andamento ficam como estavam.
> - **Quando fecha mesmo assim:** ao trocar de projeto e ao receber o resultado do PDF inteiro. Ali
>   o livro aberto é de outro trabalho.
> - **O aviso aparece** nos três caminhos.
> - **Custo da prova:** nos 25 maiores PDFs da máquina (até 279 MB), no máximo 0,13 s.
> - **Testes:** 7 novos e 2 reforçados; os 11 defeitos plantados reprovam. Suíte 3 003, portões
>   verdes.
>
> O que ficou aberto:
> - ~~Projeto cujo PDF sumiu do disco abre sem dizer nada: o painel só não aparece.~~ Fase 92.
> - ~~Ao recuperar uma sessão, "Sessão recuperada" ainda cobre o aviso do PDF.~~ Fase 92.

---

## Fase 92 — Mexer num padrão de cabeçalho já gravado

A Fase 82 deixou aberto: sem um exemplo selecionado, só dava para substituir todos os padrões do
projeto. A Fase 91 deixou dois avisos de PDF que a pessoa não via.

> **Feita em 2026-12-24; 3 commits de código e testes.**
>
> - **Avisos do PDF:** projeto cujo PDF sumiu do disco diz o caminho que procurou; ao recuperar
>   uma sessão, o aviso do PDF vem junto de "Sessão recuperada".
> - **Padrão com erro que sumia:** somar um padrão novo regravava só os que davam para ler. O
>   ilegível saía do projeto sem aviso; agora fica, para ser corrigido.
> - **Estrutura > Padrões de cabeçalho do projeto...** (`ui/saved_patterns_dialog.py`): a lista
>   dos gravados, as linhas e o nome do escolhido, apagar, subir e descer (o primeiro que lê um
>   bloco fica com ele), e a prévia no livro inteiro com todos.
>   - O padrão com erro aparece com o motivo e não impede de mexer nos outros. Erro que a pessoa
>     acabou de escrever bloqueia a gravação.
>   - Gravar muda só o projeto, não o texto.
> - **Testes:** 16 em `test_saved_patterns_dialog.py`, 2 em `test_header_pattern_ui.py`, 1 em
>   `test_pdf_panel.py`, 1 em `test_recovery.py` e 2 reforçados. Suíte 3 023. Os 18 defeitos plantados reprovam. Portões verdes.
>
> O que ficou aberto: a janela não desfaz com Ctrl+Z depois de gravar; antes disso, Cancelar
> descarta tudo.

---

## Fase 93 — O `aprender` sem alerta

A Fase 90 deixou aberto: se a terceira aceitação levou a última ocorrência, o `aplicar` não
tinha alerta para o `aprender`.

**Medição:** três rodadas do `aplicar` de verdade num livro com um `Qz7` por partida. A terceira
avisava "já foi aceito 3 vezes" e não deixava nenhum alerta `Qz7`, e o `aprender` só aceitava o
`id` de um alerta. A janela não precisa de alerta: oferece o par direto, na terceira aceitação.

**Decisão do dono:** o `aprender` sem `id`, com `texto` e `lance`, só para correção já aceita.

> **Feita em 2026-12-24; 1 commit de código e testes.**
>
> - **Sem alerta:** `{"acao": "aprender", "texto": "Qz7", "lance": "Qd7"}` vale se o par já foi
>   aceito no projeto ou antes, na mesma lista. Par nunca aceito é recusado, com o motivo.
>   Aceitar e ignorar sem `id` continuam recusados.
> - **O aviso** da terceira aceitação mostra a ação pronta, em JSON.
> - **Ponta a ponta:** as três rodadas, depois o `aprender` pelo texto; um `Qz7` novo no mesmo
>   projeto passa a ser correção automática, e não erro.
> - **Testes:** 9 em `test_agent_actions.py`, 2 em `test_cli.py` e 1 reforçado; os 11 defeitos
>   plantados reprovam. Suíte 3 034, portões verdes.
>
> O que ficou aberto:
> - ~~**A regra aprendida não vale quando os idiomas diferem.**~~ Feito na Fase 94, refeito na Fase 95. Ela gravava o idioma do dicionário
>   do projeto, e a análise só aplicava as regras do idioma da notação. Num projeto `en` com
>   dicionário `pt`, o `Qz7 -> Qd7` aprendido não corrige o `Qz7` seguinte, na janela e na
>   linha de comando. Dos 43 projetos da máquina, 12 têm os dois idiomas diferentes; nenhum
>   tem regra aprendida ainda.

---

## Fase 94 — A regra aprendida vale em qualquer notação

> **Desfeita na Fase 95.** O dono escolheu o outro caminho: a regra vale no idioma da linha em
> que o lance foi lido, e não em toda notação. O código e os testes desta fase saíram no commit
> que abre a Fase 95.

A Fase 93 deixou aberto: num projeto com notação `en` e dicionário `pt`, a correção aprendida era
gravada e nunca aplicada.

**Medição:** a preferência "Dicionário OCR" decidia em que idioma a regra era gravada e quantos
trechos a coluna "Alcance" contava, mas a análise nunca a consultava: filtrava pelo idioma da
notação. Dos 191 projetos que abrem nesta máquina (quase todos de teste), 160 têm os dois idiomas
diferentes, e 148 deles têm o par que o `converter` gravava. Nenhum tem regra aprendida, e não há
"meu dicionário" gravado: nada a migrar.

**Regra adotada:** o idioma do dicionário escolhe as regras, e elas valem no texto todo, também na
linha principal lida noutro idioma. É o que a preferência já dizia.

> **Feita em 2026-12-24; 1 commit de código e testes.**
>
> - **`DictionaryService.for_analysis`** entrega à análise as regras do idioma do dicionário, sem
>   filtro de notação. O filtro vem antes de juntar as camadas: regra de outro idioma não tira do
>   lugar a de "meu dicionário".
> - **Preferências:** qualquer OK, até o de trocar o tema, devolvia o dicionário do livro aberto ao
>   idioma da preferência. Agora só muda quando é ele que muda; aí o texto é reanalisado e o
>   projeto guarda a escolha.
> - **`converter --projeto`** grava o idioma do dicionário das preferências, como a janela.
> - **Janela do dicionário:** regra de outro idioma mostra "só em de" no lugar do alcance, e não
>   risca mais a de baixo.
> - **Ponta a ponta:** `aceitar` e `aprender` um `Qz7` numa partida; o da partida seguinte vira
>   correção automática, 4 erros -> 0. No master, o mesmo projeto fica com 2 erros.
> - **Testes:** 12 novos; os 12 defeitos plantados reprovam. Suíte 3 046, portões verdes.
>
> O que ficou aberto:
> - Regra gravada num idioma, em projeto cujo dicionário está noutro, só vale depois de trocar o
>   idioma do dicionário. Antes valia se fosse o da notação.
> - ~~Na mesma camada, gravar uma regra troca a de mesmo texto e escopo, ainda que seja de outro
>   idioma.~~ Feito na Fase 95: o idioma entrou na chave da regra.
> - Depois de abrir um projeto, o idioma do dicionário só muda mudando a preferência.

---

## Fase 95 — A regra aprendida vale no idioma da linha

A Fase 93 deixou aberto, e a Fase 94 corrigiu pelo caminho oposto: a regra aprendida era gravada
no idioma da opção "Dicionário OCR", e a análise só aplica a regra do idioma em que está lendo.

**Medição:** dos 43 projetos da pasta de trabalho e de `Documents\Live PGN`, 14 perdiam a regra:
9 com o texto em `en` e a opção em `pt`, e 5 mistos, com o texto em português e a partida em
inglês (o fluxo das partidas Smyslov). Num projeto misto a linha principal e as variantes são
lidas em idiomas diferentes, e nenhum idioma único serve. No protótipo, `Bz5 -> Bb5` só corrigia
a partida quando gravada em `en`, e `Cz6 -> Nf6` só corrigia a variante quando gravada em `pt`.
Nenhum projeto da máquina tem regra aprendida, e não há "meu dicionário" gravado: nada a migrar.

**Decisão do dono:** a regra aprendida de um alerta vale no idioma da linha em que o lance foi
lido. A regra digitada no diálogo, e a aprendida pelo texto sem alerta, valem nos idiomas do
projeto (o do texto e o da linha principal). A opção "Dicionário OCR" perde a função e sai.

> **Feita em 2026-12-24; 6 commits: 1 desfaz a Fase 94, 4 de código e testes, 1 de roadmap.**
>
> - **Desfaz a Fase 94:** reverte `d8bc911`; o código volta ao da Fase 93.
> - **A chave da regra** passa a ser escopo, padrão e idioma: `Rc7 -> Kc7` em português e
>   `Rc7 -> Rc8` em inglês são duas regras, e gravar uma não apaga a outra.
> - **O alerta guarda o idioma** em que a análise lia o trecho (`Issue.locale`). A janela (o
>   "Aprender" do painel e a oferta da terceira aceitação) e o `aplicar` gravam a regra nele.
> - **Promover para o meu dicionário** mantém o idioma da regra; antes ela ganhava o do serviço.
> - **Regra sem alerta** (digitada no diálogo, ou o `aprender` pelo texto) vale nos idiomas do
>   projeto. `DictionaryService` deixa de guardar idioma: quem aprende diz onde a regra vale. A
>   opção sai das preferências e do `meta.json`; o arquivo antigo que ainda a traz abre sem
>   aviso. O diálogo ganha a coluna **Idioma** e sai da catraca de tipos.
> - **Ponta a ponta:** numa cópia de `partida-28.plez` com um `Bz5` plantado na partida inglesa,
>   o `aprender` pelo texto grava `pt` e `en`, e o `Bz5` vira correção automática. O original
>   não foi tocado.
> - **Testes:** 19 novos; os 20 defeitos plantados reprovam. Suíte 3 050, portões verdes.
>
> O que ficou aberto:
> - A regra gravada com o idioma da opção antiga continua nesse idioma. Nenhum projeto da máquina
>   tem uma, então não houve migração.
> - O diálogo conta o alcance normalizando o texto no idioma do texto, também nos lances da
>   linha principal.

---

## Fase 96 — A fila de revisão no livro grande

A Fase 85 deixou aberto: texto com mais de 500 mil caracteres não tem fila de revisão.

**Medição:**

- **Não é raro:** 112 dos 191 projetos que abrem nesta máquina passam do limite.
- **As decisões sumiam:** ao passar do limite, a lista era esvaziada sem aviso, e o salvamento
  seguinte as apagava do arquivo.
- **O caro é o que ninguém revisa:** num livro de 6,9 milhões de caracteres são 827 907 registros,
  e só 1 239 pedem revisão. Fazê-los leva 21 s, e gravá-los, 62 s.
- **Defeito à parte, em qualquer livro:** "Virar comentário" e "Aceitar idênticos" regravavam as
  posições de antes da edição. O segundo gesto estragava o texto: `2. d4 Bx99` virava
  `2. d{4 Bx}99`. Nenhum teste passava por esses botões.

> **Feita em 2026-12-24; 2 commits de código e testes.**
>
> - **Os botões da fila** só editam o texto, e a fila fica com o que a análise da edição devolve.
>   Item cujo trecho não está mais no lugar não é aplicado; a mensagem pede para escolher de novo.
> - **Livro grande** (`core/suspects.py`): a fila tem só os trechos não reconhecidos e as marcas de
>   página. Eles saem de cada partida na análise em segundo plano, junto do resumo dela; editar uma
>   partida não relê as outras. Até o livro ser lido, a fila diz "lendo o livro...".
> - **As decisões** passam do inventário completo para o parcial e de volta, quando o texto cresce
>   ou encolhe além do limite. A de um lance reconhecido anda com o suspeito vizinho; a de trecho
>   que saiu do texto é avisada.
> - **Livro real** (*Meu Sistema*, 720 mil caracteres): 6 483 itens em 272 páginas, iguais aos do
>   inventário completo; a fila fica pronta em 10 s, com a tela livre. Projeto de 293 para 655 KB.
> - **Custo na tela:** 0,3 s por análise nesse livro. A tabela da fila era montada duas vezes por
>   análise, e agora só troca as linhas que mudaram, em livro de qualquer tamanho.
> - **Testes:** 27 novos; dos 19 defeitos plantados, 18 reprovam, e o que sobra não muda o
>   resultado. Suíte 3 073, portões verdes.
>
> O que ficou aberto:
> - Abaixo do limite continua o inventário completo: perto de 500 mil caracteres, refazê-lo leva
>   uns 2 s a cada análise.
> - Na fila de um livro grande, os filtros não mostram o que o programa aceitou sozinho.

---

## Fase 97 — O lance deduzido pela continuação

A Fase 42 deixou aberto: no editor, o lance lido pela continuação sai verde ("corrigido"), não
amarelo, e a exportação do livro não avisa de lance duvidoso nenhum.

**Medição** (os 192 projetos que abrem nesta máquina):

- **1 037 lances deduzidos**, em 149 projetos, contra 66 corrigidos abaixo do limiar. Todos
  saíam verdes, como uma correção certa de OCR.
- **A dedução troca o lance:** o livro diz `c3`, a partida leva `f5`; diz `Rh8`, leva `Rf3`. É o
  lance da mesma peça que deixa os dois seguintes legais (`parser._apply_contextual_reading`).
- **A exportação de uma partida já perguntava** por eles (`read_with_doubt`, Fase 42). A do
  livro, na janela e no `exportar` da linha de comando, os levava ao arquivo calada.

**Decisão do dono:** amarelo, a cor de "por conferir"; e a exportação do livro avisa, sem
impedir.

> **Feita em 2026-12-25; 2 commits de código e testes.**
>
> - **A cor** (`move_kind`, em `core/move_reading`) sai de `read_with_doubt`. O realce do editor
>   e a árvore tinham cada um a sua cópia da regra, e agora usam a mesma.
> - **A exportação do livro:** `BookExportReport.doubtful` nomeia, por partida, cada lance como
>   `texto -> SAN`. Não entra em `ok`: o arquivo sai igual, e a janela pergunta "Salvar assim
>   mesmo?" no livro num arquivo e numa partida por arquivo. O `exportar` diz o mesmo no resumo,
>   em todo formato, e o `--json` traz `leituras_por_conferir`. README e skill do agente
>   atualizados.
> - **Ponta a ponta:** o `exportar` de *Meu Sistema* avisa de 4 lances em 3 partidas
>   (`f5 -> b5`, `Rbd8 -> Rb5`, `g5 -> h5`, `a4 -> b4`); o HTML também. O projeto não foi tocado.
> - **Testes:** 11 novos; os 13 defeitos plantados reprovam. Suíte 3 088, portões verdes.
>
> O que ficou aberto:
> - ~~O alerta do lance deduzido continua `info` (`AUTO_CORRECTED`), e a fila de revisão o trata
>   como aceito sozinho: o amarelo está no editor e na árvore, não na contagem de pendentes.~~
>   Feito na Fase 99.
> - ~~O payload estrutural (`.json`) segue marcando só `needs_review`.~~ Feito na Fase 99.

---

## Fase 98 — A fila lida como letra

A Fase 87 deixou aberto: `Rel` por `Re1` não tem dígito, então virava palavra de prosa.

**Medição** (os trechos lidos dos 38 livros de `analise-9-local`):

- **O erro mais comum é outro:** o `5` lido como `S` (`26.RfS`, `33.BxeS`), num livro só, o
  *Chess Tactics 4*, de camada de texto suja. O `1` lido como `l` ou `I` aparece menos.
- **O lance sumia nos dois lugares**, no editor e no `converter`, sem alerta: `3. BbS a6` virava
  `3. {BbS} a6`, e o `a6` passava a ocupar a vez do bispo.
- **Nos 119 projetos distintos desta máquina não há nenhum**: a correção não muda o que já está
  gravado, só o próximo livro com esse OCR.

> **Feita em 2026-12-25; 1 commit de código e testes.**
>
> - **As formas que nenhuma palavra tem** (`eS`, `RfS+`, `RedI`, `Rxel`, `gxfl=Q`) são lance lido
>   errado (`MISREAD_RANK_RE`, em `core/candidates`). A leitura entra se for legal, com o aviso de
>   OCR corrigido; se não for, o lance fica na linha com alerta.
> - **`Rel` também tem forma de palavra** (`Tal`, `Del`, `Bel`). Só é lance logo depois do número,
>   ou entre lances; e, no editor, só se `Re1` for legal ali. Senão continua prosa, sem alerta.
> - **Livros:** só o *Chess Tactics 4* muda. Sete lances que sumiam agora têm alerta; nenhum foi
>   corrigido sozinho, porque essas linhas partem de diagrama e o tabuleiro não as acompanha.
>   Nos outros 37, nada muda: nenhuma prosa virou lance.
> - **Testes:** 15 novos; os 18 defeitos plantados reprovam. Suíte 3 103, portões verdes.
>
> O que ficou aberto:
> - `Rel` seguido de prosa (`24.Re3 Rel and Black...`) continua no comentário, sem alerta.
> - Outras trocas de fila (`Bti+`, `Nxfi`, `QxhB`) continuam prosa: são raras e ambíguas.

---

## Fase 99 — O lance lido sem certeza na fila de revisão

A Fase 97 deixou aberto: o lance deduzido fica amarelo no editor, mas a fila de revisão o conta
como aceito sozinho, o alerta dele é nota e o `.json` estrutural não o marca.

**Medição** (os projetos que abrem nesta máquina):

- **A fila não sabia do parser:** ela nasce dos tokens do texto. Todo token com forma de SAN
  nascia aceito, até o que o parser leu sem certeza; só o token não reconhecido ficava pendente.
- **Nos projetos pequenos** (inventário completo) eram 74 lances assim, em 37 projetos, contra
  117 077 pendências que já existiam.
- **Nos livros grandes** a fila só tem os tokens não reconhecidos: os ~960 lances restantes dos
  1 037 deduzidos nem apareciam.

**Decisão do dono:** o lance entra pendente, com tipo próprio para filtrar; "Aceitar" grava a
leitura do programa no texto, como no painel de alertas; o alerta vira aviso; e o `.json`
estrutural marca todo lance lido sem certeza.

> **Feita em 2026-12-25; 3 commits de código e testes.**
>
> - **A fila** (`core/recognition_record`): o token SAN de um lance de `read_with_doubt` vira
>   `MOVE_DOUBT`, pendente, de confiança baixa, com a leitura como proposta e a regra
>   `leitura-incerta`. Vem do resumo de cada partida (`parse_worker.doubtful_in`), e no livro
>   grande é suspeito, com a mesma identidade que o inventário completo dá. Projeto gravado antes
>   passa a pedir revisão do lance na primeira análise.
> - **O alerta** (`parser.is_inferred`): o conserto e o desempate pela continuação dão
>   `AUTO_CORRECTED` como aviso; a correção lida do que está escrito continua nota. O `verificar`
>   conta o aviso e só sai com 1 em erro, como antes.
> - **O `.json` estrutural** traz `"uncertain_reading": true` em todo lance lido sem certeza,
>   também nas variantes. README atualizado.
> - **Ponta a ponta** (lendo os projetos, sem gravar): no *Meu Sistema*, livro grande, entram 3
>   lances (`f5 -> b5`, `Rbd8 -> Rb5`, `a4 -> b4`); o quarto, `g5 -> h5`, já estava pendente como
>   token não reconhecido. No *Stonewall* entram 5, e os outros 10 já estavam pendentes; no
>   *Hansen*, livro pequeno, entram 2. Todo lance lido sem certeza fica pendente na fila.
> - **Testes:** 11 novos; 4 antigos passam a esperar o aviso; os 21 defeitos plantados reprovam.
>   Suíte 3 124, portões verdes.
>
> O que ficou aberto:
> - ~~O lance lido sem certeza cujo token não tem forma de SAN (descritiva, `Bg5!`) já ficava
>   pendente, mas a proposta dele continua o texto do livro, e não a leitura do programa.~~
>   Feito na Fase 102.
> - O item `MOVE_DOUBT` some da fila quando a leitura passa a ter certeza (por exemplo, depois
>   de editar o lance seguinte); uma decisão de "Rejeitar" sobre ele fica órfã, com aviso.

---

## Fase 100 — O xeque com avaliação e a fila por extenso

**Medição:** os lances recusados em 48 projetos distintos (até 700 mil caracteres de cada),
agrupados pela forma. Quase todos têm forma certa e não jogam na posição, por diagrama ou linha
perdida. Duas formas eram erro de leitura do programa:

- **`Rd8++-`** (xeque e `+-`, "brancas ganham"): o `++` virava `#` antes, e o lance chegava como
  `Rd8#-`, recusado. São 34 nos textos medidos, em *100 Finais*, Yusupov e *Mastering Minor
  Piece Endgames*.
- **`a 7ª (2ª) ou a 8ª (1ª) linha`**: o `ª` vira `a`, e `7a` passava por lance mal lido.
- **À parte, no conversor:** `Qh5++ Kf7` saía `Qh5+ {+ Kf7}`, e o lance seguinte se perdia.

> **Feita em 2026-12-25; 2 commits de código e testes.**
>
> - **`++` seguido de `-`** não é mais mate: o lance fica com o xeque, e o `+-` é a avaliação. O
>   conversor lê o `++` sozinho inteiro.
> - **O ordinal** (`7ª`, `1º`, `2as`, `7th`) é número, não candidato a lance (`looks_like_move`).
> - **Projetos:** 23 recusas a menos (12 no *100 Finais*, 10 no Yusupov, 1 no *Mastering*) e
>   nenhuma nova. Nos trechos dos 38 livros, a conversão não muda.
> - **Testes:** 6 novos; os 11 defeitos plantados reprovam. Suíte 3 109, portões verdes.

---

## Fase 101 — De que lance a variante sai

A Fase 100 deixou a pergunta: por que tantos lances bem escritos não jogam na posição?

**Medição:** para cada primeira recusa em 48 projetos (até 350 mil caracteres de cada),
procurou-se outra posição da mesma partida onde o lance e os seguintes jogassem. A maior parte
não joga em lugar nenhum (diagrama ou linha que faltam). Mas umas 220 variantes jogavam inteiras
de outro lance: o programa as prendia no lugar errado, por dois defeitos da pontuação.

- **O deslocamento esquecido:** a partida de diagrama conta do lance 1, o livro imprime `62...`,
  e os dois eram comparados sem desconto.
- **O número valia demais:** cada número torto custava de 50 a 70 pontos e cada lance que joga
  valia 10; numeração errada no meio da partida premiava a posição que jogava menos.

**Gabarito:** o PGN original de um curso em nove volumes, com os parênteses certos. A âncora do
parser foi comparada com a do python-chess em 3 234 variantes, também com os números estragados
de propósito.

| Variantes no lance errado | antes | depois |
|---|---|---|
| números certos | 0 | 0 |
| partida de diagrama, números deslocados | 2 721 | 0 |
| numeração que erra do meio em diante (1 767) | 1 151 | 183 |

> **Feita em 2026-12-25; 2 commits de código e testes.**
>
> - **A regra** (`_score_variant_candidate`): o número impresso é comparado com o deslocamento da
>   partida; só o primeiro número da linha conta, mesmo depois de um lance; e cada lance que joga
>   vale 45 (`LEGAL_MOVE_SCORE`).
> - **Projetos:** de 16 405 lances recusados para 15 387, e 939 lidos a mais. O *Stonewall* perde
>   304, o *Meu Sistema* 177, o *100 Finais* 104, o *Mastering* 62, o *Hansen* 15 e o Yusupov
>   352. Há 366 recusas novas: variantes que mudaram de lugar e param noutro lance.
> - **Tempo:** o mesmo, em CPU, nos três livros maiores.
> - **Testes:** 9 novos; os 12 defeitos plantados reprovam.
>
> O que ficou aberto:
> - A variante escrita logo depois de outra, mas que é alternativa a um lance **de dentro** dela
>   (`( 28...b5 29.a4 a6 30.Ng3? ) ( 30.axb5 ...`): a âncora só procura na linha de fora.
> - O *Yusupov* traduzido chegou ao programa sem metade dos `)` (34 625 `(` e 18 262 `)`): o
>   defeito é do arquivo, e o original em russo os tem.

---

## Fase 102 — A descritiva aceita continua descritiva

A Fase 99 deixou aberto: o lance lido sem certeza cujo token não tem forma de SAN ficava
pendente como "token não reconhecido", e a proposta era o próprio texto do livro.

**Medição:** nos projetos pequenos da máquina, 15 lances em descritiva lidos sem certeza, em 11
partidas do Smyslov (`P4C` lido `g5`, `CXP` lido `Nxc7`). "Aceitar" na fila gravava `P4C` de
novo; o "Aceitar" do painel de alertas gravava `g5` no meio do comentário em português. Um
protótipo que escreve o lance em descritiva sem ambiguidade acertou 14 dos 15.

**Decisões do dono:** "Aceitar" grava descritiva clara no idioma da linha (`P4C` -> `P4CR`); o
item vira `MOVE_DOUBT`, como o SAN da Fase 99; e o painel de alertas muda também, em todo lance
lido de descritiva.

> **Feita em 2026-12-25; 2 commits de código e testes.**
>
> - **A escrita** (`write_descriptive`): o lance em descritiva no idioma do token, com o menor
>   qualificador que só ele satisfaz: a ala (`P4CR`, `CD2D`, `QN-Q2`), a coluna da vítima
>   (`CXPB`), a casa da vítima (`BXC4B`, `BxN/N7`) ou a casa de saída (`T1T-2T`, `R/R1-R2`). A
>   própria leitura é o juiz: a escrita só vale se for lida como aquele lance, e só ele, sem
>   preferência de recaptura nem de ala. O `!` e o `+` do livro ficam, e o `x` tem a caixa do livro.
> - **O alerta:** o parser guarda a escrita em cada leitura de descritiva. O que a descritiva já
>   diz com certeza fica como está; aceitar só registra a decisão, sem contar para o "aprender"
>   (`P4C -> g5` como regra só valeria naquela posição). Janela, `verificar --json`
>   (`sugestoes[].texto`) e `aplicar` gravam igual.
> - **A fila:** o token lido sem certeza que o tokenizador deixa como candidato vira
>   `MOVE_DOUBT`, com a escrita como proposta, também no livro grande. Uma decisão gravada sobre
>   o item antigo fica órfã, com aviso.
> - **Ponta a ponta** (lendo os projetos, sem gravar): nos projetos pequenos, os 15 lances em
>   descritiva entram com a escrita (`P4C -> P4CR`, `BXC -> BXC6C`, `P3T+ -> P3TR+`), e nenhum
>   item `MOVE_DOUBT` propõe mais o texto do livro. Nas partidas Smyslov, os 171 lances lidos de
>   descritiva ganham escrita. Nos livros grandes, todo `MOVE_DOUBT` propõe a leitura: 4 no
>   *Meu Sistema*, 21 no *Stonewall*.
> - **Testes:** 25 novos, entre eles uma varredura de partidas aleatórias nos três idiomas em
>   que toda escrita volta a ser lida como o lance e só ele; os 24 defeitos plantados reprovam.
>   Suíte 3 151, portões verdes.
>
> O que ficou aberto:
> - No *Stonewall*, tokens soltos como `B2` e `C3` já eram lidos como descritiva sem certeza
>   (bispo para a segunda fila); a proposta deles agora é descritiva (`B2D`), num livro em SAN.
> - O `PXP` que só o en passant separa (`dxc5` e `dxc6` tomam o mesmo peão) não tem escrita: o
>   "Aceitar" grava o SAN.
> - A fila não mostra a proposta numa coluna; ela aparece só no texto, ao aceitar.

---

## Fase 103 — A variante que sai de dentro da anterior

> **Concluída em 2026-12-25**, no branch `fase-103` (2 commits). A 102 é de outra sessão.

**Objetivo:** o livro escreve lado a lado duas variantes em que a segunda é alternativa a um lance
**de dentro** da primeira: `( 28...b5 29.a4 a6 30.Ng3? ) ( 30.axb5 axb5 )`. A âncora só era
procurada na linha de fora, que não tem a posição do 30: a segunda variante ia para o lance errado
e os lances dela eram recusados.

**O que mudou:**

- **Âncora:** quando a linha de fora não joga a variante inteira com o número certo, a busca
  continua dentro das variantes fechadas desde o último lance. A de dentro ganha se joga mais
  lances, ou se joga os mesmos e é a única com o número certo. Um lance só com o número errado é
  coincidência e não conta. O número só decide sozinho se a variante de dentro também abre com o
  número certo.
- **Edição:** promover uma variante dessas partia o parêntese ao meio (o texto dela está fora da
  linha de que sai). Agora o programa recusa e diz o que fazer: *Reancorar a variante* no lance
  dono, que antes respondia "já está neste lance", leva o texto para dentro.

**Medição (48 projetos):** 15 387 → 15 008 recusas. Sumiram 392 e surgiram 13; 355 lances a mais
são lidos e 236 mudaram de posição sem deixar de ser lidos. Por livro, sumiram: *Meu Sistema* 167,
*100 Finais* 92, Hansen 65, *Stonewall* 49, Yusupov 17, partida-44 2.

**Gabarito (PGN original do Yusupov):** nenhuma variante sai do lugar com a numeração certa ou só
deslocada. Com a numeração estragada de propósito no meio, 183 → 192 de 1 767 no lance errado: é o
preço da busca nova. Sem a conferência do número da variante de dentro seriam 218.

**Limite:** não conferido por uma pessoa no programa aberto.

---

## Fase 104 — O roque sem os traços

> **Concluída em 2026-12-26**, no branch `fase-104` (1 commit).

**Objetivo:** o tradutor automático come os traços do roque: `8. OO`, `14. OOO`, `OO-O+`. O programa
não lia nenhum dos três, e a partida seguia sem o roque.

**O que mudou:** o normalizador troca `OO` por `O-O` e `OOO`, `OO-O` e `O-OO` por `O-O-O`, só em
maiúscula, solto e fora de comentário. `Oo` e `oO` ficam como estão: nas partidas do Smyslov são
casas de diagrama em fonte de xadrez.

**Medição (48 projetos):** 15 008 → 14 797 recusas e 266 lances a mais lidos, todos no Yusupov: é o
único livro com essa forma. No Yusupov inteiro, 90 006 → 84 227 recusas, e os lances na posição em
que o PGN original os joga vão de 37 848 para 44 946 (de 223 833).

**Limites:** o resto das recusas desse arquivo vem do `)`, das chaves e do lado a jogar da FEN que o
tradutor também estragou. Não conferido por uma pessoa no programa aberto.

---

## Fase 105 — A fila de revisão segue a leitura

O estado do item na fila saía da forma do token, e não do que o parser fez com ele. O tokenizador só
dá por lance o que tem espaço antes: o `e4` de `1.e4` nascia pendente, e o de `1. e4`, aceito.

**Medição** (46 projetos, um exemplar de cada livro):

- **25 279 itens pendentes como token não reconhecido.** Uns 17 500 (69%) são lances que o parser
  leu com certeza, e outros 4 700 são citações que ele deixa no comentário de propósito.
- **1 939 lances recusados nasciam aceitos**, por serem SAN bem escrito.
- **4 lances lidos sem certeza** não entravam: colado no número, o token leva o `!` junto
  (`3.Bc4!`), e o trecho dele não batia com o do lance.

**Decisões do dono:** a fila segue a leitura; das recusas de uma linha, só a primeira fica pendente.

> **Feita em 2026-12-26; 1 commit de código e testes.**
>
> - **O estado** vem do que cada partida deixa por conferir (`parse_worker.readings_in`): o lance
>   recusado e o lido sem certeza ficam pendentes; o recusado em cascata ganha o estado novo
>   `waiting`; o resto nasce aceito. Vale igual no livro grande.
> - **O `!` colado** fica no texto ao aceitar: `3.Bc4!` vira `3.Bb5!`.
> - **Projeto já gravado:** o pendente automático antigo não é mais levado para a análise nova. A
>   decisão de uma pessoa é, mesmo sem hora gravada, e também quando o lance passa a ser lido com
>   certeza num livro grande (antes ficava órfã).
> - **Ponta a ponta** (lendo os projetos, sem gravar): 25 313 pendentes viram 1 908, sendo 1 870
>   recusas e 38 leituras sem certeza, mais 3 275 em `waiting`. Cada recusa e cada dúvida do
>   parser tem um item, e o livro grande e o pequeno dão a mesma fila.
> - **Testes:** 14 novos (8 deles rodam no livro pequeno e no grande); 5 antigos passam a esperar só a primeira recusa; os 24 defeitos
>   plantados reprovam. Suíte 3 204, portões verdes.
>
> O que ficou aberto:
> - A tela da fila ainda mostra os nomes internos (`MOVE_DOUBT`, `low`, `pending`, `waiting`) e
>   não tem coluna para a proposta.
> - Dois testes de `test_record_origin.py` falham quando rodam depois de certos arquivos, também
>   na versão anterior a esta fase. Na ordem do CI passam.

---

## Fase 106 — A variante de baixo do diagrama

**Objetivo:** fechar o que a Fase 76 deixou aberto: as variantes de lances anteriores ao
diagrama, penduradas na partida dele. Nos quatro livros de teste convertidos de novo, elas
eram a maior família clara das recusas que restavam (cerca de 54 primeiras recusas no
*Stonewall*).

> **Feita em 2026-12-26; 1 commit de código.**
>
> - **A causa:** o diagrama que os lances não confirmam corta a partida em duas. A linha que
>   leva a ele acaba logo abaixo, e a variante seguinte (`( 18...axb4 19.axb4 Qe7 )`) volta a
>   um lance de cima, que o bloco do diagrama não tem.
> - **A correção:** novo `core/diagram_return.py`, depois da junção dos diagramas. A variante
>   de fora cujo primeiro lance foi recusado vai para o fim do bloco de cima mais perto em que
>   ela joga inteira, com dois lances ou mais, saindo do número e da vez impressos. Não passa
>   por cima do começo de outra partida; sem essa prova, fica onde estava.
> - **O limite de quatro blocos:** sem ele, quatro variantes do *Stonewall* iam parar de 22 a
>   99 diagramas atrás, por coincidência (`( 1.f4 e5 )` joga em toda partida que começa do
>   lance 1). Das 51 que voltam, 40 voltam um bloco, 7 dois, 2 três e 2 quatro.
> - **Livros:** recusas de 4 586 para 4 450 e 247 lances válidos a mais. *Stonewall* 1 431 →
>   1 302, *Meu Sistema* 1 913 → 1 907, *100 Finais* 971 → 970, Hansen igual. As palavras do
>   texto são as mesmas, e o python-chess não acha erro nos quatro PGNs.
> - **Custo:** a conversão do *Stonewall* passa de cerca de 7 s para 15 s, porque cada bloco é
>   relido. Texto sem diagrama de PDF não paga nada.
> - **Testes:** 20 novos em `test_diagram_return.py`; 11 defeitos plantados, todos pegos.
>
> O que ficou aberto:
> - Só vale na conversão. Projeto já convertido precisa ser convertido de novo a partir do
>   reconhecimento do PDF.
> - A frase depois do `)` que continua a variante que acabou de fechar
>   (`… 9.Qf4 ) {Depois de} 9.Qf4 …`), cerca de 70 primeiras recusas em três livros.

---

## Fase 107 — O trecho solto depois do parêntese

**Objetivo:** fechar o que a Fase 106 deixou aberto: a frase depois do `)` que continua a
variante que acabou de fechar (`( 5...Bxf5 6.d4 … 8...c6 ) 8...Nf6 9.Bc4 …`).

> **Feita em 2026-12-26; 2 commits de código.**
>
> - **A causa:** o `8...Nf6` é alternativa ao `8...c6` de dentro dos parênteses, mas ficou na
>   linha de fora, que está no lance 5. Lá ele não joga, e o trecho inteiro era recusado.
> - **A correção:** novo `core/loose_lines.py`. O trecho cujo primeiro lance foi recusado logo
>   depois de um `)` ganha parênteses próprios, e o parser acha o lugar dele dentro da variante
>   anterior, como já fazia desde a Fase 103. Só fica se jogar inteiro, do número impresso, com
>   dois lances ou mais, e se a partida ficar com menos recusas. Acaba no número menor que o
>   primeiro, porque ali o livro voltou à partida; se um lance não joga, vai só até ele.
> - **Livros:** recusas de 4 450 para 4 057 com só 38 trechos, e 338 lances válidos a mais.
>   *Meu Sistema* 1 907 → 1 631, *100 Finais* 970 → 897, *Stonewall* 1 302 → 1 258, Hansen
>   igual. Fora os parênteses, o texto é o mesmo, e o python-chess não acha erro nos quatro
>   PGNs. Nos 38 textos sem diagrama nada muda.
> - **Custo:** a conversão fica cerca de 30% mais longa no *Stonewall* e 64% no *Meu Sistema*
>   (5 e 9 s de processador), porque relê as partidas que têm texto depois de um `)`.
> - **Medido e deixado:** a mesma regra para o trecho recusado depois de um **lance**, e não de
>   um `)`, tirava só 22 recusas a mais e relia as partidas cerca de seis vezes mais.
> - **Testes:** 22 novos em `test_loose_lines.py`; 16 defeitos plantados, 14 pegos e dois que
>   não mudam o resultado (um só custa releituras, o outro é coberto pela prova).
>
> O que ficou aberto:
> - Só vale na conversão, como a Fase 106.
> - Depois de um `)`, cerca de 110 recusas têm um lance que não joga em nenhuma posição da
>   partida com o número impresso: vêm de lance perdido ou de texto embaralhado antes delas.

---

## Fase 108 — A fila de revisão em português

**Objetivo:** fechar o que a Fase 105 deixou aberto: a tela da fila mostrava nomes internos e não
dizia o que "Aceitar" gravaria.

**Medição** (46 projetos, um exemplar de cada livro, e a janela real):

- **"Rejeitar regra" valia para o livro inteiro.** Com um item selecionado, rejeitava todos os
  pendentes com a mesma regra, e desde a Fase 105 todo lance recusado tem a mesma: até 640 de uma vez.
- **Os filtros voltavam ao começo** a cada tecla e a cada decisão.
- **As partidas** vinham em ordem de texto (`0, 1, 10, 11, 2`), e a primeira era a 0.
- **O alerta já sugere um lance** para 1 257 dos 1 870 recusados, e a fila não mostrava. Em 773 a
  nota é a mais baixa (0,4).

**Decisões do dono:** tabela enxuta, sem tipo nem confiança; o botão age só nos selecionados; a
sugestão aparece e pode ser aceita.

> **Feita em 2026-12-26; 2 commits de código e testes.**
>
> - **Dispensar** substitui "Rejeitar regra" e tira da fila só os itens selecionados que ainda pedem
>   decisão. O texto fica como está.
> - **Colunas:** Trecho, Proposta, Motivo, Partida, Página e Estado. O filtro de motivo entra no
>   lugar do de tipo.
> - **Proposta:** 1 255 dos 1 870 recusados e os 38 lidos sem certeza. Nos outros 2 a sugestão cobre
>   mais texto que o item. O recusado em cascata fica sem proposta, porque a posição de onde ela sai
>   pode estar errada.
> - **Filtros:** ficam até abrir outro projeto, mesmo quando a partida escolhida não tem mais item.
> - **Testes:** 12 novos; os 26 defeitos plantados reprovam. A fila tem os mesmos itens de antes.
>
> O que ficou aberto:
> - O item dispensado aparece no filtro "Dispensado", mas não há botão para devolvê-lo à fila.
> - Os dois testes de `test_record_origin.py` que dependem da ordem, da Fase 105.

---

## Fase 109 — O lance citado dentro do comentário

**Objetivo:** a linha que para porque o lance que falta está na frase:
`22.Qxd4 {is less dangerous in view of 22...Rxe2} 23.c5 Qe6!`.

> **Feita em 2026-12-26; 2 commits de código.** (A Fase 108 é de outra sessão, sobre a fila de revisão.)
>
> - **A causa:** o conversor põe a frase inteira entre chaves, com o `22...Rxe2` dentro. A linha
>   fica sem ele, e o `23.c5` e o que vem depois são recusados.
> - **A correção:** novo `core/buried_moves.py`. O lance sai do comentário, que se parte em dois.
>   Se a frase fala de outra linha (`{If Black had to go for ...e4, then 19...Ng5!?}`), o trecho
>   ganha também parênteses próprios, como na Fase 107. Só fica se a numeração for contínua, se
>   os lances citados e o seguinte jogarem, e se a partida ficar com menos recusas e mais lances
>   jogados.
> - **O fim do trecho:** o trecho entre parênteses acaba quando a numeração anda para trás. Antes,
>   `… 28.Kg2 Bf3# 24...Qh2` levava a partida para dentro da variante.
> - **Livros:** recusas de 4 057 para 3 724, e 432 lances válidos a mais. *Stonewall* 1 258 →
>   1 050, *100 Finais* 897 → 815, Hansen 271 → 248, *Meu Sistema* 1 631 → 1 611. Fora chaves,
>   parênteses e espaços, o texto é o mesmo, e o python-chess não acha erro nos quatro PGNs. Nos
>   38 textos sem diagrama nada muda.
> - **Custo:** de 1 a 10 s de processador a mais por livro.
> - **A ordem importa:** o passo vem depois do da Fase 107. Antes dele, *Meu Sistema* piorava
>   (1 667 recusas).
> - **Mudou de propósito:** `{Diagrama 2 - Posição após 4.Ba4} 4...Nf6!` agora sai como
>   `{Diagrama 2 - Posição após} 4.Ba4 4...Nf6!` quando o `4.Ba4` só está na legenda. O teste
>   antigo guardava a legenda inteira, com o `4...Nf6!` recusado.
> - **Testes:** 27 novos; 26 defeitos plantados, 24 pegos. Dos outros dois, um só custa releituras
>   e o outro é coberto pela escolha entre as duas formas.
>
> O que ficou aberto:
> - Só vale na conversão, como as Fases 106 e 107.
> - O lance citado sem número (`o correto seria antes ...Rde8, para depois 27.exf5`) fica no
>   comentário: sem o número não há como conferir de onde ele sai.

---

## Fase 110 — Devolver à fila o item dispensado

**Objetivo:** fechar o que a Fase 108 deixou aberto: o estado "Dispensado" mostrava o item, e nenhum
botão o devolvia.

> **Feita em 2026-12-26; 1 commit de código e testes.**
>
> - **Devolver à fila** desfaz a dispensa dos itens selecionados. O aceito, o comentado e o ignorado
>   não mudam.
> - **O estado vem da análise que está na tela:** o lance recusado volta pendente, o que depende de
>   outra recusa volta como "Aguardando", e o que outra correção resolveu não volta; a mensagem diz
>   quantos não pedem mais revisão.
> - **Testes:** 4 novos, 3 deles também com o livro grande; os 14 defeitos plantados reprovam.
>
> O que ficou aberto:
> - Não conferido por uma pessoa no programa aberto.

---

## Fase 111 — A partida que começa pelo lance errado

**Objetivo:** as partidas de diagrama em que o **primeiro** lance já é recusado, e a linha inteira
cai com ele.

> **Feita em 2026-12-26; 2 commits de código.** (A Fase 110 é de outra sessão, sobre a fila de
> revisão.)
>
> - **Medição:** 100 partidas dos quatro livros começam recusadas, com 723 recusas.
> - **A legenda partida:** `Posição após 28...Qc8` nomeia o lance que o diagrama já mostra jogado.
>   A regra que o deixa na legenda só valia com tudo numa linha. A coluna estreita do *Meu Sistema*
>   parte 11 das 37 legendas, e a forma `Posição depois de` não era reconhecida. Novo
>   `core/position_caption.py`.
> - **A exceção:** a legenda partida e seguida de uma alternativa ao lance dela (`27...Bxd5`, e
>   embaixo `Assim 27...Rxe6+`) fica como estava. Sem o `27...` na linha, a alternativa virava a
>   partida, com 66 recusas a mais.
> - **O recomeço do lance 1:** a busca pelo `1.` depois do diagrama passa pelo sumário do capítulo
>   (`A) 8.a4 Game 16 120`) e pelo lance da legenda, e lê a resposta na linha de baixo quando a
>   coluna acaba no `1.e4`. Depois do sumário, o `1.` tem de abrir a linha: no meio da frase é
>   citação.
> - **Livros:** recusas de 3 724 para 3 649, e 98 lances válidos a mais. *Meu Sistema* 1 611 →
>   1 562, *Stonewall* 1 050 → 1 024; *100 Finais* e Hansen não mudam. São 10 partidas, todas para
>   melhor. As palavras são as mesmas, e o python-chess não acha erro nos quatro PGNs. Nos 38
>   textos sem diagrama nada muda.
> - **Testes:** 17 novos; 22 defeitos plantados, 20 pegos. Dos outros dois, um só custa tempo e o
>   outro mostrou uma condição que sobrava, e ela saiu.
>
> O que ficou aberto:
> - Só vale na conversão, como as Fases 106, 107 e 109.
> - 91 partidas ainda começam recusadas. A maior parte é o lance citado antes de a linha começar, ou
>   o título de seção (`C) 7.Bf4`) sob o diagrama de outra posição.

---

## Fase 112 — A partida em parágrafos só de lances

**Objetivo:** "Converter texto de livro" perdia a linha principal nas partidas de texto cru, como as
do Smyslov, em que o comentário também numera os lances que cita.

**Medição** (as 20 partidas do dono ainda em texto cru):

- A linha principal ficava com 605 lances, com 737 recusas. Na partida 42 sobravam 10 lances de 101,
  e na 40, 18 de 108: a regra dos números punha a partida dentro da variante de um comentário.
- **O livro separa as duas coisas:** a partida vem em parágrafos só de lances, e o comentário, em
  parágrafos com prosa.

**Decisão do dono:** o lance citado no comentário vira variante se a linha dele jogar inteira; senão
fica no comentário.

> **Feita em 2026-12-26; 1 commit de código e testes.**
>
> - **A correção:** novo `core/printed_game.py`. Os parágrafos só de lances, cada um seguindo o
>   número do anterior desde o lance 1, são a partida. Aceita o número omitido (`Nxg4 18.Bg1`), o
>   dígito a mais (`118. Qxc4 Bg7 19. Qxb4`) e o lance que perdeu o número (`Bxf5!`).
> - **A prova:** só vale se a linha principal ganhar mais lances do que o texto ganha de recusas. A
>   página de rótulos (`A)`, `B1)`) fica com a árvore dela.
> - **As 20 partidas:** 605 → 1 449 lances na linha principal, 737 → 101 recusas e 111 → 178
>   variantes. A regra vale em 18; das outras duas, uma já saía inteira e na 37 falta um lance no texto.
> - **Livros** (do reconhecimento guardado, as duas versões sobre o mesmo texto): *Meu Sistema* troca
>   45 partidas, com 3 584 → 3 444 recusas e 744 lances a mais na linha principal; *Stonewall* 7, com
>   6 336 → 6 216; *Hansen* 5, com 398 → 334; *100 Finais* não muda. Nenhuma palavra do livro se
>   perde, e sete diagramas a mais são confirmados pelos lances.
> - **Custo:** no *Meu Sistema*, 16 s de processador a mais, sobre 43 a 47; nos outros, até 4 s.
> - **Testes:** 34 novos em `test_printed_game.py`; os 39 defeitos plantados reprovam.
>
> O que ficou aberto:
> - Só vale na conversão, e só na partida que começa do lance 1: a que parte de um diagrama fica
>   como estava.
> - Falta um lance no texto: a partida para ali, e o conversor fica com a leitura antiga (partida 37).
> - A linha citada depois do último lance da partida fica no comentário.
> - Não conferido por uma pessoa no programa aberto.

---
## Fase 113 — Uma partida por vez

Pedido do dono: um livro inteiro no editor fica confuso. O modo (`Ctrl+Shift+U`, menu Partidas ou a
caixa acima do texto) mostra só a partida do cursor, com **Anterior** e **Próxima**.

- **Como:** as outras partidas ficam escondidas bloco a bloco (`ui/editor/single_game.py`); o documento
  não muda, então salvar, exportar, desfazer, buscar e os offsets da análise continuam os mesmos.
- **Guardas:** `Ctrl+A`, `Ctrl+Home/End`, Backspace no começo e Delete no fim não saem da partida.
- **Achado no caminho:** com o resto escondido, o realce tomava o livro inteiro como visível e repintava
  73 mil linhas (dezenas de segundos por troca). Agora pinta só a partida mostrada.
- **Medido** (livro de 7.552 partidas, 7 MB): trocar de partida custa o mesmo com o modo ligado ou não
  (2,5 a 12 s, custo que já existia); ligar o modo leva de 7 a 11 s.
- **Aberto:** os segundos por troca nesse tamanho de livro são da análise, e não do modo.

## Fase 114 — Bordas da linha de comando

> **Feita em 2026-12-26; 4 commits de código.** Saíram de uma análise da CLI pedida pelo dono.

- **`.plez` inválido** (e `.jsonl` fora de UTF-8) saía com traceback e código 1, que significa "o texto
  tem erro". Agora é erro de uso (2), também com `--json`.
- **`consertar --limite -1`** perguntava todas as recusas menos a última.
- **`motor --tempo -5`** rodava com 1 ms e informava "0 suspeitas". `--tempo`, `--limiar` e
  `--profundidade` têm piso.
- **`--version` ou `verifica`** abriam a janela e prendiam quem chamou. A janela abre só sem argumento
  ou com um arquivo que existe; `--version` é novo.
- **Aberto:** `consertar` repete o mesmo erro de provedor em cada recusa; HTML, JSON e texto são
  sobrescritos sem cópia; os erros do argparse saem em inglês, sem objeto no `--json`; saída cortada
  por pipe sai com 120.

## Fase 115 — O diagrama colado atravessa a conversão

**Objetivo:** o diagrama em fonte de xadrez, como o do Smyslov, saía do "Converter texto de livro" em
nove comentários de símbolos, e a posição se perdia: 60 diagramas em 19 partidas do dono.

**Decisão do dono:** o que confere com a partida vira `{[#]}`, como nas partidas que ele já terminou; o
que não confere fica inteiro no texto, com o aviso das casas diferentes.

> **Feita em 2026-12-26; 3 commits de código e testes, um por defeito.**
>
> - **O diagrama** (`core/pasted_diagrams.py`): o bloco sai do texto antes da conversão, com uma marca
>   no lugar, e volta no fim. `{[#]}` entra no lance da linha principal que leva à posição, até dez
>   meio-lances antes ou depois de onde a página o trouxe. Dos 60, 44 viram marca e 16 ficam inteiros.
> - **O parágrafo colado:** com um parágrafo por linha, o conversor via espaço duplo e colava o lance no
>   fim do comentário de cima; só as linhas do diagrama, por acaso, evitavam isso. Linha com mais de 200
>   letras não é coluna impressa. A linha principal da partida 01 vai de 36 a 44 lances, a da 19 de 69 a
>   73 e a da 21 de 80 a 97.
> - **O comentário pronto:** defeito da Fase 112. `{ PDF página 90 }` saía `{( PDF página 90)}` na partida
>   lida pelos parágrafos: 68 lugares em três livros, agora 1.
> - **Livros:** recusas, lances e variantes dos quatro ficam iguais.
> - **Testes:** 20 novos; os 23 defeitos plantados reprovam.
>
> O que ficou aberto:
> - Um dos 16 blocos inteiros, na partida 37, sai sem o aviso de que não confere.
> - A marca de página no meio da frase ainda perde as chaves (1 caso).
> - Partida 36: o texto traz `9. Bd1` no lugar de `39. Bd1`. O trecho antes sumia calado num comentário;
>   agora aparecem 5 recusas e o aviso do diagrama. O conversor não conserta o número.
> - Partida já convertida não ganha os diagramas de volta: é preciso converter de novo o texto original.
> - Não conferido por uma pessoa no programa aberto.

---

## Fase 116 — Um lance errado não derruba a partida

**Objetivo:** uma letra errada no texto fazia todos os lances seguintes virarem recusa. Das 40 partidas
convertidas do dono, seis paravam no meio.

**Decisão do dono:** quando um único lance faz o resto da partida jogar, o programa lê o impresso como
esse lance, em amarelo e pendente na fila. O texto só muda se ele aceitar.

> **Feita em 2026-12-26; 2 commits de código e testes, um por defeito.**
>
> - **O lance impossível:** `5. c5` por `5. c4` na partida 35, que vai de 50 a 84 lances, sem recusa. A
>   troca vale para um lance da mesma peça, a uma letra ou número do impresso.
> - **O lance legal que o resto desmente:** `26... bxa5` por `dxc4` na partida 42, que vai de 63 a 102
>   lances, sem recusa. O conserto que já existia parava no primeiro comentário.
> - **As travas:** a linha tem 8 lances ou mais pela frente, a troca joga todos, a segunda melhor não
>   passa da metade, e nenhum lance foi recusado antes. Sem elas, os quatro livros ganhavam 13 trocas, e
>   as conferidas à mão estavam erradas: o texto estava certo e um lance de antes tinha sumido.
> - **Livros e as outras 38 partidas:** nenhum lance trocado; recusas, lances e variantes iguais.
> - **Testes:** 21 novos; os 18 defeitos plantados reprovam.
>
> O que ficou aberto:
> - Dois erros na mesma linha não se consertam: a troca do primeiro não joga até o fim.
> - Partidas 36 (`9.` no lugar de `39.`), 37 (falta o lance 12), 45 (lances impressos fora de ordem) e 50
>   (`e.p.` depois do lance lido como prosa) continuam paradas.
> - Não conferido por uma pessoa no programa aberto.

---

## Fase 117 — A janela cabe na tela

> **Feita em 2026-12-26; 1 commit de código.** Saiu de um aviso do Qt ao abrir o programa
> (`Unable to set geometry`).

- **O defeito:** a altura mínima da janela era 1299 px, e uma tela de 1080 linhas dá 1009 com a janela
  maximizada. 462 px eram do Construtor de Variantes, empilhado abaixo do tabuleiro. Num perfil novo a
  faixa de alertas abria fora da tela; maximizada, os painéis ficavam menores que o mínimo deles.
- **Decisão do dono:** o construtor rola, em vez de ficar escondido atrás de um botão.
- **Medido:** a altura mínima cai para 957 px. Maximizada, com o perfil novo e com uma cópia das
  preferências do dono, nenhum painel fica abaixo do mínimo.
- **Aberto:** com os alertas à mostra, sobram de 120 a 150 px visíveis para o construtor, e o tabuleiro
  dele só aparece inteiro rolando. Numa tela de 768 linhas a janela continua não cabendo.
- Não conferido por uma pessoa no programa aberto.

## Fase 118 — Linha de comando: o que ficou aberto

> **Feita em 2026-12-26; 5 commits de código.** Fecha a lista de abertos da Fase 114.

- `consertar` para no erro que a próxima pergunta repetiria (`AiUnavailable`).
- HTML, JSON, texto e as saídas de `aplicar` e `consertar` guardam `.bak`, como o PGN.
- Erro de argumento em português, com o uso do comando e, com `--json`, como objeto.
- Saída cortada por pipe mantém o código de saída, sem reclamar.
- `exportar --partida`, `ajuda <comando>` e `verificar -`.
- **Aberto:** dividir o `cli.py` (cerca de 1.350 linhas) por comando.

## Fase 119 — Um módulo por comando

> **Feita em 2026-12-27; 1 commit de código.** Fecha o aberto da Fase 118. Não muda comportamento.

- `pgn_live_editor/cli/`: `__init__` (despacho), `arguments`, `base`, `reading`, `output` e um módulo
  por comando. O maior (`reading.py`) tem cerca de 300 linhas.
- As 73 definições do `cli.py` antigo têm a mesma árvore sintática nos módulos novos.
- Quem troca uma função num teste troca no módulo que a usa (`cli.reading.recognize_pdf`).

## Fase 120 — O que a página imprime ao lado do lance

**Objetivo:** a conversão perdia lances por quatro detalhes de impressão. Saiu das partidas que a Fase 116
deixou paradas (36, 37, 45 e 50).

**Decisões do dono:** o número que perdeu um dígito sai corrigido, com aviso no relatório; e os lances
impressos depois de um lance que falta ficam na linha principal, em vermelho até alguém pôr o que falta.

> **Feita em 2026-12-27; 4 commits de código e testes, um por defeito.**
>
> - **`X` maiúsculo:** `PXP`, `BDXC` e `TXT` saíam num comentário. São 351 capturas assim nas 40 partidas do
>   dono, contra 14 com `x` minúsculo. A partida 18 perde as 4 recusas.
> - **`e.p.` separado do lance:** `15. PXP e.p. C4B` parava a partida 50 no lance 15. Ela vai de 29 a 41 lances.
> - **Número truncado:** `9.` por `39.` na 36 (79 a 92 lances), `6.` por `46.` na 39 (90 a 112), `118.` por
>   `18.` na 40.
> - **Lance que falta:** a linha principal da 45 vai de 55 a 68 lances. Com `26... C5T` ou `C5R` no buraco, os
>   83 lances dela jogam. As recusas à vista sobem de 13 a 14 na 45 e de 24 a 31 na 37.
> - **Livros:** recusas iguais nos quatro. O *Meu Sistema* ganha 13 lances na linha principal.
> - **Testes:** 16 novos; os 17 defeitos plantados reprovam.
>
> O que ficou aberto:
> - As partidas 37 e 45 pedem o lance que falta posto à mão.
> - Partida já convertida só muda se for convertida de novo.
> - A alternativa citada depois de uma resposta das pretas sem número (`9. Te1 B1R`, e embaixo `9... PXP`) toma
>   a linha principal quando a partida não se lê pelos parágrafos. Contar essa resposta
>   deu 14 recusas à 50, que não tinha nenhuma: não entrou.
> - Não conferido por uma pessoa no programa aberto.

## Fase 121 — O texto em SAN volta ao tempo de antes da Fase 116

**Objetivo:** desde a Fase 116, analisar um texto grande em SAN levava quase o dobro do tempo. No CI, a razão
entre o livro de 1 MB em SAN e o de descritiva foi de cerca de 0,65 para cerca de 1,2, e uma medição passou do
limite (24,5 s para 24 s).

**Causa:** a cada lance legal, `_legal_move_the_rest_refutes` copiava o tabuleiro e jogava de novo os dois
lances seguintes (`_plays_on`).

> **Feita em 2026-12-27; 1 commit de código e testes.**
>
> - A pergunta passa primeiro pelo cache de posições, com os lances como estão impressos. O tabuleiro só é
>   copiado quando a linha não joga assim.
> - 200 KB de SAN: 5,4 s antes, 3,1 s agora; antes da Fase 116, 3,0 s.
> - Nenhuma leitura mudou nas 40 partidas do dono, no original e na conversão, nem em quatro livros: 42 mil
>   lances e os alertas deles comparados com a regra antiga.
> - **Testes:** 2 novos; os 3 defeitos plantados reprovam.
>
> O que ficou aberto:
> - O job `quality` não bloqueia, e o PR o mostra como aprovado mesmo quando ele falha: a medição tem de ser
>   aberta para ser vista.

---

## Fase 122 — Mutação do parser acima do mínimo

> **Feita em 2027-01-01; 1 commit, só testes.** O workflow `Mutacao` falhava desde 2026-12-26.

- Na rodada de 2027-01-01, `core/parser.py` tinha 70% (28 de 40). Com os testes novos, 82% (33 de 40),
  medido no Windows com a mesma lista de testes do workflow.
- Regras que ganharam teste: prosa entre lances reimpressos é citação; lance recusado não casa com
  token reimpresso; o número impresso vale de +30 a -70; a variante nasce sem trecho; um só lance do
  outro lado, mesmo contra o número impresso, troca a vez adivinhada.
- **Aberto:** sobram 7 mutantes. Os de `WRONG_NUMBER_SPREAD` (as notas são múltiplas de 5), do teto de
  pontuação e do `len(words) < 3` não mudam o resultado.

## Ordem e paralelismo

```
14 ──► 15 ──► 16a (R-212 teste-guia → R-213 forma → R-201/202/203) ──► 16b
          └─► 17: R-301 → R-302a → R-302b → R-302 ;  R-303 → R-304
16a + 17 ──► 18 ──► 19 ──► 20 (em fatias, sempre depois do teste que fixa)
21 corre ao lado a partir da 15 (R-701 antes da 19); 22 depois da 17.
```

- **Se houver tempo para uma coisa só:** R-001 (commit) e R-006 (N-01). A primeira
  protege três meses de trabalho; a segunda torna o livro inteiro editável.
- **Se houver tempo para uma semana:** fase 14 inteira (com R-010 antes de qualquer
  refatoração) + R-101, R-102, R-104, R-204.

## Definição de pronto v3

- Todo achado CONF da auditoria tem um teste que falhava e agora passa.
- `crapper` em `core/` sem função ≥ 10 fora da lista de exceções justificadas.
- `dryer` sem par ≥ 0,8 fora da lista de exceções justificadas.
- Mutação ≥ 80 % nos módulos de decisão.
- Nenhum `except Exception: pass/return` sem log e sem mensagem (§3.2).
- Suíte verde 20 vezes seguidas (sem intermitência) em Linux **e** Windows.
- Exe empacotado lê diagrama e PDF inteiro numa máquina limpa.

Estado em 2026-12-04, ao fim da Fase 23 (auditado em `2520f23`, refeito depois dela):

| Critério | Estado |
|---|---|
| Achado CONF com teste | ✅ 78 de 79, medido por `tools/quality/conf_tests.py` (portão bloqueante no job `test`, Fase 25; os ids colados em nome de teste contam, e a série S- do OCR fica separada). O que falta é o Q-01, sem teste por decisão: é um estado do repositório, não um invariante, e está em `tools/quality/conf_allowlist.txt` com o porquê. Os testes de O-03, O-06 e O-07 rodam só no job `diagram-ocr`. |
| `crapper` em `core/` | ✅ 7 funções ≥ 10 → 0; portão bloqueante no CI, lista de exceções vazia (R-908). |
| `dryer` ≥ 0,8 | ✅ 29 pares → 22, todos na lista com o porquê; portão bloqueante no CI (R-909). |
| Mutação ≥ 80 % | ✅ desde as Fases 21–22, medida no CI. |
| `except` cego | ✅ 6 calados corrigidos (R-906); ruff `BLE001` + `S110` reprova um novo (R-907). |
| Suíte 20× em Linux e Windows | ✅ 20 de 20 no Linux e 20 de 2| Exe lê diagrama e PDF inteiro | ✅ Fase 27: o pacote completo (`PGN_BUNDLE_DIAGRAM_OCR=1`) construído no runner leu a FEN exata de um diagrama e um PDF de 3 páginas pelo `--worker full-pdf` (job `windows-diagram-ocr`, run 47543574892, 2026-12-05). |a prova é a primeira execução verde do job `windows-diagram-ocr`. |

---

## Revisões deste roadmap

O roadmap passou por seis revisões, cada uma com uma lente diferente. O que cada
uma mudou fica registrado aqui para que a próxima pessoa veja o porquê da forma
final.

| Revisão | Lente | O que mudou |
|---|---|---|
| 1 | **Rastreabilidade** — todo achado tem dono? (script sobre as duas tabelas) | O-06, O-09 e O-12 estavam sem item: entraram em R-608 e R-504. A contagem de severidades do resumo da auditoria estava errada e foi refeita a partir das tabelas. |
| 2 | **Ordem e dependências** — "primeiro o que ajuda todas as fases", "forma dos dados antes da lógica", "subtrair antes de somar" | `RecognitionRecord` tipado e reconciliação por alinhamento subiram da Fase 19 para a 17 (R-302a/b), porque o `SpanRef` (R-302) depende deles. `Variation` subiu da Fase 20 para a 16a (R-213): R-202 e R-203 mexem no mesmo `MoveNode`, então a forma muda uma vez só. A remoção de código morto subiu para a Fase 14 (R-008). O teste de propriedade passou a abrir a Fase 16 como teste-guia (R-212). Testes independentes de diretório subiram para a 14 (R-009), porque o mutator depende deles. R-104 ficou explícito sobre usar o cancelamento atual até R-303 chegar. R-701 virou pré-requisito da Fase 19. |
| 3 | **Verificabilidade** — cada aceite é um teste ou um número? | A Fase 16a não tinha coluna de aceite: ganhou. R-007, R-302a e R-401 tinham aceites vagos ("coerente", "ilegal não construível", "máquina de referência") e foram trocados por condições checáveis. Na SPEC, limiares inventados (0,85; 0,1) foram trocados pelas constantes reais do código (`ACCEPT_MIN_CONFIDENCE = 0,80`) ou marcados "a calibrar", e o item 4 da §5.4, confuso, foi reescrito. |
| 4 | **Causa raiz** — algum item é um guarda que só esconde o crash? | R-207: a causa do L-02 é o parser guardar FEN; conferido que o FEN preserva roque e en passant e perde só o histórico, então a correção virou `board.copy(stack=True)` num ponto só, e o `DescriptiveContext` paralelo da SPEC foi rejeitado (seria uma segunda verdade). R-107: surrogates passaram a ser tratados onde **entram** (colagem, importação, OCR); a captura no salvar ficou como segunda linha. R-005: explicitado que o excepthook não corrige achado nenhum. |
| 5 | **Caça ao que faltou** — rodar a mutação contra a suíte inteira e reler o caminho de desenvolvimento | Desligar a trava do D4 deixa os 601 testes verdes → novo achado Q-07 e item R-010 (fixar travas históricas antes de qualquer refatoração). O README documenta `unittest discover`, que pula o `conftest.py` e roda contra o perfil real → Q-08 e R-011 (um runner só, isolamento importado por todo teste, CI com `uv sync --frozen`). O mutator precisa de timeout por mutante (um mutante de `layout.py` travou) → R-004. `hypothesis` precisa entrar no extra `dev` → R-212. |
| 6 | **Auditoria de 2026-12-03** — o que as fases ainda não listavam, reproduzido antes de virar item | 17 achados (D-01 a D-17) corrigidos fora das fases, na seção própria. A R-204 só tinha sido provada em inglês (D-02). O aceite da R-601 ("testes de UI sem alteração") era impossível com testes tocando membros privados, e foi reescrito. Na R-608 o cache do `CandidateResolver` já estava feito e o shim de tupla de `Issue` saiu. `pdf_import` saiu da lista da R-704, porque o módulo foi removido. |

### Matriz de rastreabilidade (achado → item)

Gerada a partir das duas tabelas; um achado sem item seria um bug sem dono.

| Achado | Severidade | Itens |
|---|---|---|
| N-01 | 🔴 crítico | R-006, R-401, R-402 |
| N-02 | 🔴 crítico | R-204, R-212 |
| N-03 | 🟠 alto | R-203, R-603 |
| N-04 | 🟠 alto | R-205, R-212 |
| N-05 | 🟠 alto | R-202 |
| N-06 | 🟠 alto | R-202, R-213 |
| N-07 | 🟡 médio | R-201 |
| N-08 | 🟡 médio | R-202 |
| N-09 | 🟡 médio | R-006, R-212 |
| N-10 | 🟡 médio | R-206 |
| N-11 | 🟡 médio | R-208 |
| N-12 | 🟢 baixo | R-201, R-209 |
| N-13 | 🟢 baixo | R-210 |
| N-14 | 🟢 baixo | R-202 |
| N-15 | 🟢 baixo | R-006, R-210 |
| N-16 | 🟡 médio | R-203, R-401, R-403 |
| L-01 | 🟠 alto | R-207 |
| L-02 | 🟠 alto | R-207 |
| L-03 | 🟠 alto | R-208 |
| L-04 | 🟠 alto | R-302b |
| L-05 | 🟠 alto | R-801 |
| L-06 | 🟡 médio | R-802 |
| L-07 | 🟡 médio | R-802 |
| L-08 | 🟡 médio | R-802 |
| L-09 | 🟡 médio | R-006, R-604, R-803 |
| L-10 | 🟡 médio | R-302a |
| L-11 | 🟡 médio | R-503 |
| L-12 | 🟡 médio | R-503 |
| L-13 | 🟢 baixo | R-804 |
| L-14 | 🟢 baixo | R-805 |
| L-15 | 🟢 baixo | R-302a |
| L-16 | 🟢 baixo | R-201 |
| L-17 | 🟢 baixo | R-006 |
| L-18 | 🟢 baixo | R-211 |
| S-01 | 🟠 alto | R-102 |
| S-02 | 🟠 alto | R-101, R-108 |
| S-03 | 🟠 alto | R-005, R-303 |
| S-04 | 🟠 alto | R-006, R-404 |
| S-05 | 🟡 médio-alto | R-103 |
| S-06 | 🟡 médio | R-103 |
| S-07 | 🟡 médio | R-103 |
| S-08 | 🟡 médio | R-303 |
| S-09 | 🟡 médio | R-303 |
| S-10 | 🟡 médio | R-304 |
| S-11 | 🟡 médio | R-304, R-702 |
| S-12 | 🟡 médio | R-301 |
| S-13 | 🟢 baixo-médio | R-107 |
| S-14 | 🟢 baixo-médio | R-102 |
| S-15 | 🟢 baixo | R-101, R-109, R-806 |
| U-01 | 🟠 alto | R-104, R-302b, R-706 |
| U-02 | 🟠 alto | R-102, R-706 |
| U-03 | 🟠 alto | R-104, R-105, R-706 |
| U-04 | 🟠 alto | R-106, R-706 |
| U-05 | 🟠 alto | R-302, R-706 |
| U-06 | 🟡 médio | R-301 |
| U-07 | 🟢 baixo | R-307, R-602 |
| U-08 | 🟡 médio | R-104 |
| U-09 | 🟡 médio | R-301, R-602 |
| U-10 | 🟡 médio | R-307, R-602 |
| U-11 | 🟡 médio | R-305 |
| U-12 | 🟢 baixo | R-305 |
| U-13 | 🟢 baixo | R-308 |
| U-14 | 🟡 médio | R-303, R-306 |
| U-15 | 🟢 baixo | R-302, R-308 |
| U-16 | 🟡 médio | R-801 |
| O-01 | 🟠 alto | R-506, R-701 |
| O-02 | 🟠 alto | R-504, R-505, R-701 |
| O-03 | 🟡 médio | R-504, R-701 |
| O-04 | 🟢 baixo-médio | R-504, R-701 |
| O-05 | 🟡 médio | R-008, R-701 |
| O-06 | 🟢 baixo | R-608, R-701 |
| O-07 | 🟢 baixo | R-507, R-701 |
| O-08 | 🟢 baixo | R-505, R-701 |
| O-09 | 🟢 baixo | R-504, R-701 |
| O-10 | ℹ️ | R-008, R-701 |
| O-11 | ℹ️ | R-405, R-701 |
| O-12 | ℹ️ | R-504, R-701 |
| O-13 | ℹ️ | R-701, R-807 |
| Q-01 | 🔴 crítico (processo) | R-001 |
| Q-02 | 🟢 baixo | R-002 |
| Q-03 | 🟡 médio | R-003, R-508 |
| Q-04 | 🟡 médio | R-701 |
| Q-05 | 🟡 médio | R-702, R-703 |
| Q-06 | 🟢 baixo | R-007 |
| Q-07 | 🟠 alto | R-010 |
| Q-08 | 🟡 médio | R-011 |
