import { Navigate } from 'react-router';
import Carregando from '../../components/Carregando';
import { useContadorSolicitacoes } from '../../components/solicitacoes';

/** `/admin`: vai para a fila quando há solicitações pendentes; senão, para os ambientes (ticket 88). */
export default function AdminInicio() {
  const { solicitacoes, carregado } = useContadorSolicitacoes();
  if (!carregado) return <Carregando />;
  return <Navigate to={solicitacoes > 0 ? 'solicitacoes' : 'ambientes'} replace />;
}
