# 82: `Reserva` 1.5, filtros de status, "Minhas reservas" e cancelamento de pendente

Status: resolved
Responsável: Forge
Origem: Atlas
Prioridade: alta
Blocked by: 80
Referências: contrato 1.5 §2.4, §3.11, §3.13, §4.7 (`DELETE /professores`), §4.10 (`GET /reservas`,
`GET /reservas/minhas`, cancelar, cancelar grupo), §5; `backend/app/services/apresentacao.py`,
`backend/app/schemas/reservas.py`, `backend/app/routers/reservas.py` (`StatusFiltro`), `backend/app/services/reservas.py`,
`backend/app/services/professores.py`

## O que fazer
1. **Schema `Reserva`** (§3.11): `status` = status efetivo; campos novos `criado_por`, `decidida_em`,
   `decidida_por`, `motivo_recusa`, `pode_decidir`; `motivo_recusa` só preenchido quando o usuário do token é o dono
   ou admin (visitante e outros professores: `null`). Um único `referencia = agora()` por resposta (como hoje em
   `apresentacao.reservas`), para o status, `pode_cancelar` e `pode_decidir` da mesma lista serem coerentes.
2. **`pode_cancelar`** (significado novo, §3.11) e **`pode_decidir`** (admin e status efetivo `pendente`).
3. **`GrupoRecorrencia`**: `ocorrencias_ativas` = pendentes + aprovadas (efetivas); novos `ocorrencias_pendentes`,
   `ocorrencias_aprovadas`.
4. **Filtro `status`** em `GET /reservas` e `GET /reservas/minhas`: repetível (`list[...]`), valores
   `pendente|aprovada|recusada|expirada|cancelada|todas|ativa`; padrões: agenda = pendente + aprovada; minhas = tudo
   menos `cancelada`. Usa `filtro_status` (ticket 80). Valor desconhecido → `422 VALIDACAO`.
5. **Cancelamento** (`POST /reservas/{id}/cancelar`): tabela de status do §4.10 — cancela `pendente` e `aprovada`;
   `expirada` → grava `expirada` se estava `pendente`, `commit`, e `409 SOLICITACAO_EXPIRADA`; `recusada` →
   `409 SOLICITACAO_RECUSADA`; `cancelada` → `409 RESERVA_JA_CANCELADA`; `RESERVA_JA_INICIADA` só para professor em
   `aprovada`. Manter o `FOR UPDATE` da linha (sem trava de sala).
6. **Cancelar grupo**: ocorrências com status efetivo `pendente` ou `aprovada` e `data + inicio > agora`, trancadas
   por `id`.
7. **`DELETE /professores/{id}`**: `decidida_por_id` também conta para `409 PROFESSOR_COM_RESERVAS`.
8. Códigos novos no módulo de erros/constantes: `SOLICITACAO_EXPIRADA`, `SOLICITACAO_RECUSADA`,
   `SOLICITACAO_JA_APROVADA` (usado no ticket 83), com as mensagens do contrato.

## Critérios de aceite
- [x] `GET /reservas?mes=...` sem `status` lista pendentes e aprovadas e não lista recusadas/expiradas/canceladas;
      `status=expirada` lista a pendente vencida ainda gravada `pendente`; `status=ativa` = pendente + aprovada.
- [x] `GET /reservas/minhas` padrão mostra a recusada com `motivo_recusa`; o mesmo id em `GET /reservas/{id}` sem
      token ou com token de outro professor mostra `motivo_recusa: null`.
- [x] `pode_cancelar`/`pode_decidir` por perfil (visitante, dono, outro professor, admin) × status, em teste
      parametrizado.
- [x] Professor cancela a própria pendente → `200 cancelada` e o horário fica livre (outro professor consegue pedir).
- [x] Cancelar pendente vencida → `409 SOLICITACAO_EXPIRADA` e a linha fica `expirada` no banco; recusada → `409 SOLICITACAO_RECUSADA`.
- [x] Nenhum `GET` emite `UPDATE` (teste que conta as instruções, ou confere que a linha vencida continua `pendente`
      no banco depois de várias leituras).

## Comments

### Forge, rodada 6 (2026-11-29)
`Reserva` 1.5 (status efetivo, `criado_por`, `decidida_*`, `motivo_recusa` só dono/admin, `pode_cancelar`/`pode_decidir` com um `agora` por resposta, calculado no router e passado ao service e à apresentação). Filtro `status` repetível com os padrões do contrato. Cancelamento pela tabela do §4.10 (`SOLICITACAO_EXPIRADA` grava `expirada` e faz commit). Cancelar grupo por status efetivo, linhas por `id`. `decidida_por_id` conta na exclusão de professor (pré-checagem e FK). Testes: `backend/tests/test_aprovacao_leitura.py` (inclui o teste que escuta o SQL e confirma que nenhum GET escreve). Suíte backend: 496 passed.
