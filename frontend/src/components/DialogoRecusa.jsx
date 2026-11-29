import { useState } from 'react';
import Modal from './Modal';

export const MAX_MOTIVO_RECUSA = 200;

function Conteudo({ children, textoConfirmar, aoFechar, aoConfirmar }) {
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);

  const confirmar = async (e) => {
    e.preventDefault();
    setEnviando(true);
    try {
      await aoConfirmar(motivo.trim());
    } finally {
      setEnviando(false);
    }
  };

  return (
    <form onSubmit={confirmar}>
      <div className="modal-corpo-conteudo">
        {children}
        <div className="campo">
          <label htmlFor="recusa-motivo">Motivo (opcional, o professor verá)</label>
          <textarea
            id="recusa-motivo"
            rows={3}
            maxLength={MAX_MOTIVO_RECUSA}
            value={motivo}
            onChange={(e) => setMotivo(e.target.value.slice(0, MAX_MOTIVO_RECUSA))}
            aria-describedby="recusa-motivo-contador"
            data-autofocus
          />
          <small id="recusa-motivo-contador" className="ajuda contador">
            {motivo.length}/{MAX_MOTIVO_RECUSA}
          </small>
        </div>
      </div>
      <footer className="modal-rodape">
        <button type="button" className="botao botao-secundario" onClick={aoFechar} disabled={enviando}>
          Voltar
        </button>
        <button type="submit" className="botao botao-perigo" disabled={enviando}>
          {enviando ? 'Recusando…' : textoConfirmar}
        </button>
      </footer>
    </form>
  );
}

/**
 * Recusa de solicitação (avulsa, ocorrência ou série) com motivo opcional (≤ 200, contrato 1.5 §4.11).
 * `aoConfirmar(motivo)` recebe o texto já sem espaços nas pontas ('' = sem motivo); quem chama fecha o diálogo.
 */
export default function DialogoRecusa({ aberto, titulo = 'Recusar solicitação', textoConfirmar = 'Recusar', aoFechar, aoConfirmar, children }) {
  return (
    <Modal aberto={aberto} titulo={titulo} aoFechar={aoFechar} tamanho="pequeno">
      {aberto && (
        <Conteudo textoConfirmar={textoConfirmar} aoFechar={aoFechar} aoConfirmar={aoConfirmar}>
          {children}
        </Conteudo>
      )}
    </Modal>
  );
}
