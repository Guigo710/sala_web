# 81: Criação com status inicial, conflito contra pendentes e expiração preguiçosa

Status: resolved
Responsável: Forge
Origem: Atlas
Prioridade: alta
Blocked by: 80
Referências: ADR-0011 ("Persistência preguiçosa", "Concorrência"); ADR-0003 adendos 1 e 2; contrato 1.5 §2.4,
§3.12, §4.3 (disponibilidade e `GET /salas` com `data`), §4.10 (regras comuns, `POST /reservas`, recorrência);
`backend/app/services/reservas.py` (`preparar_bloco`, `buscar_conflitos`, `nova_reserva`, `criar_avulsa`),
`backend/app/services/recorrencia.py`, `backend/app/services/salas.py`, `backend/app/services/apresentacao.py` (`conflito`)

## O que fazer
1. **Status inicial** em `nova_reserva`: `pendente` se `usuario` não é admin; `aprovada` se é admin (também com
   `professor_id` de outro), com `decidida_em = agora_tz()` (mesmo instante de `criado_em` é aceitável; documentar se
   usar `now()` do banco) e `decidida_por_id = usuario.id`. Vale para avulsa e para todas as ocorrências da recorrente.
2. **Conflito** (`buscar_conflitos`): reservas da sala que sobrepõem o bloco e **ocupam o horário** pelo status
   efetivo (`ocupa_horario_sql`, ticket 80). Usado na prévia (só leitura) e na confirmação/criação.
3. **Expiração preguiçosa na criação** (avulsa e `recorrencia.confirmar`), depois de `travar_sala`:
   - buscar as linhas que sobrepõem o pedido com `status IN ('pendente','aprovada')` (cru, como a restrição vê),
     trancando-as `FOR UPDATE` **em ordem de `id`**;
   - as `pendente` vencidas → `expirada` (`expirar_vencidas`), na mesma transação;
   - as demais são o conflito (`409 CONFLITO_RESERVA`); senão, `INSERT` e `commit`.
   Caso que motiva (precisa de teste): pendente 07:30–09:10 sem resposta; às 08:00 outro professor pede só a 2ª aula
   (08:20–09:10) → `201`, e a pendente fica gravada `expirada`.
4. **`Conflito.status`** (§3.12): status efetivo de quem ocupa (`pendente` | `aprovada`). Também no `409` gerado a
   partir da violação `23P01`.
5. **Disponibilidade** (`GET /salas/{id}/disponibilidade`): ocupação pelo status efetivo; `reserva.status` no item.
   **`GET /salas?data&horario_ids`**: "livre" exclui salas com pendente (não vencida) ou aprovada sobrepondo.
6. Mensagens: o `detail` do `409` continua "Sala não disponível neste horário."; nada novo para o Pixel além do
   `status` em cada conflito.

## Critérios de aceite
- [x] Professor `POST /reservas` → `201` com `status: "pendente"`, `decidida_em: null`; admin (com e sem
      `professor_id`) → `201` com `status: "aprovada"`, `decidida_por` = admin.
- [x] Recorrente do professor → todas `pendente`; do admin → todas `aprovada`.
- [x] Segundo professor no mesmo bloco de uma pendente → `409 CONFLITO_RESERVA` com `conflitos[0].status == "pendente"`;
      admin no mesmo bloco → também `409`.
- [x] Prévia: data ocupada por pendente aparece `livre: false` com o conflito `status: "pendente"`; pendente vencida não conta.
- [x] Caso das 08:00 do item 3 → `201`; a linha antiga fica `expirada` no banco. Sem a expiração (teste que a desliga
      ou confere o SQL) o `INSERT` daria `23P01`.
- [x] Disponibilidade: aula com pendente → `livre: false`, `reserva.status: "pendente"`; com pendente vencida → `livre: true`.
- [x] Testes de concorrência existentes (`test_concorrencia_*`) continuam verdes com pendentes.

## Comments

### Forge, rodada 6 (2026-11-29)
`nova_reserva`: professor → `pendente`; admin → `aprovada` com `decidida_por_id` = admin e `decidida_em = now()` do banco (mesmo instante de `criado_em`). Criação avulsa e recorrente: `travar_sala` → `liberar_vencidas_e_buscar_conflitos` (tranca por `id` as linhas do predicado, grava `expirada` nas vencidas, devolve o conflito). Prévia, disponibilidade e `GET /salas?data` usam `ocupa_horario_sql`; `Conflito.status` e `reserva.status` na disponibilidade. Testes: `backend/tests/test_aprovacao_criacao.py` (inclui o caso das 08:00 e a prova de que sem a expiração o INSERT dá 23P01). Suíte backend: 496 passed.
