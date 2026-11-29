# 88: Admin: fila de aprovação e contador de pendentes no menu

Status: resolved
Responsável: Pixel
Origem: Atlas
Prioridade: alta
Blocked by: 85 (API e mock); integração real depende de 83 e 84
Referências: contrato 1.5 §3.14 (`Solicitacao`), §4.11 (todas as rotas e erros), §6; ADR-0011 (contador sem consulta
periódica); ADR-0009 (não manter API/Neon acordados); spec H18 a H21;
`frontend/src/App.jsx` (rotas admin), `frontend/src/pages/admin/AdminLayout.jsx`, `frontend/src/components/Cabecalho.jsx`,
`frontend/src/auth/contexto.js`

## O que fazer
1. **Página `/admin/solicitacoes`** ("Solicitações"), primeira entrada do menu do admin (e destino padrão de
   `/admin` quando houver pendentes; senão continua `ambientes`):
   - filtros: ambiente (vários), professor, tipo (avulsa/recorrente), período (de/até); ordenação "Mais urgentes
     primeiro" (padrão) / "Por ordem de chegada"; filtros na URL (`useSearchParams`), como em "Minhas reservas";
   - cada item: sala, professor, "Reservada por" quando `criado_por` ≠ `professor`, dia(s) e aulas, observação,
     `expira_em` relativo ("expira hoje às 19:00", "em 3 dias"; dica pelo relógio local, §1.7) com destaque quando
     falta menos de 24 h;
   - **avulsa**: botões "Aprovar" e "Recusar…";
   - **série**: "Aprovar série" (N datas), "Recusar série…", e "Escolher datas…" que abre a lista das ocorrências
     pendentes com caixas para marcar as que serão **recusadas** (motivo único opcional) e confirma com
     `POST /reservas/grupos/{id}/aprovar` + `recusar_ids`; o resumo antes de confirmar diz "Aprovar X, recusar Y";
   - **diálogo de recusa**: campo "Motivo (opcional, o professor verá)" com limite de 200 caracteres e contador;
   - estado vazio: "Nenhuma solicitação aguardando aprovação.";
   - depois de cada decisão: aviso ("Solicitação aprovada.", "Série aprovada: 12 datas aprovadas, 2 recusadas."),
     recarrega a fila e o contador;
   - erros `409 SOLICITACAO_EXPIRADA` / `SOLICITACAO_JA_APROVADA` / `SOLICITACAO_RECUSADA` / `RESERVA_JA_CANCELADA`:
     mostrar o `detail`, recarregar a fila (o item some ou muda); `422 SALA_INATIVA`/`PROFESSOR_INATIVO`: mostrar o
     `detail` e manter o item (o admin pode recusar); listas vazias na resposta de grupo → "Nada mais pendente nesta série."
2. **Contador no menu**: badge com `solicitacoes` de `GET /reservas/solicitacoes/contagem` no link "Admin" do
   `Cabecalho` e no item "Solicitações" do `AdminLayout`; some quando é 0; `aria-label` "N solicitações aguardando
   aprovação". Atualiza: ao entrar (login/recarga), a cada troca de rota, quando a aba volta a ficar visível
   (`visibilitychange`) e depois de cada decisão. **Sem `setInterval`/consulta periódica** (ADR-0009, ADR-0011).
   Falha do contador (rede, API dormindo) não mostra erro: só esconde o badge.
3. Só admin: o hook do contador não chama a API para professor/visitante.

## Critérios de aceite
- [ ] Vitest: fila renderiza avulsa e série; "Escolher datas…" envia `recusar_ids` corretos e `motivo`.
- [ ] Vitest: diálogo de recusa envia o motivo (ou nenhum) e limita a 200 caracteres.
- [ ] Vitest: `409 SOLICITACAO_EXPIRADA` mostra o `detail` e recarrega a fila.
- [ ] Vitest: badge aparece com o número, some com 0, não é buscado para professor; nenhum timer periódico
      (teste com relógio falso: avançar 10 min não gera chamada).
- [ ] Ordenação e filtros refletem na URL e na chamada (`ordem=chegada`, `tipo=recorrente`, ...).
- [ ] Navegação por teclado no diálogo de datas (caixas e botões focáveis, `Esc` fecha).

## Resolução (Pixel, rodada 6)
- `/admin/solicitacoes` (`src/pages/admin/AdminSolicitacoes.jsx`), primeira seção do admin; `/admin` vai para a fila
  quando há pendentes, senão para ambientes (`AdminInicio.jsx`).
- Filtros na URL (`src/utils/solicitacoes.js`): ordem (urgência/chegada), tipo, professor, de/até, ambientes (vários,
  `<details>` com caixas); só o que difere do padrão vai na URL e na chamada.
- Item: sala, professor, "Reservada por", data ou "Toda {dia}, … · N datas pendentes, de … a …", observação, pedido
  em, "expira hoje às…/amanhã às…/em N dias (…)" com destaque (borda, "!" e "Urgente:" para leitor de tela) abaixo de
  24 h. Avulsa: "Aprovar", "Recusar…"; série: "Aprovar série (N datas)", "Escolher datas…" (`DialogoDatasSerie.jsx`,
  caixas = recusar, motivo único, resumo "Aprovar X, recusar Y"), "Recusar série…".
- `DialogoRecusa` (compartilhado com o popup da agenda): "Motivo (opcional, o professor verá)", 200 caracteres,
  contador. Avisos e mensagens de série; "Nada mais pendente nesta série." com listas vazias.
- Erros: 409 de decisão → `detail` + recarrega fila e contador; 422 `SALA_INATIVA`/`PROFESSOR_INATIVO` → `detail`,
  item mantido. Foco volta ao título "Solicitações" depois que o item decidido some.
- Contador: `SolicitacoesProvider` + `BadgeSolicitacoes` (cabeçalho "Admin" e item "Solicitações"); atualiza ao entrar,
  a cada troca de rota, em `visibilitychange` (visível) e depois de cada decisão; **sem `setInterval`** (grep vazio);
  só para admin; falha esconde o badge. Nome acessível "N solicitações aguardando aprovação" (`role="img"` + `aria-label`).
- Vitest: `AdminSolicitacoes.test.jsx` (16), `SolicitacoesProvider.test.jsx` (8, inclusive relógio falso de 10 min
  sem chamada e sem `setInterval`), `utils/solicitacoes.test.js` (3).
