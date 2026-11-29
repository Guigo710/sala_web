# 80: Migration `0004_aprovacao_reservas`, modelo e status efetivo

Status: resolved
Responsável: Forge
Origem: Atlas
Prioridade: alta (base de toda a rodada 6)
Blocked by: (nenhum)
Referências: ADR-0011; ADR-0003 (adendos 1 e 2); contrato 1.5 §2, §2.1, §2.3, §2.4; spec RN10, RN11;
`backend/app/models/reserva.py`, `backend/alembic/versions/`, `backend/app/services/reservas.py`, `backend/app/core/tempo.py`

## Contexto
Rodada 6: o pedido do professor vira solicitação (`pendente`) que o admin aprova. O status `ativa` some. A restrição
de exclusão passa a cobrir `pendente` e `aprovada`. Como o predicado não pode usar `now()` e não há worker (Render
dorme), a expiração é calculada na leitura (**status efetivo**) e só gravada quando atrapalha uma escrita.
Este ticket cria a base (banco, modelo e a regra do status efetivo num lugar só); os tickets 81 a 84 a usam.

## O que fazer
1. **Migration `0004_aprovacao_reservas`** exatamente como o §2 do contrato (uma transação):
   - colunas `decidida_em timestamptz`, `decidida_por_id integer FK professores RESTRICT`, `motivo_recusa varchar(200)`;
   - `UPDATE reservas SET status = 'aprovada' WHERE status = 'ativa'`; `DEFAULT 'pendente'`;
   - recriar `reservas_status_check`, `ck_reservas_cancelamento`, `ck_reservas_decisao` (texto no §2.1) e
     `ex_reservas_sem_sobreposicao ... WHERE (status IN ('pendente','aprovada'))`;
   - índice parcial `ix_reservas_pendentes (data, inicio) WHERE status = 'pendente'`;
   - `downgrade` como descrito no §2 (pendente/aprovada → ativa; recusada/expirada → cancelada preenchendo
     `cancelada_em`/`cancelada_por_id`/`motivo_cancelamento`; restrições antigas; remove colunas e índice).
2. **Modelo** `Reserva`: `STATUS_RESERVA` com os 5 valores; constantes `STATUS_OCUPAM = ("pendente", "aprovada")`;
   colunas novas; relacionamento `decidida_por` (joined) e `criado_por` (joined, se ainda não houver);
   `ExcludeConstraint(..., where=text("status IN ('pendente','aprovada')"))`; índice parcial; CHECKs iguais à migration
   (o `alembic check`/autogenerate não deve mostrar diferença).
3. **Status efetivo num lugar só** (ex.: `app/services/status_reserva.py`, módulo pequeno e testável):
   - `status_efetivo(r, agora) -> str` (Python, para objetos);
   - `status_efetivo_sql(agora)` → expressão `CASE` (SQLAlchemy) para filtros e contagens;
   - `filtro_status(valores, agora)` → condição SQL para uma lista de status efetivos (inclui `expirada` =
     `status='expirada' OR (status='pendente' AND data + inicio <= agora)`; `pendente` =
     `status='pendente' AND data + inicio > agora`); aceita `todas` e o sinônimo obsoleto `ativa` (= pendente + aprovada);
   - `ocupa_horario_sql(agora)` = `status = 'aprovada' OR (status = 'pendente' AND data + inicio > agora)`;
   - `expirar_vencidas(db, linhas, agora)`: grava `expirada` nas linhas `pendente` vencidas já trancadas (sem commit).
   "Agora" vem de `app.core.tempo.agora()` (naive local, como em `DATA_PASSADA`). Nenhum outro módulo compara
   `Reserva.status == "pendente"` cru (deixar um comentário no módulo dizendo isso).
4. Trocar **todo** uso de `"ativa"` no backend (`grep -rn "ativa" backend/app`; hoje em `apresentacao.py`,
   `reservas.py`, `salas.py`, `routers/reservas.py`, `models/reserva.py`) pela regra nova, mesmo que a lógica completa
   de cada rota venha nos tickets 81 a 84. Ao fim deste ticket a suíte existente roda: ajustar os testes que
   esperavam `"ativa"` (reserva criada por professor agora é `"pendente"`, por admin `"aprovada"`).
5. `backend/README.md`: uma linha sobre o status efetivo e a migration 0004.

## Critérios de aceite
- [x] `alembic upgrade head` num banco com reservas `ativa` e `cancelada` → viram `aprovada` e `cancelada`, com
      `decidida_*` nulos; `alembic downgrade -1` volta ao esquema 0003 sem erro (inclusive com linhas `pendente`,
      `recusada` e `expirada` criadas depois do upgrade).
- [x] No banco: duas linhas `pendente` sobrepostas na mesma sala → `23P01`; `pendente` + `aprovada` → `23P01`;
      `recusada`/`expirada`/`cancelada` não bloqueiam. `recusada` sem `decidida_em` → viola `ck_reservas_decisao`.
- [x] Testes unitários de `status_efetivo` e de `filtro_status` na fronteira (`agora == data + inicio` já é `expirada`;
      um segundo antes, `pendente`), com o relógio controlado como nos testes atuais.
- [x] A busca pelo literal `ativa` entre aspas em `backend/app` só encontra o sinônimo obsoleto do filtro.
- [x] Suíte backend verde.

## Comments

### Forge, rodada 6 (2026-11-29)
Migration `backend/alembic/versions/0004_aprovacao_reservas.py` (upgrade/downgrade como o §2); modelo com `STATUS_OCUPAM`, colunas, `criado_por`/`decidida_por` (joined), CHECKs, exclusão e índice parcial iguais (`alembic check`: nenhuma diferença). Regra única em `backend/app/services/status_reserva.py` (`status_efetivo`, `status_efetivo_sql`, `filtro_status`, `ocupa_horario_sql`, `expirar_vencidas`). Testes: `backend/tests/test_aprovacao_status.py` (migration com dados nos dois sentidos, restrições no banco, fronteira do relógio, varredura do literal `ativa` e de `status ==` cru). Suíte backend: 496 passed.
