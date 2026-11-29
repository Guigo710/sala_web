import { formatarDataLonga } from './datas';
import { plural } from './formatacao';

/**
 * Texto do sucesso pelo `status` da resposta (contrato 1.5 §4.10), não pelo papel de quem pediu:
 * `pendente` → solicitação enviada; `aprovada` → reserva confirmada (com "em nome de" quando o admin
 * reservou para outro professor).
 * @returns {{texto: string, pendente: boolean}}
 */
export function mensagemCriacao(reservas, usuario) {
  const lista = Array.isArray(reservas) ? reservas : [reservas];
  const r = lista[0];
  const pendente = lista.length > 0 && lista.every((x) => x.status === 'pendente');
  const emNome = r?.professor && usuario && r.professor.id !== usuario.id ? ` em nome de ${r.professor.nome}` : '';
  if (!Array.isArray(reservas)) {
    const quando = `${r.sala.nome}, ${formatarDataLonga(r.data)}, ${r.inicio}–${r.fim}`;
    if (pendente) return { pendente, texto: `Solicitação enviada, aguardando aprovação: ${quando}.` };
    return { pendente, texto: `Reserva confirmada${emNome}: ${quando}.` };
  }
  const n = lista.length;
  if (pendente) return { pendente, texto: `Solicitação enviada para ${plural(n, 'data', 'datas')}, aguardando aprovação.` };
  return { pendente, texto: `${plural(n, 'reserva confirmada', 'reservas confirmadas')}${emNome}.` };
}
