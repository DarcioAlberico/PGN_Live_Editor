# Corpus de regressão

Páginas de livro em texto bruto, com o PGN que o programa **tem** que produzir a
partir delas. É o único teste que roda o programa na direção em que ele é usado
de verdade — texto colado → PGN — e por isso é o que mede a métrica que importa
(SPEC §6.3): **zero lances perdidos em silêncio.**

Cada entrada são dois arquivos, mais um terceiro opcional:

| Arquivo | Papel |
|---|---|
| `nome.txt` | o texto bruto, como sai do PDF: notação no idioma do livro, linhas quebradas por largura de coluna, número de página, cabeçalho corrente |
| `nome.expected.pgn` | o PGN esperado. Vale a **lista de lances e a contagem de nós**, não o texto: comentário e formatação não entram na comparação |
| `nome.json` | opcional. `{"locale": "pt", "cleanup": true, "games": 2}` |

O nome é minúsculas com `_`, e diz o que a página mostra, não qual achado ela
cobre: um achado muda de número, a página continua sendo a mesma colagem. O
runner acha os arquivos sozinho pelo `*.txt` — não há registro para atualizar.

Opções do `.json`:

- `locale` — idioma da notação (padrão `pt`).
- `cleanup` — se `true`, o texto passa por `clean_pdf_text` antes da análise,
  que é o passo 2 do fluxo do README. Use quando a página tem artefato de
  página no meio do texto.
- `book_import` — se `true`, o texto passa por `convert_book_text` (SPEC §3.6):
  rótulos `A)`/`B1.2)` viram variantes, `[ … ]` vira variante, a prosa vira
  comentário. Use para página de livro de repertório. Substitui `cleanup`.
- `games` — quantas partidas o texto contém (padrão: o que houver no
  `.expected.pgn`).
- `allow_errors` — número de alertas de nível `error` tolerados. O padrão é
  **zero**, e é assim que deve continuar: um lance que o programa não entende
  tem que aparecer no painel, mas uma página de corpus que gera erro é uma
  página que o programa ainda não sabe ler.
- `prose_must_survive` — trechos que precisam chegar **literalmente** ao PGN.
  É o que pega o defeito que a lista de lances não vê: comentário apagado,
  pontuação comida, resultado que virou `*`. Escolha o trecho olhando o PGN
  produzido, não o `.txt`: a análise junta linhas e normaliza número de lance.

## Como adicionar uma página

1. **Escreva o `.txt`** com a colagem como o usuário a faz — notação no idioma
   do livro, quebra de linha da coluna, número de página, cabeçalho corrente.
   De livro de verdade, até algumas linhas por página; prosa mais longa,
   reescreva com suas palavras e preserve a **estrutura de notação** que importa.
2. **Veja o que sai** e confira à mão que está certo:

   ```
   uv run python tests/corpus/pagina.py mostra tests/corpus/nome.txt
   ```

   Leia a lista de lances e a contagem de nós contra o texto da página: cada
   lance do livro chegou, cada variante está pendurada no lance de que é
   alternativa, nenhum alerta de nível `error`. Uma página de corpus que fixa
   saída errada é pior que nenhuma — é mais fácil de acreditar e mais difícil
   de desfazer.
3. **Grave o gabarito** só depois disso, e escreva o `.json` se a página
   precisar de opção:

   ```
   uv run python tests/corpus/pagina.py grava tests/corpus/nome.txt
   ```

4. **Prove que a página morde.** Monte o commit anterior à correção numa pasta
   fora do repositório, ponha o `tests/` de hoje por cima e rode a página lá:

   ```
   mkdir <pasta-fora-do-repo> && git archive <commit-da-correcao>^ | tar -x -C <pasta-fora-do-repo>
   cp -r tests <pasta-fora-do-repo>/tests
   cd <pasta-fora-do-repo> && uv run python tests/corpus/pagina.py mordida tests/corpus/nome.txt
   ```

   `mordida` sai com 1 e diz o que mudou. Se sair 0, a página não cobre nada: o
   defeito não passa pelo caminho texto → PGN (veja a lista de não aplicáveis
   abaixo) ou a página não o dispara. Sem commit anterior — correção em
   andamento — desfaça a correção à mão numa cópia e rode igual.
5. **Rode a suíte**: `uv run python -m pytest -q tests/test_corpus.py`.

Uma página que quebra hoje vale mais que dez que passam — é ela que diz o que
falta implementar.

## O que cada entrada cobre

A coluna **Achado** é o id da [auditoria](../../docs/AUDITORIA_2026-11.md) que a
página pegaria se a correção fosse desfeita, provado como no passo 4.

| Entrada | Achado | Por que está aqui |
|---|---|---|
| `smyslov_rudakovsky_1945` | — | página inteira em notação portuguesa (`Cf3`, `Dc7`, `Th1`, `Rg1`), variantes aninhadas, marcas de diagrama, três quebras de página com cabeçalho corrente. É a transcrição real de `Trabalhos Salvos/Partida_13.pgn` |
| `final_de_torre` | — | fragmento que parte de um diagrama: só existe com `[FEN]` + `[SetUp]` |
| `capitulo_duas_partidas` | — | duas partidas na mesma colagem, a segunda sem cabeçalho, separadas por `=== Partida 2 ===` |
| `prosa_do_livro` | — | prosa solta em português **fora** de chaves, com as palavras que já corromperam o texto no passado (`chances`, `Cada`, `Chega`, `mate`) |
| `najdorf_bg5_7qd2` | — | três páginas cruas de *The Najdorf Bg5 Revisited* (Thinkers Publishing 2021): rótulos `A)`/`C1)`/`C2)`, colchetes, símbolos da fonte do livro (`²`, `³`, `µ`, `+–`), legendas de diagrama e números de página. É também o PDF que põe linha em branco entre **todas** as linhas — a exceção de espaço duplo do L-03. O gabarito é o **PGN que a editora distribui** — 84 nós, árvore idêntica |
| `pachman_philidor_1783_en` | — | notação descritiva **inglesa** como o OCR entrega: números sem ponto (`1 P-K4 P-K4 2 B-B4`), captura com espaços (`P x P`), colunas sem ala (`N-B3`, `B-N5`), peças qualificadas (`QN-Q2`, `KR-B1`, `NPxB`). O gabarito é a partida histórica Brühl–Philidor, Londres 1783 (94 lances), não a saída do programa |
| `panov_siciliana_es` | — | notação descritiva **espanhola** (*ABC de las aperturas*, p. 38): `A` de alfil, colunas `AD`/`AR`, `×`, `2. ..., C3AR` com vírgula, `,`/`;` entre lances, origem entre parênteses `C(4D)5C`, prosa espanhola dentro das variantes |
| `pachman_tactica_diag95_es` | — | fragmento a partir de diagrama (`[FEN]`) de *Táctica moderna en ajedrez*: captura com casa da vítima (`D×C3C`), xeque anunciado que desempata (`A×P+`), variantes aninhadas com prosa |
| `citacao_outra_linha_en` | N-02 | o livro cita outra linha no meio da partida (`Compare 1. d4 d5 in another game…`). A citação engolia tudo até o resultado: a página perdia `3. Bb5 a6 4. Ba4 Nf6` |
| `citacao_outra_linha_pt` | N-02 | a mesma citação num livro em **português** (`Compare 1.d4 d5 2.c4 e6 do capítulo anterior`). O N-02 só estava corrigido em inglês: aqui sumiam seis lances |
| `comentario_antes_de_variante` | N-03 | comentário do lance, variante, prosa, variante — as duas listas paralelas do parser divergiam e o `del [-n:]` apagava o comentário errado. Os dois comentários da página sumiam |
| `prosa_com_pontuacao` | N-04 | prosa fora de chaves com ponto final e `...`, e nomes com inicial (`V. SMYSLOV`). O ponto era tirado antes de o token virar prosa |
| `empate_meia_meia` | N-09 | a página termina em `½-½`. O NFKC virava o `½` em `1⁄2` e o empate ia para um comentário: o resultado saía `*` |
| `aspas_alemas_nag` | N-10 | livro alemão com aspas baixas (`„…“`), que a fonte de símbolos dos livros também usa para contrajogo. Trocadas em todo o texto, viravam `$132` e levavam oito lances com elas |
| `tres_partidas_com_rodape` | N-11 | três partidas separadas, cada uma terminando em `1-0` em linha própria, cabeçalho corrente repetido e linha só com espaços. O `1-0` era apagado como "linha repetida" e as três partidas saíam `*` |
| `variante_vazia_e_nag_solto` | N-12 | NAG sem lance antes dele e parênteses só com observação do autor (`(lance de iniciativa como sempre)`). Os três textos eram descartados em silêncio |
| `descritiva_kt_e_xeque_en` | L-01 | descritiva inglesa de livro antigo: `Kt` de cavalo, `ch` de xeque, `PxPe.p.`, peão qualificado (`KPxP`). A guarda de caixa recusava formas que o próprio módulo entende, e sobravam três lances de dezesseis |
| `descritiva_captura_com_xeque_en` | L-01 | o ataque Fegatello em descritiva: captura com peça qualificada (`KtxBP`), rei que captura (`KxKt`), xeque que desempata (`Q-B3ch`) |
| `livro_paragrafo_apos_linha_cheia` | L-03 | página de repertório onde a linha mais larga do trecho é seguida de linha em branco e de um parágrafo de regressão (`8.Qf3 …`). A linha em branco era descartada e a regressão era colada na principal: a variante inteira sumia |
| `livro_colchete_com_cal` | L-16 | colchete do livro com um comentário `{[%cal Ge4]}` dentro. O conversor poupava o `[` mas virava o `]` em `)`: o leitor de PGN recusava a variante e dois lances ficavam de fora |

## Achados N-/L- que não cabem numa página

Corrigidos, com teste, mas fora do caminho texto → PGN que o corpus roda. Pôr
uma página para eles só daria uma página que passa em qualquer commit.

| Achado | Por que não |
|---|---|
| N-01, N-16 | custo, não saída: a correção não muda um byte do gabarito. Orçamento em `tests/test_book_open_budget.py` e `tests/test_book_scale.py` |
| N-05, N-06, N-08, N-13, N-14, N-15 | gestos do editor (renumerar, promover variante, parágrafo-para-comentário, re-ancorar, inserir lance): nenhuma colagem os dispara. `tests/test_move_extent.py` |
| N-07 | as quatro metades são gesto do editor: `check_balance` e `scope_end` (só `layout.py` e `ui/editor/`), `unwrap_at` e `normalize_diagram_marks`. Conferido: uma página de livro com comentário de duas linhas e `( )` dentro de chaves sai idêntica no commit anterior. `tests/test_delimiters.py` |
| L-02 | só muda a resposta onde dois cavalos alcançam uma casa `B3` e apenas o histórico diz qual é o do rei — posição que nenhum livro imprime, e página que parte de diagrama não tem histórico nenhum. Conferido: com a correção desfeita à mão em HEAD, uma página realista com `(4 O-O …) 5 KN-B3` sai idêntica. `tests/test_descriptive_context.py` |
| L-04, L-10, L-11, L-12, L-15 | registro de reconhecimento, fila de revisão, diff de projeto, relatório de qualidade: decisão humana e painel, não texto → PGN |
| L-09 | rótulos do sumário (`outline.py`) |
| L-17 | linha em branco com CRLF no achatamento de variantes do editor (`layout.py`) |
| L-18 | é propriedade do **texto convertido**, não da partida exportada: o próprio `tests/test_book_regression.py` afirma que a partida que o programa exporta não muda. O corpus compara a partida |

Ainda **abertos** (Fase 22 do roadmap v3), então não têm página: L-05 (colunas de
PDF), L-06, L-07, L-08 (busca), L-13 (divisor), L-14 (detecção de espanhol).
