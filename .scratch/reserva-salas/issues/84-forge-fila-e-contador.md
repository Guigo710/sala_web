# 84: Fila de solicitações (filtros e ordenação) e contador de pendentes

Status: resolved
Responsável: Forge
Origem: Atlas
Prioridade: alta
Blocked by: 80, 82
Referências: contrato 1.5 §3.14 (`Solicitacao`), §4.11 (`GET /reservas/solicitacoes`, `GET /reservas/solicitacoes/contagem`);
ADR-0011; spec H18, H21; `backend/app/routers/reservas.py`, `backend/app/services/reservas.py`

## O que fazer
1. `GET /reservas/solicitacoes` (admin): monta os itens a partir das reservas com status efetivo `pendente`
   (`status = 'pendente' AND data + inicio > agora`, índice `ix_reservas_pendentes`):
   - avulsa (`grupo_recorrencia_id IS NULL`) → um item por reserva;
   - recorrente → um item por grupo, com as ocorrências pendentes em `reservas` (por data), `primeira_data`,
     `ultima_data`, `pendentes`, `expira_em` (menor `data + inicio`, ISO com fuso de `TZ`).
   Filtros `sala_id` (repetível), `professor_id`, `tipo`, `de`/`ate` (`ate < de` → `422 INTERVALO_INVALIDO`) e
   `ordem` = `urgencia` (padrão) | `chegada`, exatamente como o §4.11. Poucas consultas (sem N+1): uma para as
   pendentes com sala/professor/criado_por por join, agrupamento em Python é aceitável.
2. `GET /reservas/solicitacoes/contagem` (admin): `{ solicitacoes, reservas, proxima_expiracao }`, com uma ou duas
   consultas agregadas (sem montar os itens).
3. As duas rotas declaradas **antes** de `GET /reservas/{reserva_id}`; nenhuma escreve no banco.
4. Schemas Pydantic `Solicitacao` e `ContagemSolicitacoes`; `Reserva` dentro do item com o mesmo
   `pode_cancelar`/`pode_decidir` de sempre (admin: `pode_decidir: true`).

## Critérios de aceite
- [x] Uma avulsa para amanhã 07:30 e uma série que começa hoje 19:00 → `urgencia` põe a série primeiro;
      `chegada` põe primeiro a que foi criada antes.
- [x] Série com 14 ocorrências, 2 já recusadas e a 1ª vencida → item com `pendentes: 11`, `primeira_data` = a 2ª data.
- [x] Item some da fila quando todas as ocorrências são decididas, canceladas ou vencem (sem nenhuma escrita).
- [x] Filtros combinados com E; `de` sozinho e `ate` sozinho funcionam.
- [x] Contador bate com o número de itens da fila sem filtros; fila vazia → `{0, 0, null}`.
- [x] Professor → `403`; visitante → `401`.
- [x] Teste de quantidade de consultas (ou `echo` do SQL) mostrando que a fila não faz uma consulta por item.

## Comments

### Forge, rodada 6 (2026-11-29)
`GET /reservas/solicitacoes` (uma consulta, agrupamento em Python, filtros e ordens do §4.11) e `GET /reservas/solicitacoes/contagem` (uma consulta agregada), declaradas antes de `/{reserva_id}`; nenhuma escreve. Testes: `backend/tests/test_aprovacao_fila.py` (urgência × chegada, série com recusadas e 1ª vencida, filtros, contador = fila, número fixo de consultas). Suíte backend: 496 passed.
