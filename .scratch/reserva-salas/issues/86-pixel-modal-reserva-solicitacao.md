# 86: Modal de reserva e recorrência: textos de solicitação e conflitos "aguardando aprovação"

Status: resolved
Responsável: Pixel
Origem: Atlas
Prioridade: alta
Blocked by: 85 (rótulos/etiqueta e mock)
Referências: contrato 1.5 §3.12 (`Conflito.status`), §4.10 (`POST /reservas`, recorrência: status inicial); spec H06, H07, H17;
`frontend/src/components/ModalReserva.jsx` (hoje `avisar("Reserva criada: …")`), `PreviaRecorrencia.jsx`,
`ListaConflitos.jsx`, `SeletorAulas.jsx`

## O que fazer
1. **Texto pelo `status` da resposta** (não pelo papel do usuário):
   - avulsa `pendente`: aviso "Solicitação enviada, aguardando aprovação: {sala}, {data longa}, {início}–{fim}." e,
     no modal ou no aviso, "O horário fica reservado para você até a coordenação responder. Acompanhe em Minhas
     reservas." com link para `/minhas-reservas?status=pendente`;
   - avulsa `aprovada` (admin): "Reserva confirmada: …";
   - recorrente: "Solicitação enviada para N datas, aguardando aprovação." × "N reservas confirmadas.".
2. **Rótulos dos botões e títulos** para o professor: "Solicitar reserva" / "Enviar solicitação" (admin continua
   "Reservar" / "Confirmar reserva"). Na prévia da recorrência, botão "Solicitar N datas livres" para o professor.
3. **Conflitos** (`ListaConflitos`, prévia): conflito com `status: "pendente"` mostra a etiqueta "Aguardando aprovação"
   e o texto "horário segurado por outra solicitação"; com `aprovada`, como hoje. Nunca RM.
4. **Seletor de aulas**: aulas ocupadas por pendente (disponibilidade com `reserva.status === "pendente"`) aparecem
   desabilitadas com "Aguardando aprovação · {nome}" em vez de só "Ocupada · {nome}".
5. Admin reservando em nome de professor: aviso deixa claro que já entra aprovada ("Reserva confirmada em nome de …").

## Critérios de aceite
- [ ] Vitest (`ModalReserva.test.jsx`): resposta `pendente` → aviso com "Solicitação enviada, aguardando aprovação";
      resposta `aprovada` → "Reserva confirmada".
- [ ] Vitest: `409` com conflito `pendente` mostra "Aguardando aprovação" na lista de conflitos.
- [ ] Prévia: data ocupada por pendente aparece em conflito com a etiqueta certa; o texto do botão muda por papel.
- [ ] Textos revisados contra o glossário ("solicitação", "aguardando aprovação", sem "booking"/"agendamento").

## Resolução (Pixel, rodada 6)
- Texto pelo `status` da resposta (`src/utils/mensagensReserva.js`): "Solicitação enviada, aguardando aprovação: …"
  com "O horário fica reservado para você até a coordenação responder. Acompanhe em Minhas reservas." e link para
  `/minhas-reservas?status=pendente` (aviso de 12 s); "Reserva confirmada: …" / "Reserva confirmada em nome de …";
  recorrência "Solicitação enviada para N datas, aguardando aprovação." × "N reservas confirmadas.".
- Professor: título "Solicitar reserva", botão "Enviar solicitação", nota no formulário, prévia "Solicitar N datas
  livres"; admin continua "Nova reserva"/"Reservar"/"Reservar só as livres selecionadas (N)". Botões de entrada na
  agenda, no detalhe do ambiente e em "Minhas reservas" seguem o papel.
- `ListaConflitos`/prévia: conflito `pendente` com etiqueta "Aguardando aprovação" e "horário segurado por outra
  solicitação"; título do alerta "Horário aguardando aprovação de outra solicitação" quando todos são pendentes.
  `SeletorAulas`: "Aguardando aprovação · {nome}", desabilitada, listrada. Nunca RM.
- Vitest: `ModalReserva.test.jsx` (+7 testes; os antigos ajustados aos rótulos novos).
- Atenção Sentinela (ticket 89): `e2e/reservas.spec.js` usa os rótulos antigos ("Nova reserva", "Reservar",
  "Reserva criada:", "Reserva semanal criada:") e precisa ser atualizado.
