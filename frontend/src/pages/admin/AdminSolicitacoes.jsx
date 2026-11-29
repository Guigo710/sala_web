import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import {
  aprovarGrupo,
  aprovarReserva,
  listarSolicitacoes,
  recusarGrupo,
  recusarReserva,
} from '../../api/reservas';
import { listarProfessores } from '../../api/professores';
import { listarSalas } from '../../api/salas';
import { useCarregar } from '../../hooks/useCarregar';
import { useAvisos } from '../../components/avisos';
import { useContadorSolicitacoes } from '../../components/solicitacoes';
import Carregando from '../../components/Carregando';
import DialogoRecusa from '../../components/DialogoRecusa';
import ErroApiAlerta from '../../components/ErroApiAlerta';
import EstadoVazio from '../../components/EstadoVazio';
import EtiquetaStatus from '../../components/EtiquetaStatus';
import { DIAS_SEMANA, formatarData, formatarDataHora, formatarDataLonga } from '../../utils/datas';
import { corDoTipo, plural } from '../../utils/formatacao';
import { reservadaPorOutro } from '../../utils/statusReserva';
import {
  chaveDoItem,
  consultaFila,
  lerFiltrosFila,
  paramsDaFila,
  textoExpiracao,
} from '../../utils/solicitacoes';
import DialogoDatasSerie from './DialogoDatasSerie';

/** O item mudou no servidor (expirou, já decidido, cancelado): mostra o `detail` e recarrega a fila. */
const ERROS_QUE_RECARREGAM = [
  'SOLICITACAO_EXPIRADA',
  'SOLICITACAO_JA_APROVADA',
  'SOLICITACAO_RECUSADA',
  'RESERVA_JA_CANCELADA',
  'NAO_ENCONTRADO',
];
// `422 SALA_INATIVA` / `PROFESSOR_INATIVO`: mostra o `detail` e mantém o item (o admin pode recusar).

function mensagemGrupo(r, acao) {
  const a = r.aprovadas_ids?.length ?? 0;
  const n = r.recusadas_ids?.length ?? 0;
  if (a + n === 0) return { texto: 'Nada mais pendente nesta série.', tipo: 'info' };
  if (acao === 'recusar' || a === 0) return { texto: `Série recusada: ${plural(n, 'data recusada', 'datas recusadas')}.` };
  if (n === 0) return { texto: `Série aprovada: ${plural(a, 'data aprovada', 'datas aprovadas')}.` };
  return { texto: `Série aprovada: ${plural(a, 'data aprovada', 'datas aprovadas')}, ${plural(n, 'recusada', 'recusadas')}.` };
}

function Quando({ item }) {
  const aulas = item.reservas[0]?.quantidade_aulas;
  const sufixo = aulas ? ` (${plural(aulas, 'aula', 'aulas')})` : '';
  if (item.tipo === 'avulsa') {
    return (
      <>
        <span className="primeira-maiuscula">{formatarDataLonga(item.primeira_data)}</span> · {item.inicio}–{item.fim}
        {sufixo}
      </>
    );
  }
  const dia = DIAS_SEMANA.find((d) => d.iso === item.dia_semana)?.nome.toLowerCase() ?? '';
  return (
    <>
      Toda {dia}, {item.inicio}–{item.fim}
      {sufixo} · {plural(item.pendentes, 'data pendente', 'datas pendentes')}
      {item.pendentes > 1 && (
        <>
          , de {formatarData(item.primeira_data)} a {formatarData(item.ultima_data)}
        </>
      )}
    </>
  );
}

function ItemFila({ item, agora, ocupado, aoAprovar, aoRecusar, aoEscolherDatas }) {
  const { texto, urgente } = textoExpiracao(item.expira_em, agora);
  const serie = item.tipo === 'recorrente';
  return (
    <li className={urgente ? 'fila-item urgente' : 'fila-item'} style={{ '--cor-tipo': corDoTipo(item.sala.tipo) }}>
      <article aria-label={`${item.sala.nome}, ${item.professor.nome}`}>
        <header className="fila-item-cabecalho">
          <h3>{item.sala.nome}</h3>
          <div className="reserva-selos">
            <EtiquetaStatus status="pendente" />
            {serie ? (
              <span className="selo selo-recorrente">↻ Semanal</span>
            ) : (
              <span className="selo">Avulsa</span>
            )}
          </div>
          <p className={urgente ? 'fila-expira urgente' : 'fila-expira'}>
            {urgente && (
              <span className="fila-expira-icone" aria-hidden="true">
                !{' '}
              </span>
            )}
            {urgente && <span className="sr-only">Urgente: </span>}
            {texto}
          </p>
        </header>
        <dl className="fila-dados">
          <div>
            <dt>Professor</dt>
            <dd>{item.professor.nome}</dd>
          </div>
          {reservadaPorOutro(item) && (
            <div>
              <dt>Reservada por</dt>
              <dd>{item.criado_por.nome}</dd>
            </div>
          )}
          <div>
            <dt>{serie ? 'Datas' : 'Data'}</dt>
            <dd>
              <Quando item={item} />
            </dd>
          </div>
          {item.observacao && (
            <div>
              <dt>Observação</dt>
              <dd>{item.observacao}</dd>
            </div>
          )}
          <div>
            <dt>Pedido em</dt>
            <dd>{formatarDataHora(item.criado_em)}</dd>
          </div>
        </dl>
        <div className="fila-acoes">
          {serie ? (
            <>
              <button type="button" className="botao botao-sucesso" disabled={ocupado} onClick={aoAprovar}>
                Aprovar série ({plural(item.pendentes, 'data', 'datas')})
              </button>
              {item.pendentes > 1 && (
                <button type="button" className="botao botao-secundario" disabled={ocupado} onClick={aoEscolherDatas}>
                  Escolher datas…
                </button>
              )}
              <button type="button" className="botao botao-perigo-leve" disabled={ocupado} onClick={aoRecusar}>
                Recusar série…
              </button>
            </>
          ) : (
            <>
              <button type="button" className="botao botao-sucesso" disabled={ocupado} onClick={aoAprovar}>
                Aprovar
              </button>
              <button type="button" className="botao botao-perigo-leve" disabled={ocupado} onClick={aoRecusar}>
                Recusar…
              </button>
            </>
          )}
          {ocupado && <span className="texto-suave">Enviando…</span>}
        </div>
      </article>
    </li>
  );
}

function FiltroAmbientes({ salas, selecionadas, aoMudar }) {
  const alternar = (id) =>
    aoMudar(selecionadas.includes(id) ? selecionadas.filter((x) => x !== id) : [...selecionadas, id]);
  return (
    <details className="filtro-multiplo">
      <summary>
        Ambientes{selecionadas.length ? ` (${selecionadas.length})` : ': todos'}
      </summary>
      <fieldset>
        <legend className="sr-only">Ambientes</legend>
        <ul>
          {salas.map((s) => (
            <li key={s.id}>
              <label className="opcao">
                <input type="checkbox" checked={selecionadas.includes(s.id)} onChange={() => alternar(s.id)} />
                <span>{s.nome}</span>
              </label>
            </li>
          ))}
        </ul>
        {selecionadas.length > 0 && (
          <button type="button" className="botao-link" onClick={() => aoMudar([])}>
            Todos os ambientes
          </button>
        )}
      </fieldset>
    </details>
  );
}

/** Fila de aprovação do admin (contrato 1.5 §4.11; spec H18 a H21). */
export default function AdminSolicitacoes() {
  const { avisar } = useAvisos();
  const { atualizar: atualizarContador } = useContadorSolicitacoes();
  const [params, setParams] = useSearchParams();
  const chave = params.toString();
  const filtros = useMemo(() => lerFiltrosFila(new URLSearchParams(chave)), [chave]);
  const [salas, setSalas] = useState([]);
  const [professores, setProfessores] = useState([]);
  const [erroAcao, setErroAcao] = useState(null);
  const [ocupado, setOcupado] = useState(null);
  const [recusando, setRecusando] = useState(null);
  const [escolhendo, setEscolhendo] = useState(null);
  const [agora, setAgora] = useState(() => new Date());
  const refErro = useRef(null);
  // O item decidido some da fila: o foco volta ao título da seção (o aviso é lido pelo aria-live).
  const refTitulo = useRef(null);
  const focarTitulo = useRef(false);

  useEffect(() => {
    listarSalas({ incluir_inativas: true }).then(setSalas, () => setSalas([]));
    listarProfessores().then(setProfessores, () => setProfessores([]));
  }, []);

  const carregar = useCallback(() => listarSolicitacoes(consultaFila(filtros)), [filtros]);
  const { dados: fila, erro, carregando, recarregar } = useCarregar(carregar);

  // "expira em…" usa o relógio de quando a fila chegou (dica, §1.7); sem timer.
  useEffect(() => {
    if (fila) setAgora(new Date());
    if (fila && focarTitulo.current) {
      focarTitulo.current = false;
      refTitulo.current?.focus();
    }
  }, [fila]);

  const mudarFiltros = (parcial) => setParams(paramsDaFila({ ...filtros, ...parcial }), { replace: true });

  const executar = async (item, acao, mensagem) => {
    setErroAcao(null);
    setOcupado(chaveDoItem(item));
    try {
      const resposta = await acao();
      const { texto, tipo = 'sucesso' } = mensagem(resposta);
      avisar(texto, tipo);
      setRecusando(null);
      setEscolhendo(null);
      recarregar();
      atualizarContador();
      focarTitulo.current = true;
    } catch (err) {
      setRecusando(null);
      setEscolhendo(null);
      setErroAcao(err);
      if (ERROS_QUE_RECARREGAM.includes(err.codigo)) {
        recarregar();
        atualizarContador();
      }
      refErro.current?.scrollIntoView?.({ block: 'nearest' });
    } finally {
      setOcupado(null);
    }
  };

  const aprovar = (item) =>
    item.tipo === 'recorrente'
      ? executar(item, () => aprovarGrupo(item.grupo_recorrencia_id), (r) => mensagemGrupo(r, 'aprovar'))
      : executar(item, () => aprovarReserva(item.reserva_id), () => ({ texto: 'Solicitação aprovada.' }));

  const recusar = (item, motivo) =>
    item.tipo === 'recorrente'
      ? executar(item, () => recusarGrupo(item.grupo_recorrencia_id, motivo), (r) => mensagemGrupo(r, 'recusar'))
      : executar(item, () => recusarReserva(item.reserva_id, motivo), () => ({ texto: 'Solicitação recusada.' }));

  const decidirDatas = (item, { recusarIds, motivo }) =>
    executar(
      item,
      () => aprovarGrupo(item.grupo_recorrencia_id, { recusarIds, motivo }),
      (r) => mensagemGrupo(r, 'aprovar'),
    );

  const temFiltro = filtros.salas.length > 0 || filtros.professor || filtros.tipo || filtros.de || filtros.ate;

  return (
    <div className="admin-secao">
      <div className="admin-secao-cabecalho">
        <div>
          <h2 ref={refTitulo} tabIndex={-1}>
            Solicitações
          </h2>
          <p className="texto-suave">
            Pedidos de professores aguardando aprovação. O horário fica segurado até você decidir; sem resposta até o
            início da aula, o pedido expira e o horário é liberado.
          </p>
        </div>
      </div>

      <div className="fila-filtros" role="search" aria-label="Filtros da fila">
        <div className="campo campo-compacto">
          <label htmlFor="fila-ordem">Ordenar</label>
          <select id="fila-ordem" value={filtros.ordem} onChange={(e) => mudarFiltros({ ordem: e.target.value })}>
            <option value="urgencia">Mais urgentes primeiro</option>
            <option value="chegada">Por ordem de chegada</option>
          </select>
        </div>
        <div className="campo campo-compacto">
          <label htmlFor="fila-tipo">Tipo</label>
          <select id="fila-tipo" value={filtros.tipo} onChange={(e) => mudarFiltros({ tipo: e.target.value })}>
            <option value="">Avulsas e recorrentes</option>
            <option value="avulsa">Avulsas</option>
            <option value="recorrente">Recorrentes</option>
          </select>
        </div>
        <div className="campo campo-compacto">
          <label htmlFor="fila-professor">Professor</label>
          <select
            id="fila-professor"
            value={filtros.professor ? String(filtros.professor) : ''}
            onChange={(e) => mudarFiltros({ professor: e.target.value ? Number(e.target.value) : null })}
          >
            <option value="">Todos</option>
            {professores.map((p) => (
              <option key={p.id} value={p.id}>
                {p.nome}
              </option>
            ))}
          </select>
        </div>
        <div className="campo campo-compacto">
          <label htmlFor="fila-de">De</label>
          <input id="fila-de" type="date" value={filtros.de} onChange={(e) => mudarFiltros({ de: e.target.value })} />
        </div>
        <div className="campo campo-compacto">
          <label htmlFor="fila-ate">Até</label>
          <input
            id="fila-ate"
            type="date"
            value={filtros.ate}
            min={filtros.de || undefined}
            onChange={(e) => mudarFiltros({ ate: e.target.value })}
          />
        </div>
        <FiltroAmbientes salas={salas} selecionadas={filtros.salas} aoMudar={(ids) => mudarFiltros({ salas: ids })} />
        {temFiltro && (
          <button
            type="button"
            className="botao-link"
            onClick={() => setParams(paramsDaFila({ ...lerFiltrosFila(new URLSearchParams()), ordem: filtros.ordem }), { replace: true })}
          >
            Limpar filtros
          </button>
        )}
      </div>

      <div ref={refErro}>
        <ErroApiAlerta erro={erro} titulo="Não foi possível carregar a fila" />
        <ErroApiAlerta erro={erroAcao} titulo="A decisão não foi registrada" />
      </div>

      {carregando && !fila && <Carregando texto="Carregando solicitações…" />}
      {fila &&
        (fila.length === 0 ? (
          <EstadoVazio
            titulo={temFiltro ? 'Nenhuma solicitação com estes filtros.' : 'Nenhuma solicitação aguardando aprovação.'}
          />
        ) : (
          <>
            <p className="texto-suave fila-total" aria-live="polite">
              {plural(fila.length, 'solicitação', 'solicitações')}
              {filtros.ordem === 'chegada' ? ', por ordem de chegada.' : ', as mais urgentes primeiro.'}
            </p>
            <ul className="fila-lista" aria-busy={carregando}>
              {fila.map((item) => (
                <ItemFila
                  key={chaveDoItem(item)}
                  item={item}
                  agora={agora}
                  ocupado={ocupado === chaveDoItem(item)}
                  aoAprovar={() => aprovar(item)}
                  aoRecusar={() => setRecusando(item)}
                  aoEscolherDatas={() => setEscolhendo(item)}
                />
              ))}
            </ul>
          </>
        ))}

      <DialogoRecusa
        aberto={Boolean(recusando)}
        titulo={recusando?.tipo === 'recorrente' ? 'Recusar série' : 'Recusar solicitação'}
        textoConfirmar={recusando?.tipo === 'recorrente' ? 'Recusar série' : 'Recusar'}
        aoFechar={() => setRecusando(null)}
        aoConfirmar={(motivo) => recusar(recusando, motivo)}
      >
        {recusando && (
          <p>
            {recusando.tipo === 'recorrente' ? (
              <>
                Recusar as {plural(recusando.pendentes, 'data pendente', 'datas pendentes')} da série de{' '}
                <strong>{recusando.professor.nome}</strong> em <strong>{recusando.sala.nome}</strong>?
              </>
            ) : (
              <>
                Recusar a solicitação de <strong>{recusando.professor.nome}</strong> para{' '}
                <strong>{recusando.sala.nome}</strong> em {formatarDataLonga(recusando.primeira_data)},{' '}
                {recusando.inicio}–{recusando.fim}?
              </>
            )}{' '}
            O horário será liberado.
          </p>
        )}
      </DialogoRecusa>

      <DialogoDatasSerie
        item={escolhendo}
        aoFechar={() => setEscolhendo(null)}
        aoConfirmar={(escolha) => decidirDatas(escolhendo, escolha)}
      />
    </div>
  );
}
