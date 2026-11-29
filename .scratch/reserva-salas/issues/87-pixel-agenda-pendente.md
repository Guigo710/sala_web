# 87: Agenda e disponibilidade: aparência de solicitação pendente

Status: ready-for-agent
Responsável: Pixel
Origem: Atlas
Prioridade: média
Blocked by: 85
Referências: contrato 1.5 §2.4, §3.11, §4.3 (disponibilidade: `reserva.status`), §4.10 (`GET /reservas`: padrão
pendente + aprovada); spec H24; `frontend/src/pages/Agenda.jsx` (eventos), `frontend/src/components/DisponibilidadeDia.jsx`,
`frontend/src/components/DetalheReserva.jsx`, `frontend/src/styles/global.css`

## O que fazer
1. **Agenda**: `GET /reservas` sem `status` já traz pendentes e aprovadas. Evento `pendente`:
   - aparência diferente da aprovada sem perder a cor do tipo de ambiente: por exemplo fundo claro/hachurado com borda
     tracejada na cor do tipo, ou opacidade reduzida + listras (CSS puro, plugins gratuitos do FullCalendar);
   - texto acessível: o `title` e o conteúdo do evento incluem "Aguardando aprovação" (ex.: "⏳" visual com
     `aria-hidden` + texto para leitor de tela);
   - nunca RM (só `professor.nome`, que já é o que a API manda).
2. **Legenda** da agenda ganha "Aguardando aprovação" e "Aprovada" ao lado das cores de tipo.
3. **`DetalheReserva`** (popup do evento): etiqueta de status; para admin com `pode_decidir`, botões "Aprovar" e
   "Recusar…" (reusa o diálogo de recusa do ticket 88) e link "Ver na fila".
4. **`DisponibilidadeDia`**: aula com `reserva.status === "pendente"` mostra "Aguardando aprovação · {nome}" com a
   mesma aparência da agenda; aprovada continua "Ocupada · {nome}".
5. Depois de criar/cancelar/decidir, a agenda recarrega o período (já existe para criar/cancelar; incluir decisões).

## Critérios de aceite
- [ ] Vitest: função que monta o evento a partir da `Reserva` gera classe e texto diferentes para `pendente` e `aprovada`.
- [ ] Contraste AA do texto do evento pendente sobre o fundo (conferir com a ferramenta do navegador; anotar no ticket).
- [ ] Visitante vê a pendente (nome, sala, horário, "Aguardando aprovação"), sem RM e sem botões.
- [ ] Admin aprova pelo popup e o evento muda de aparência sem recarregar a página inteira.
