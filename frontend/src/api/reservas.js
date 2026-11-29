import { api } from './cliente';

/**
 * Status efetivo da reserva (contrato 1.5 §2.4): `pendente` | `aprovada` | `recusada` | `expirada` | `cancelada`.
 * Nos filtros também valem `todas` e o obsoleto `ativa` (= pendente + aprovada; não usar).
 * @typedef {'pendente'|'aprovada'|'recusada'|'expirada'|'cancelada'|'todas'} StatusFiltro
 */

/**
 * POST /reservas (§4.10): reserva avulsa → `201 Reserva`.
 * Professor → `status: "pendente"` (solicitação); admin → `status: "aprovada"`. O texto da interface vem do
 * `status` da resposta, não do papel.
 * @param {{sala_id: number, data: string, horario_ids: number[], observacao?: string, professor_id?: number}} dados
 */
export const criarReserva = (dados) => api.post('/reservas', dados);

/** POST /reservas/recorrentes/previa: não grava nada. Conflitos trazem `status` (pendente/aprovada). */
export const previaRecorrencia = (dados) => api.post('/reservas/recorrentes/previa', dados);

/** POST /reservas/recorrentes → { grupo, reservas } (todas `pendente` para professor, `aprovada` para admin). */
export const criarReservaRecorrente = (dados) => api.post('/reservas/recorrentes', dados);

/**
 * GET /reservas (agenda pública). Exatamente um modo de período: `mes`, `data` ou `de`+`ate`.
 * Sem `status`: pendente + aprovada (o que ocupa o horário).
 * @param {{mes?: string, data?: string, de?: string, ate?: string, sala_id?: number[]|number,
 *   professor_id?: number, status?: StatusFiltro|StatusFiltro[]}} params
 */
export const listarReservas = (params) => api.get('/reservas', params);

/**
 * GET /reservas/minhas. Sem `status`: tudo menos `cancelada` (padrão 1.5).
 * @param {{periodo?: 'futuras'|'passadas'|'todas', status?: StatusFiltro|StatusFiltro[]}} params
 */
export const listarMinhasReservas = ({ periodo, status } = {}) =>
  api.get('/reservas/minhas', { periodo, status });

export const obterReserva = (id) => api.get(`/reservas/${id}`);

/** GET /reservas/grupos/{grupo_id} → { grupo, reservas } */
export const obterGrupoRecorrencia = (grupoId) => api.get(`/reservas/grupos/${grupoId}`);

/** POST /reservas/{id}/cancelar → Reserva. Vale para `aprovada` e para solicitação `pendente`. */
export const cancelarReserva = (id, motivo) =>
  api.post(`/reservas/${id}/cancelar`, motivo ? { motivo } : {});

/** POST /reservas/grupos/{grupo_id}/cancelar → { grupo_recorrencia_id, canceladas, reservas_ids } */
export const cancelarGrupoRecorrencia = (grupoId, motivo) =>
  api.post(`/reservas/grupos/${grupoId}/cancelar`, motivo ? { motivo } : {});

// ---------- aprovação (admin, §4.11) ----------

/**
 * GET /reservas/solicitacoes → Solicitacao[] (§3.14), fila de aprovação.
 * @param {{sala_id?: number[]|number, professor_id?: number, tipo?: 'avulsa'|'recorrente',
 *   de?: string, ate?: string, ordem?: 'urgencia'|'chegada'}} params
 */
export const listarSolicitacoes = (params = {}) => api.get('/reservas/solicitacoes', params);

/** GET /reservas/solicitacoes/contagem → { solicitacoes, reservas, proxima_expiracao } */
export const contarSolicitacoes = () => api.get('/reservas/solicitacoes/contagem');

/** POST /reservas/{id}/aprovar (avulsa ou uma ocorrência) → Reserva */
export const aprovarReserva = (id) => api.post(`/reservas/${id}/aprovar`);

/** POST /reservas/{id}/recusar → Reserva. Motivo opcional (≤ 200); vazio = sem motivo. */
export const recusarReserva = (id, motivo) => {
  const m = typeof motivo === 'string' ? motivo.trim() : '';
  return api.post(`/reservas/${id}/recusar`, m ? { motivo: m } : {});
};

/**
 * POST /reservas/grupos/{grupo_id}/aprovar → DecisaoGrupo { grupo, reservas, aprovadas_ids, recusadas_ids }.
 * Sem `recusarIds`: aprova todas as pendentes. Com `recusarIds`: recusa essas (com `motivo`) e aprova o resto.
 * @param {number} grupoId
 * @param {{recusarIds?: number[], motivo?: string}} [opcoes]
 */
export const aprovarGrupo = (grupoId, { recusarIds, motivo } = {}) => {
  const corpo = {};
  if (recusarIds?.length) {
    corpo.recusar_ids = recusarIds;
    const m = typeof motivo === 'string' ? motivo.trim() : '';
    if (m) corpo.motivo = m;
  }
  return api.post(`/reservas/grupos/${grupoId}/aprovar`, corpo);
};

/** POST /reservas/grupos/{grupo_id}/recusar → DecisaoGrupo (aprovadas_ids vazio). */
export const recusarGrupo = (grupoId, motivo) => {
  const m = typeof motivo === 'string' ? motivo.trim() : '';
  return api.post(`/reservas/grupos/${grupoId}/recusar`, m ? { motivo: m } : {});
};
