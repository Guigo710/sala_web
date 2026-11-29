import { STATUS_RESERVA, rotuloStatus } from '../utils/statusReserva';

/**
 * Etiqueta do status da reserva (pendente, aprovada, recusada, expirada, cancelada).
 * O texto é sempre visível e o ícone é decorativo: a cor nunca é o único sinal.
 */
export default function EtiquetaStatus({ status, className = '' }) {
  const info = STATUS_RESERVA[status];
  return (
    <span className={`etiqueta-status etiqueta-${info ? status : 'desconhecido'} ${className}`.trim()}>
      {info && (
        <span className="etiqueta-icone" aria-hidden="true">
          {info.icone}
        </span>
      )}
      {rotuloStatus(status)}
    </span>
  );
}
