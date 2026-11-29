import { createContext, useContext } from 'react';

/**
 * Contador de solicitações pendentes do admin (GET /reservas/solicitacoes/contagem, contrato 1.5 §4.11).
 * `solicitacoes`: número do menu, ou `null` (não admin, ainda carregando ou falha: o badge some).
 * `carregado`: já houve ao menos uma resposta (ou falha) desde o login.
 * `atualizar()`: busca de novo (depois de cada decisão).
 */
export const SolicitacoesContext = createContext({ solicitacoes: null, carregado: false, atualizar: () => {} });

export const useContadorSolicitacoes = () => useContext(SolicitacoesContext);

/** "1 solicitação aguardando aprovação" / "N solicitações aguardando aprovação". */
export const textoContador = (n) =>
  `${n} ${n === 1 ? 'solicitação aguardando aprovação' : 'solicitações aguardando aprovação'}`;
