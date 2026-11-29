import { textoContador, useContadorSolicitacoes } from './solicitacoes';

/**
 * Número de solicitações pendentes ao lado de um link do menu do admin. Some com 0 ou sem dado.
 * O número é visual; o leitor de tela ouve "N solicitações aguardando aprovação".
 */
export default function BadgeSolicitacoes() {
  const { solicitacoes } = useContadorSolicitacoes();
  if (!solicitacoes) return null;
  return (
    <span className="badge-contador" aria-label={textoContador(solicitacoes)} role="img">
      <span aria-hidden="true">{solicitacoes > 99 ? '99+' : solicitacoes}</span>
    </span>
  );
}
