import { definirTransporte } from './cliente';
import {
  aprovarGrupo,
  aprovarReserva,
  contarSolicitacoes,
  listarMinhasReservas,
  listarSolicitacoes,
  recusarGrupo,
  recusarReserva,
} from './reservas';

let pedidos = [];
beforeEach(() => {
  pedidos = [];
  definirTransporte(async (url, init) => {
    pedidos.push({ url: new URL(url), metodo: init.method, corpo: init.body ? JSON.parse(init.body) : undefined });
    return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
});
afterEach(() => definirTransporte(null));

const ultimo = () => pedidos[pedidos.length - 1];

describe('api/reservas: aprovação (contrato 1.5 §4.11)', () => {
  it('fila com filtros repetidos e contador', async () => {
    await listarSolicitacoes({ sala_id: [3, 5], tipo: 'recorrente', ordem: 'chegada' });
    expect(ultimo().url.pathname).toBe('/reservas/solicitacoes');
    expect(ultimo().url.search).toBe('?sala_id=3&sala_id=5&tipo=recorrente&ordem=chegada');
    await contarSolicitacoes();
    expect(ultimo().url.pathname).toBe('/reservas/solicitacoes/contagem');
  });

  it('aprovar sem corpo; recusar com motivo, ou sem motivo quando vazio', async () => {
    await aprovarReserva(101);
    expect(ultimo()).toMatchObject({ metodo: 'POST', corpo: undefined });
    expect(ultimo().url.pathname).toBe('/reservas/101/aprovar');
    await recusarReserva(101, '  Manutenção ');
    expect(ultimo().corpo).toEqual({ motivo: 'Manutenção' });
    await recusarReserva(101, '   ');
    expect(ultimo().corpo).toEqual({});
  });

  it('série: aprovar tudo, recusar datas específicas e recusar tudo', async () => {
    await aprovarGrupo(14);
    expect(ultimo().url.pathname).toBe('/reservas/grupos/14/aprovar');
    expect(ultimo().corpo).toEqual({});
    await aprovarGrupo(14, { recusarIds: [123, 125], motivo: 'Feriado' });
    expect(ultimo().corpo).toEqual({ recusar_ids: [123, 125], motivo: 'Feriado' });
    await aprovarGrupo(14, { recusarIds: [123], motivo: '' });
    expect(ultimo().corpo).toEqual({ recusar_ids: [123] });
    await recusarGrupo(14, 'Semana de provas');
    expect(ultimo().url.pathname).toBe('/reservas/grupos/14/recusar');
    expect(ultimo().corpo).toEqual({ motivo: 'Semana de provas' });
  });

  it('"Minhas reservas": status repetível', async () => {
    await listarMinhasReservas({ periodo: 'futuras', status: ['pendente', 'aprovada'] });
    expect(ultimo().url.search).toBe('?periodo=futuras&status=pendente&status=aprovada');
  });
});
