# 89: Verificação da rodada 6: aprovação de reservas, expiração sem worker e segurança

Status: ready-for-agent
Responsável: Sentinela
Origem: Atlas
Prioridade: alta
Blocked by: 80, 81, 82, 83, 84, 85, 86, 87, 88
Referências: ADR-0011; ADR-0003 adendos 1 e 2; contrato 1.5 (§2, §2.4, §3.11–§3.14, §4.10, §4.11, §5, §6);
spec RN04, RN07, RN10, RN11; `.github/workflows/ci.yml`; `frontend/e2e/reservas.spec.js`

## O que verificar

### 1. Backend (pytest, Postgres real)
- Migration 0004 num banco com dados da 1.4 (reservas `ativa`/`cancelada`, grupos, fotos): upgrade, contagens antes ×
  depois, nenhuma `ativa` restante; downgrade e upgrade de novo.
- Restrição de exclusão direto no banco: `pendente`×`pendente`, `pendente`×`aprovada` bloqueiam; `recusada`,
  `expirada`, `cancelada` não. CHECKs `ck_reservas_decisao` e `ck_reservas_cancelamento` por status.
- **Expiração** com relógio controlado, na fronteira exata (`agora == data + inicio`): leitura mostra `expirada` e não
  escreve; criação sobreposta a uma pendente vencida (caso 07:30–09:10 × 08:20) grava `expirada` e cria; aprovar,
  recusar e cancelar vencida → `409 SOLICITACAO_EXPIRADA` com a linha gravada `expirada`.
- Tabela completa de transições (§4.10 cancelar, §4.11 aprovar/recusar) em teste parametrizado: perfil × status × rota.
- Série: aprovar tudo, recusar tudo, `recusar_ids` parcial, ids de outro grupo, série com datas vencidas/canceladas.
- Fila e contador: ordenação `urgencia`/`chegada`, filtros, item some sem escrita; contador = itens da fila.
- **Concorrência** (threads, como `test_concorrencia_*`): N professores pedindo o mesmo bloco → exatamente 1 `201`
  (pendente) e N−1 `409`; aprovar série × criação sobre a mesma sala; recusar × criação; nenhum `500` e nenhum
  "deadlock detected" no log do Postgres em 30 execuções.
- Nenhuma rota `GET` emite `INSERT/UPDATE/DELETE` (ex.: evento `before_cursor_execute` durante as leituras).

### 2. Segurança
- Professor em todas as rotas do §4.11 → `403`; IDOR: professor aprovando/recusando a própria pendente → `403`;
  professor cancelando pendente de outro → `403`.
- `motivo_recusa` nunca vazado: `GET /reservas`, `GET /reservas/{id}`, `GET /reservas/grupos/{id}`, disponibilidade e
  conflitos, como visitante e como outro professor → `null`/ausente.
- Agenda pública e fila: nenhum RM em nenhuma resposta (busca pelo RM dos professores de teste no corpo).
- Professor não consegue criar já `aprovada` (campos extras como `status`, `decidida_por_id` no corpo são ignorados
  ou recusados; nunca gravados).
- Abuso aceito e registrado: um professor pode segurar muitos horários com solicitações (ADR-0011, consequências);
  medir quanto tempo leva uma série de 20 datas e confirmar que o admin recusa tudo com um clique.

### 3. Frontend
- Vitest dos tickets 85 a 88 verdes; nenhum `setInterval` de contador (`grep`).
- **E2E** (Playwright, sistema real), atualizar `reservas.spec.js` e criar `aprovacao.spec.js`:
  1. professor solicita 2 aulas → aviso "Solicitação enviada, aguardando aprovação"; agenda mostra o evento pendente;
  2. outro professor tenta o mesmo bloco → conflito "Aguardando aprovação";
  3. admin vê o contador = 1, aprova na fila → contador some; professor vê "Aprovada" em "Minhas reservas";
  4. professor solicita série; admin recusa 2 datas com motivo e aprova o resto; professor vê o motivo nas 2;
  5. professor cancela a própria pendente e o horário fica livre;
  6. admin reserva em nome de professor → já aparece aprovada.
  Os testes antigos que esperavam reserva confirmada direto passam a aprovar pelo admin (ou criar como admin).

### 4. CI e publicação
- Job E2E com a migration 0004 e o seed; tudo verde.
- Ordem de publicação (ADR-0009): API primeiro; conferir que o frontend **antigo** contra a API nova não quebra a
  agenda (`status=ativa` aceito) e que só "Minhas reservas" mostra status desconhecido por alguns minutos; anotar no
  ticket. Se for pior que isso, abrir ticket ao Atlas para o guia `docs/publicacao.md`.

## Critérios de aceite
- [ ] Itens 1 a 4 conferidos, com evidências nos comentários (saídas, testes novos).
- [ ] Achados abertos como tickets ao responsável (Forge/Pixel) ou ao Atlas (contrato/ADR).
