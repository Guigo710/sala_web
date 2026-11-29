# 85: Status novos na camada de API, nos mocks e em "Minhas reservas"

Status: ready-for-agent
Responsável: Pixel
Origem: Atlas
Prioridade: alta (base dos tickets 86 a 88)
Blocked by: (nenhum para o mock; a integração real depende de 80 e 82)
Referências: contrato 1.5 §2.3 (rótulos), §2.4, §3.11, §3.13, §4.10 (`GET /reservas/minhas`, cancelar); spec H08, H22, H23;
`frontend/src/api/reservas.js`, `frontend/src/api/mock/servidor.js`, `frontend/src/api/mock/dados.js`,
`frontend/src/pages/MinhasReservas.jsx`, `frontend/src/components/DetalheReserva.jsx`, `frontend/src/components/DialogoCancelar.jsx`

## Contexto
O status `ativa` some. A reserva do professor nasce `pendente` ("Aguardando aprovação"); o admin aprova ou recusa
(com motivo opcional); sem resposta até o início da aula ela fica `expirada`. O professor pode cancelar a própria
pendente. A API manda o **status efetivo**: o frontend nunca calcula expiração por conta própria (só dica, §1.7).

## O que fazer
1. **Rótulos e aparência de status num lugar só** (ex.: `src/utils/statusReserva.js` + componente `EtiquetaStatus`):
   `pendente` → "Aguardando aprovação", `aprovada` → "Aprovada", `recusada` → "Recusada", `expirada` → "Expirada",
   `cancelada` → "Cancelada"; uma classe CSS por status, com contraste AA e sem depender só de cor (texto sempre
   visível; ícone opcional). Usado também pelos tickets 86 a 88.
2. **API** (`api/reservas.js`): `status` aceita lista (parâmetro repetido); JSDoc com os valores novos. Funções novas
   para o ticket 88: `listarSolicitacoes(params)`, `contarSolicitacoes()`, `aprovarReserva(id)`,
   `recusarReserva(id, motivo)`, `aprovarGrupo(grupoId, { recusarIds, motivo })`, `recusarGrupo(grupoId, motivo)`.
3. **Mock** (`api/mock/*`): status efetivo (pendente vencida = expirada na leitura), status inicial por papel,
   conflito contra pendentes com `status`, campos novos da `Reserva` (`criado_por`, `decidida_*`, `motivo_recusa` só
   para dono/admin, `pode_decidir`), contagens do grupo, rotas do §4.11. Dados de exemplo com pelo menos uma de cada
   status e uma série parcialmente recusada.
4. **"Minhas reservas"**:
   - filtro "Situação" com: "Todas menos canceladas" (padrão, sem `status`), "Aguardando aprovação", "Aprovadas",
     "Recusadas", "Expiradas", "Canceladas", "Todas"; `?status=` inválido na URL cai no padrão (como hoje);
   - cada item mostra a `EtiquetaStatus`; recusada mostra "Motivo: …" quando houver; expirada mostra "Sem resposta até
     o início da aula; o horário foi liberado."; aprovada pelo admin em nome do professor mostra "Reservada por
     {criado_por.nome}" quando `criado_por.id !== professor.id`;
   - botão "Cancelar solicitação" na pendente e "Cancelar reserva" na aprovada, ambos pelo `pode_cancelar`;
     a confirmação da pendente diz que o horário será liberado;
   - "Cancelar série" (`DialogoCancelar`) conta pendentes **e** aprovadas futuras (estimativa; vale a `canceladas` da resposta);
   - erros `409 SOLICITACAO_EXPIRADA` / `SOLICITACAO_RECUSADA` → mostrar o `detail` e recarregar a lista.
5. **`DetalheReserva`**: trocar o teste `status === 'ativa'` por `pode_cancelar`/status novos; mostrar etiqueta,
   `decidida_por`/`decidida_em` ("Aprovada por … em …") e motivo da recusa quando vier.

## Critérios de aceite
- [ ] Nenhum `'ativa'` restante em `frontend/src` fora de comentário sobre compatibilidade (`grep`).
- [ ] Vitest: "Minhas reservas" mostra as cinco etiquetas, o motivo da recusa, o texto da expirada e o botão certo por status.
- [ ] Vitest: cancelar uma pendente chama `POST /reservas/{id}/cancelar` e a lista recarrega; `409 SOLICITACAO_EXPIRADA`
      mostra o `detail`.
- [ ] Mock: professor cria → `pendente`; admin cria → `aprovada`; pendente cujo início passou aparece `expirada`.
- [ ] `npm run lint` e `npm test` verdes.
