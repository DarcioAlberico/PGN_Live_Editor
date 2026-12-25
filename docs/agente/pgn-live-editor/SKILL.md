---
name: pgn-live-editor
description: Revisa e corrige livros de xadrez pela linha de comando do PGN Live Editor. Lê os alertas da análise com `verificar --json`, decide cada um e aplica as correções com `aplicar`, em rodadas, sem abrir a janela. Use quando o pedido for conferir, consertar ou exportar um projeto `.plez`, um PGN ou o texto de um livro de xadrez convertido pelo PGN Live Editor.
---

# PGN Live Editor pela linha de comando

O programa lê livros de xadrez (texto, PDF reconhecido, PGN) e aponta o que não conseguiu
ler como alerta. Você lê os alertas, decide o que fazer e manda as decisões ao `aplicar`.
O comando é `pgn-live-editor`, ou `uv run pgn-live-editor` dentro da pasta do programa.

## Regras

- **Nunca edite um `.plez` à mão.** Ele é um arquivo compactado. Toda mudança passa pelo `aplicar`.
- **Nunca grave na entrada.** O `aplicar` grava sempre num arquivo novo (`-o`). Trabalhe em
  rodadas: `livro.plez` -> `livro.r1.plez` -> `livro.r2.plez`.
- **Duvidar é melhor que adivinhar.** Na dúvida, deixe o alerta como está e conte à pessoa.
  Um lance inventado que fica legal é pior que um erro visível.
- **Comentar é só para prosa.** Um lance de verdade nunca vira comentário só para o erro
  sumir: deixe o erro visível e conte à pessoa.
- **O `converter` é para o texto corrido do livro.** Ele põe em comentário, sem alerta, o que
  não parece lance (`12. {Rte1}`). Entrada que já é partida (`.pgn`, `.txt` com os lances)
  vai direto ao `verificar` e ao `aplicar`; só use o `converter` quando a pessoa pedir.
- **O livro é material comprado.** Não copie trechos para fora da conversa. Não use
  `consertar --provedor claude` sem a pessoa pedir.

## O ciclo

1. **Ver o tamanho:** `pgn-live-editor verificar livro.plez` (a última linha conta partidas,
   lances e erros).
2. **Ler uma partida por vez, só as raízes:**
   `pgn-live-editor verificar livro.plez --json --so-erros --sem-cascata --partida N`.
   Um alerta com `cascata: true` só existe por causa de uma recusa anterior e some quando
   ela é consertada. Não gaste ação com ele.
3. **Decidir cada alerta** com `trecho`, `sugestoes`, `fen` e `legais`:
   - a sugestão tem cara de erro de leitura do `trecho` (uma ou duas letras trocadas:
     `Ng6`/`Ng5`, `Bb5`/`Bh5`, `Rc1`/`Re1`) e é legal: `aceitar`;
   - outro lance de `legais` tem a mesma forma do `trecho` e nenhuma sugestão tem: `trocar`
     pelo lance, com `inicio`, `fim` e `trecho` do alerta;
   - o `trecho` é prosa ou título, não lance: `comentar` (nunca um lance, mesmo ilegal);
   - o token é texto em todo o livro (um nome, uma sigla): `ignorar` (vale para o projeto
     inteiro, use com cuidado);
   - a mesma troca de leitura se repete em todo o livro: `aprender` (vai para o dicionário
     do projeto).
   - Se nada disso estiver claro, deixe o alerta como está.
4. **Aplicar:** escreva a lista num arquivo e rode
   `pgn-live-editor aplicar livro.plez -o livro.r1.plez --acoes acoes.json --json`.
5. **Conferir:** leia `aplicadas`, `recusadas` (cada uma com `motivo`) e `erros_antes` ->
   `erros_depois`. Rode o `verificar` de novo no arquivo novo: as cascatas da recusa
   consertada somem, e podem aparecer as raízes que estavam escondidas atrás delas.
   `aprender_sugeridos` lista a correção já aceita 3 vezes neste projeto. Se é mesmo o
   scanner trocando sempre as mesmas letras, mande na próxima rodada a ação que o aviso
   mostra: `{"acao": "aprender", "texto": ..., "lance": ...}`, sem `id`. Ela vale mesmo
   quando não sobrou alerta com esse trecho, mas só para correção já aceita no projeto.
6. **No fim:** `pgn-live-editor exportar livro.rN.plez -o livro.pgn --json` e conte à pessoa o
   que mudou e o que ficou em aberto. `leituras_por_conferir` conta os lances que o programa leu
   sem certeza (o resumo diz quais): eles vão ao arquivo, mas peça que a pessoa os confira.

## As ações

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

- O `id` vem do `verificar --json` **do mesmo arquivo** que vai para o `aplicar`. Depois de
  uma rodada as posições mudam: rode o `verificar` de novo antes da próxima.
- `aceitar` usa a primeira sugestão, ou o `lance` pedido, que precisa estar entre as
  `sugestoes`. Para qualquer outro texto, use `trocar`.
- Uma ação só vale se o alerta a lista em `acoes`.
- `ignorar` e `aprender` só valem em `.plez`.
- Duas ações no mesmo trecho: a segunda é recusada.

## Saída e códigos

- Todo objeto do `--json` tem `versao: 1`. Um erro de uso sai como `{"ok": false, "erro": ...}`.
- Código de saída: 0 tudo certo; 1 o `verificar` achou erro, ou o `aplicar` recusou alguma
  ação; 2 entrada ou opção inválida.
- `inicio` e `fim` contam caracteres do arquivo a partir de 0, com o `\r` das quebras de linha.
