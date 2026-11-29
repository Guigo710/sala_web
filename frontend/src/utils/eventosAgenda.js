import { clarear } from './cores';
import { corDoTipo } from './formatacao';
import { rotuloStatus } from './statusReserva';

/** Texto escuro do evento pendente (sobre o fundo claro): contraste AA com qualquer cor de tipo. */
export const TEXTO_EVENTO_PENDENTE = '#1c2430';
/** Quanto da cor do tipo entra no fundo claro do evento pendente. */
export const PROPORCAO_FUNDO_PENDENTE = 0.22;

/**
 * `Reserva` → evento do FullCalendar (contrato 1.5 §3.11).
 * - Aprovada: fundo cheio na cor do tipo de ambiente, texto branco.
 * - Pendente: fundo claro na cor do tipo, listras e borda tracejada na cor do tipo (CSS `.evento-pendente`),
 *   texto escuro e "Aguardando aprovação" no título e no conteúdo: a cor nunca é o único sinal.
 * Só o nome do professor (`PessoaResumo`): a API nunca manda RM.
 */
export function paraEvento(r) {
  const cor = corDoTipo(r.sala.tipo);
  const pendente = r.status === 'pendente';
  const base = `${r.sala.nome} · ${r.professor.nome}`;
  return {
    id: String(r.id),
    title: pendente ? `${base} (${rotuloStatus('pendente')})` : base,
    start: `${r.data}T${r.inicio}`,
    end: `${r.data}T${r.fim}`,
    backgroundColor: pendente ? clarear(cor, PROPORCAO_FUNDO_PENDENTE) : cor,
    borderColor: cor,
    textColor: pendente ? TEXTO_EVENTO_PENDENTE : '#fff',
    classNames: [pendente ? 'evento-pendente' : 'evento-aprovado'],
    extendedProps: { reserva: r },
  };
}
