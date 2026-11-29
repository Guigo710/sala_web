# 83: Aprovar e recusar: avulsa, ocorrência e série (com datas recusadas)

Status: resolved
Responsável: Forge
Origem: Atlas
Prioridade: alta
Blocked by: 80, 82
Referências: contrato 1.5 §4.11 (`POST /reservas/{id}/aprovar|recusar`, `POST /reservas/grupos/{id}/aprovar|recusar`,
`DecisaoGrupo`), §5, §6; ADR-0011 ("Concorrência", "Decisão do admin"); ADR-0003 adendo 2;
`backend/app/services/reservas.py` (`travar_sala`, `obter_grupo`, `reservas_do_grupo`), `backend/app/routers/reservas.py`

## O que fazer
1. Módulo de serviço próprio (ex.: `app/services/aprovacao.py`) com `aprovar`, `recusar`, `aprovar_grupo`,
   `recusar_grupo`; routers finos (como o ticket 33 pediu).
2. **Aprovar (avulsa/ocorrência)**: `travar_sala` → `SELECT ... FOR UPDATE` da linha → tabela de status do §4.11 →
   sala ativa e conta do professor ativa → `status = aprovada`, `decidida_em`, `decidida_por_id`. Pendente vencida:
   grava `expirada`, `commit`, `409 SOLICITACAO_EXPIRADA`.
3. **Recusar**: corpo `{ "motivo"?: str ≤ 200 }` (vazio → `null`); sem trava de sala; mesma tabela de status;
   grava `recusada`, `decidida_*`, `motivo_recusa`.
4. **Aprovar grupo** com `recusar_ids` opcional: validação (`422 VALIDACAO` repetidos; `422 RESERVA_FORA_DO_GRUPO` se
   algum id não é do grupo, antes de gravar); `travar_sala`; tranca as ocorrências do grupo por `id`; vencidas →
   `expirada`; pendentes em `recusar_ids` → `recusada` (com `motivo`); demais pendentes → `aprovada`; ids não
   pendentes ignorados; sala/conta inativa → `422` sem gravar. Uma transação. Resposta `DecisaoGrupo`.
5. **Recusar grupo**: todas as pendentes efetivas → `recusada` com o mesmo motivo; vencidas → `expirada`.
6. Todas as rotas: **admin** (professor → `403`). Declarar antes de `/reservas/{reserva_id}` o que conflitar.
7. Garantir a ordem de travas do ADR-0011 (trava da sala → linhas por `id`) em todos os caminhos que pegam as duas.

## Critérios de aceite
- [x] Aprovar pendente → `200 aprovada`; de novo → `409 SOLICITACAO_JA_APROVADA`; recusar aprovada → `409 SOLICITACAO_JA_APROVADA`;
      aprovar recusada → `409 SOLICITACAO_RECUSADA`; aprovar cancelada → `409 RESERVA_JA_CANCELADA`.
- [x] Aprovar no instante `data + inicio` (relógio controlado) → `409 SOLICITACAO_EXPIRADA` e a linha fica `expirada`.
- [x] Recusar com motivo → professor vê o motivo em `GET /reservas/minhas`; o horário fica livre na hora.
- [x] Série de 14 pendentes, `recusar_ids` com 2 → 12 `aprovada`, 2 `recusada` com motivo; `aprovadas_ids` e
      `recusadas_ids` corretos; `grupo.ocorrencias_pendentes == 0`.
- [x] Série com a 1ª data já vencida → ela vira `expirada` e não aparece nas listas; as outras são decididas.
- [x] `recusar_ids` com id de outro grupo → `422 RESERVA_FORA_DO_GRUPO` e nada muda.
- [x] Sala desativada depois do pedido → aprovar `422 SALA_INATIVA`; recusar funciona.
- [x] Professor em qualquer rota de decisão → `403`; sem token → `401`.
- [x] Concorrência: aprovar a série enquanto outro professor tenta criar sobre uma data dela (threads, como os testes
      de concorrência atuais) → sem `500`, sem *deadlock* no log; o professor recebe `409`.

## Comments

### Forge, rodada 6 (2026-11-29)
`backend/app/services/aprovacao.py`: `aprovar` (trava da sala → linha), `recusar` (só a linha), `aprovar_grupo` com `recusar_ids` (422 VALIDACAO/RESERVA_FORA_DO_GRUPO antes de gravar; sala/conta inativa → 422 sem gravar nada) e `recusar_grupo`; resposta `DecisaoGrupo`. Rotas admin no router. Testes: `backend/tests/test_aprovacao_decisoes.py` (tabela de status, expiração no instante do início, série de 14 com 2 recusadas, trava da sala, concorrência aprovar × criar com conferência de `pg_stat_database.deadlocks`). Lacunas pequenas do contrato no ticket 90. Suíte backend: 496 passed.
