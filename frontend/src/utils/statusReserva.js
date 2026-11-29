/**
 * Status da reserva (contrato 1.5 §2.3, §2.4; ADR-0011). Rótulos fixos de interface, num lugar só.
 * O `status` que a API manda já é o **status efetivo**: o frontend nunca calcula expiração (§1.7).
 */

export const STATUS_RESERVA = {
  pendente: { rotulo: 'Aguardando aprovação', icone: '⏳' },
  aprovada: { rotulo: 'Aprovada', icone: '✓' },
  recusada: { rotulo: 'Recusada', icone: '✕' },
  expirada: { rotulo: 'Expirada', icone: '⌛' },
  cancelada: { rotulo: 'Cancelada', icone: '⊘' },
};

/** Ordem de exibição (filtros, legendas). */
export const LISTA_STATUS = ['pendente', 'aprovada', 'recusada', 'expirada', 'cancelada'];

/** Rótulo em português; status desconhecido (cliente antigo × API nova) aparece como veio. */
export const rotuloStatus = (status) => STATUS_RESERVA[status]?.rotulo ?? String(status ?? '');

/** `pendente` e `aprovada` ocupam o horário (§2.4). */
export const ocupaHorario = (status) => status === 'pendente' || status === 'aprovada';

/** Estados finais, sem transição de saída. */
export const statusFinal = (status) => status === 'recusada' || status === 'expirada' || status === 'cancelada';

/** Texto da reserva expirada em "Minhas reservas" e no detalhe. */
export const TEXTO_EXPIRADA = 'Sem resposta até o início da aula; o horário foi liberado.';

/** true quando o admin criou a reserva em nome de outro professor. */
export const reservadaPorOutro = (reserva) =>
  Boolean(reserva?.criado_por && reserva?.professor && reserva.criado_por.id !== reserva.professor.id);
