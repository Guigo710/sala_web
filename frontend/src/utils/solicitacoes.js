/** Fila de aprovação do admin (contrato 1.5 §3.14, §4.11): filtros na URL e textos de expiração. */
import { deDataIso, paraDataIso } from './datas';

const DIA_MS = 86_400_000;
const fmtHora = new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', hour12: false });
const fmtDia = new Intl.DateTimeFormat('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' });

/**
 * "expira hoje às 19:00", "expira amanhã às 07:30", "expira em 3 dias (qui., 03/12 às 07:30)".
 * Dica pelo relógio do navegador (§1.7); quem decide é o servidor (`SOLICITACAO_EXPIRADA`).
 * `urgente`: falta menos de 24 h.
 */
export function textoExpiracao(expiraEm, agora = new Date()) {
  const fim = new Date(expiraEm);
  const falta = fim.getTime() - agora.getTime();
  const urgente = falta < DIA_MS;
  if (Number.isNaN(falta)) return { texto: '', urgente: false };
  if (falta <= 0) return { texto: 'expira agora', urgente };
  const hora = fmtHora.format(fim);
  const dias = Math.round((deDataIso(paraDataIso(fim)) - deDataIso(paraDataIso(agora))) / DIA_MS);
  if (dias <= 0) return { texto: `expira hoje às ${hora}`, urgente };
  if (dias === 1) return { texto: `expira amanhã às ${hora}`, urgente };
  return { texto: `expira em ${dias} dias (${fmtDia.format(fim)} às ${hora})`, urgente };
}

const DATA = /^\d{4}-\d{2}-\d{2}$/;
export const TIPOS_FILA = ['avulsa', 'recorrente'];

/** Lê os filtros da URL (`?sala=3&sala=5&professor=7&tipo=recorrente&de=…&ate=…&ordem=chegada`), ignorando inválidos. */
export function lerFiltrosFila(params) {
  const inteiro = (v) => (/^\d+$/.test(v || '') ? Number(v) : null);
  const tipo = params.get('tipo');
  const de = params.get('de');
  const ate = params.get('ate');
  return {
    salas: [...new Set(params.getAll('sala').map(inteiro).filter(Boolean))],
    professor: inteiro(params.get('professor')),
    tipo: TIPOS_FILA.includes(tipo) ? tipo : '',
    de: DATA.test(de || '') ? de : '',
    ate: DATA.test(ate || '') ? ate : '',
    ordem: params.get('ordem') === 'chegada' ? 'chegada' : 'urgencia',
  };
}

/** Filtros → parâmetros de `GET /reservas/solicitacoes`. O padrão (`urgencia`) não precisa ir na chamada. */
export function consultaFila(f) {
  return {
    sala_id: f.salas.length ? f.salas : undefined,
    professor_id: f.professor || undefined,
    tipo: f.tipo || undefined,
    de: f.de || undefined,
    ate: f.ate || undefined,
    ordem: f.ordem === 'chegada' ? 'chegada' : undefined,
  };
}

/** Filtros → URLSearchParams da página (só o que difere do padrão). */
export function paramsDaFila(f) {
  const p = new URLSearchParams();
  f.salas.forEach((id) => p.append('sala', String(id)));
  if (f.professor) p.set('professor', String(f.professor));
  if (f.tipo) p.set('tipo', f.tipo);
  if (f.de) p.set('de', f.de);
  if (f.ate) p.set('ate', f.ate);
  if (f.ordem === 'chegada') p.set('ordem', 'chegada');
  return p;
}

export const chaveDoItem = (item) =>
  item.tipo === 'recorrente' ? `g${item.grupo_recorrencia_id}` : `r${item.reserva_id}`;
