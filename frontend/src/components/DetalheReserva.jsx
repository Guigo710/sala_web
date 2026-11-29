import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { aprovarReserva, obterReserva, recusarReserva } from '../api/reservas';
import { useAuth } from '../auth/contexto';
import { formatarDataHora, formatarDataLonga } from '../utils/datas';
import { plural } from '../utils/formatacao';
import { TEXTO_EXPIRADA, reservadaPorOutro } from '../utils/statusReserva';
import DialogoRecusa from './DialogoRecusa';
import ErroApiAlerta from './ErroApiAlerta';
import EtiquetaStatus from './EtiquetaStatus';
import Modal from './Modal';
import { useAvisos } from './avisos';
import { useContadorSolicitacoes } from './solicitacoes';

/** A reserva mudou no servidor: o popup relê a reserva e a agenda recarrega. */
const ERROS_DE_DECISAO = [
  'SOLICITACAO_EXPIRADA',
  'SOLICITACAO_JA_APROVADA',
  'SOLICITACAO_RECUSADA',
  'RESERVA_JA_CANCELADA',
  'NAO_ENCONTRADO',
];

function Decisao({ reserva }) {
  if (reserva.status === 'aprovada' && reserva.decidida_por) {
    return (
      <small className="texto-suave">
        {' '}
        Aprovada por {reserva.decidida_por.nome}
        {reserva.decidida_em ? ` em ${formatarDataHora(reserva.decidida_em)}` : ''}
      </small>
    );
  }
  if (reserva.status === 'recusada' && reserva.decidida_por) {
    return (
      <small className="texto-suave">
        {' '}
        Recusada por {reserva.decidida_por.nome}
        {reserva.decidida_em ? ` em ${formatarDataHora(reserva.decidida_em)}` : ''}
      </small>
    );
  }
  if (reserva.status === 'cancelada' && reserva.cancelada_em) {
    return (
      <small className="texto-suave">
        {' '}
        em {formatarDataHora(reserva.cancelada_em)}
        {reserva.cancelada_por ? ` por ${reserva.cancelada_por.nome}` : ''}
      </small>
    );
  }
  return null;
}

/**
 * Detalhes de uma reserva (clique num evento da agenda). Para admin com `pode_decidir`, aprova ou recusa
 * ali mesmo. `aoDecidir(reserva | null)` avisa quem abriu (a agenda recarrega o período).
 */
export default function DetalheReserva({ reserva, aoFechar, aoCancelar, aoCancelarGrupo, aoDecidir }) {
  const { ehAdmin } = useAuth();
  const { avisar } = useAvisos();
  const { atualizar: atualizarContador } = useContadorSolicitacoes();
  const [erro, setErro] = useState(null);
  const [enviando, setEnviando] = useState(false);
  const [recusando, setRecusando] = useState(false);
  // Depois de decidir, os botões "Aprovar"/"Recusar…" somem: o foco vai para "Fechar" (Esc continua fechando).
  const [focarFechar, setFocarFechar] = useState(0);
  const refFechar = useRef(null);
  const id = reserva?.id;

  useEffect(() => {
    if (focarFechar) refFechar.current?.focus();
  }, [focarFechar]);

  useEffect(() => {
    setErro(null);
    setRecusando(false);
  }, [id]);

  const decidir = async (acao) => {
    setErro(null);
    setEnviando(true);
    try {
      const nova = await acao();
      setRecusando(false);
      avisar(nova.status === 'aprovada' ? 'Solicitação aprovada.' : 'Solicitação recusada.');
      atualizarContador();
      aoDecidir?.(nova);
    } catch (err) {
      setRecusando(false);
      setErro(err);
      if (ERROS_DE_DECISAO.includes(err.codigo)) {
        atualizarContador();
        obterReserva(reserva.id).then(
          (atual) => aoDecidir?.(atual),
          () => aoDecidir?.(null),
        );
      }
    } finally {
      setEnviando(false);
      setFocarFechar((n) => n + 1);
    }
  };

  const titulo = reserva?.status === 'pendente' ? 'Solicitação de reserva' : 'Reserva';

  return (
    <>
      <Modal aberto={Boolean(reserva)} titulo={titulo} aoFechar={aoFechar} tamanho="pequeno">
        {reserva && (
          <>
            <div className="modal-corpo-conteudo">
              <ErroApiAlerta erro={erro} />
              <dl className="lista-definicoes">
                <div>
                  <dt>Situação</dt>
                  <dd>
                    <EtiquetaStatus status={reserva.status} />
                    <Decisao reserva={reserva} />
                    {reserva.status === 'pendente' && (
                      <small className="texto-suave bloco">
                        Horário segurado por esta solicitação até a coordenação responder.
                      </small>
                    )}
                    {reserva.status === 'expirada' && <small className="texto-suave bloco">{TEXTO_EXPIRADA}</small>}
                  </dd>
                </div>
                <div>
                  <dt>Ambiente</dt>
                  <dd>
                    <Link to={`/ambientes/${reserva.sala.id}`}>{reserva.sala.nome}</Link>
                  </dd>
                </div>
                <div>
                  <dt>Data</dt>
                  <dd>{formatarDataLonga(reserva.data)}</dd>
                </div>
                <div>
                  <dt>Horário</dt>
                  <dd>
                    {reserva.inicio}–{reserva.fim} ({plural(reserva.quantidade_aulas, 'aula', 'aulas')})
                  </dd>
                </div>
                <div>
                  <dt>Professor</dt>
                  <dd>{reserva.professor.nome}</dd>
                </div>
                {reservadaPorOutro(reserva) && (
                  <div>
                    <dt>Reservada por</dt>
                    <dd>{reserva.criado_por.nome}</dd>
                  </div>
                )}
                {reserva.observacao && (
                  <div>
                    <dt>Observação</dt>
                    <dd>{reserva.observacao}</dd>
                  </div>
                )}
                {reserva.grupo_recorrencia_id && (
                  <div>
                    <dt>Tipo</dt>
                    <dd>Reserva semanal (recorrente)</dd>
                  </div>
                )}
                {reserva.motivo_recusa && (
                  <div>
                    <dt>Motivo da recusa</dt>
                    <dd>{reserva.motivo_recusa}</dd>
                  </div>
                )}
                {reserva.motivo_cancelamento && (
                  <div>
                    <dt>Motivo do cancelamento</dt>
                    <dd>{reserva.motivo_cancelamento}</dd>
                  </div>
                )}
              </dl>
              {ehAdmin && reserva.pode_decidir && (
                <p className="ajuda">
                  <Link to={`/admin/solicitacoes?sala=${reserva.sala.id}`}>Ver na fila de solicitações</Link>
                  {reserva.grupo_recorrencia_id ? ' (para decidir a série inteira)' : ''}
                </p>
              )}
            </div>
            <footer className="modal-rodape">
              {reserva.pode_cancelar && reserva.grupo_recorrencia_id && !reserva.pode_decidir && (
                <button type="button" className="botao botao-secundario" onClick={() => aoCancelarGrupo(reserva)}>
                  Cancelar todas as próximas
                </button>
              )}
              {reserva.pode_cancelar && !reserva.pode_decidir && (
                <button type="button" className="botao botao-perigo" onClick={() => aoCancelar(reserva)}>
                  {reserva.status === 'pendente' ? 'Cancelar solicitação' : 'Cancelar reserva'}
                </button>
              )}
              {reserva.pode_decidir && (
                <>
                  <button
                    type="button"
                    className="botao botao-perigo-leve"
                    onClick={() => setRecusando(true)}
                    disabled={enviando}
                  >
                    Recusar…
                  </button>
                  <button
                    type="button"
                    className="botao botao-sucesso"
                    onClick={() => decidir(() => aprovarReserva(reserva.id))}
                    disabled={enviando}
                  >
                    {enviando ? 'Enviando…' : 'Aprovar'}
                  </button>
                </>
              )}
              <button
                type="button"
                className={reserva.pode_decidir ? 'botao botao-secundario' : 'botao'}
                onClick={aoFechar}
                ref={refFechar}
                data-autofocus
              >
                Fechar
              </button>
            </footer>
          </>
        )}
      </Modal>
      <DialogoRecusa
        aberto={Boolean(reserva) && recusando}
        aoFechar={() => setRecusando(false)}
        aoConfirmar={(motivo) => decidir(() => recusarReserva(reserva.id, motivo))}
      >
        {reserva && (
          <p>
            Recusar a solicitação de <strong>{reserva.professor.nome}</strong> para{' '}
            <strong>{reserva.sala.nome}</strong> em {formatarDataLonga(reserva.data)}, {reserva.inicio}–{reserva.fim}?
            O horário será liberado.
          </p>
        )}
      </DialogoRecusa>
    </>
  );
}
