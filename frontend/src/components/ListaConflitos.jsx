import { formatarDataCurta } from '../utils/datas';
import EtiquetaStatus from './EtiquetaStatus';

/**
 * Lista de `Conflito` (§3.12). Com `status: "pendente"` o horário está segurado por outra solicitação,
 * aguardando aprovação; com `aprovada`, já reservado. Só o nome do professor (nunca RM).
 */
export default function ListaConflitos({ conflitos }) {
  if (!conflitos?.length) return null;
  return (
    <ul className="lista-conflitos">
      {conflitos.map((c, i) => (
        <li key={`${c.reserva_id}-${c.data}-${i}`}>
          <strong>{formatarDataCurta(c.data)}</strong>, {c.inicio}–{c.fim}
          {c.status === 'pendente' ? (
            <>
              {' '}
              <EtiquetaStatus status="pendente" /> horário segurado por outra solicitação
              {c.professor?.nome ? <> · {c.professor.nome}</> : null}
            </>
          ) : c.professor?.nome ? (
            <> · reservado por {c.professor.nome}</>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
