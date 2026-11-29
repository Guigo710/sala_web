import { useState } from 'react';
import Modal from '../../components/Modal';
import { MAX_MOTIVO_RECUSA } from '../../components/DialogoRecusa';
import { formatarDataCurta } from '../../utils/datas';
import { plural } from '../../utils/formatacao';

function textoBotao(aprovar, recusar) {
  if (recusar === 0) return `Aprovar ${plural(aprovar, 'data', 'datas')}`;
  if (aprovar === 0) return `Recusar ${plural(recusar, 'data', 'datas')}`;
  return `Aprovar ${aprovar}, recusar ${recusar}`;
}

function Conteudo({ item, aoFechar, aoConfirmar }) {
  const [recusar, setRecusar] = useState([]);
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);
  const total = item.reservas.length;
  const aprovar = total - recusar.length;

  const alternar = (id) => setRecusar((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));

  const confirmar = async (e) => {
    e.preventDefault();
    setEnviando(true);
    try {
      // Ordem das datas da fila, para a chamada ser previsível.
      const ids = item.reservas.map((r) => r.id).filter((id) => recusar.includes(id));
      await aoConfirmar({ recusarIds: ids, motivo: motivo.trim() });
    } finally {
      setEnviando(false);
    }
  };

  return (
    <form onSubmit={confirmar}>
      <div className="modal-corpo-conteudo">
        <p>
          <strong>{item.sala.nome}</strong> · {item.professor.nome} · {item.inicio}–{item.fim}
        </p>
        <p className="texto-suave">Marque as datas que serão <strong>recusadas</strong>. As demais serão aprovadas.</p>
        <fieldset className="datas-serie">
          <legend>Datas aguardando aprovação</legend>
          <div className="previa-acoes-rapidas">
            <button type="button" className="botao-link" onClick={() => setRecusar(item.reservas.map((r) => r.id))}>
              Recusar todas
            </button>
            <button type="button" className="botao-link" onClick={() => setRecusar([])}>
              Aprovar todas
            </button>
          </div>
          <ul>
            {item.reservas.map((r) => {
              const id = `serie-data-${r.id}`;
              const marcada = recusar.includes(r.id);
              return (
                <li key={r.id} className={marcada ? 'data-serie recusar' : 'data-serie'}>
                  <input id={id} type="checkbox" checked={marcada} onChange={() => alternar(r.id)} />
                  <label htmlFor={id}>
                    <span className="ocorrencia-data">{formatarDataCurta(r.data)}</span>
                    <span className="data-serie-acao">{marcada ? 'Recusar' : 'Aprovar'}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
        <div className="campo">
          <label htmlFor="serie-motivo">Motivo das datas recusadas (opcional, o professor verá)</label>
          <textarea
            id="serie-motivo"
            rows={2}
            maxLength={MAX_MOTIVO_RECUSA}
            value={motivo}
            disabled={recusar.length === 0}
            onChange={(e) => setMotivo(e.target.value.slice(0, MAX_MOTIVO_RECUSA))}
            aria-describedby="serie-motivo-contador"
          />
          <small id="serie-motivo-contador" className="ajuda contador">
            {motivo.length}/{MAX_MOTIVO_RECUSA}
          </small>
        </div>
        <p className="resumo-decisao" aria-live="polite">
          Aprovar {aprovar}, recusar {recusar.length}.
        </p>
      </div>
      <footer className="modal-rodape">
        <button type="button" className="botao botao-secundario" onClick={aoFechar} disabled={enviando} data-autofocus>
          Voltar
        </button>
        <button type="submit" className={aprovar === 0 ? 'botao botao-perigo' : 'botao'} disabled={enviando}>
          {enviando ? 'Enviando…' : textoBotao(aprovar, recusar.length)}
        </button>
      </footer>
    </form>
  );
}

/**
 * "Escolher datas…" de uma série pendente: marca as ocorrências a recusar e aprova o resto numa chamada
 * (`POST /reservas/grupos/{id}/aprovar` com `recusar_ids`, contrato 1.5 §4.11). Teclado: caixas e botões
 * focáveis; `Esc` fecha (Modal).
 */
export default function DialogoDatasSerie({ item, aoFechar, aoConfirmar }) {
  return (
    <Modal aberto={Boolean(item)} titulo="Escolher datas da série" aoFechar={aoFechar}>
      {item && <Conteudo item={item} aoFechar={aoFechar} aoConfirmar={aoConfirmar} />}
    </Modal>
  );
}
