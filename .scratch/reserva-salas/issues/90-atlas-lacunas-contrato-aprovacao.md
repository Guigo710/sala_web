# 90: Lacunas pequenas do contrato 1.5 na aprovação (§4.11) encontradas na implementação

Status: needs-triage
Responsável: Atlas
Origem: Forge
Prioridade: baixa (nada bloqueia o Pixel; o backend já responde como descrito abaixo)
Blocked by: (nenhum)
Referências: tickets 83 e 84; ADR-0011; `docs/api-contrato.md` §4.11, §6;
`backend/app/services/aprovacao.py` (`aprovar_grupo`, `fila`), `backend/app/core/erros.py`

## Contexto
Na rodada 6 o Forge implementou o §4.11 e encontrou três pontos que o contrato não decide. O backend escolheu o
comportamento abaixo; falta só confirmar (ou pedir mudança ao Forge) e registrar no contrato.

## Pontos
1. **`POST /reservas/grupos/{id}/aprovar` com sala ou conta inativa, quando nada sobra para aprovar.** O contrato diz
   "Sala inativa → `422 SALA_INATIVA`" sem condição. Se todas as pendentes estão em `recusar_ids`, a operação é, na
   prática, uma recusa (que o contrato permite com a sala inativa). **Backend:** só confere sala/conta ativa quando há
   pelo menos uma ocorrência a aprovar; recusando todas, responde `200`.
2. **Filtro `de`/`ate` da fila e o conteúdo do item recorrente.** O §4.11 diz que o filtro seleciona o *item* "com
   alguma ocorrência pendente com `data` em `[de, ate]`", mas não diz se `reservas`, `pendentes`, `primeira_data` e
   `ultima_data` do item passam a contar só as ocorrências do período. **Backend:** o filtro só escolhe os itens; o
   item continua com **todas** as ocorrências pendentes da série (o admin decide a série inteira).
3. **Textos de `SOLICITACAO_RECUSADA` e `SOLICITACAO_JA_APROVADA`.** O contrato só traz o `detail` de
   `SOLICITACAO_EXPIRADA`. **Backend:** "Esta solicitação já foi recusada pelo administrador." e "Esta reserva já foi
   aprovada. Para desfazer a aprovação, cancele a reserva." (o Pixel mostra o `detail`, então não muda nada para ele).

## Critérios de aceite
- [ ] Os três pontos decididos e registrados no §4.11/§6 (ou ticket ao Forge, se a decisão for outra).
