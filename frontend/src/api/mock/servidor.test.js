import { API_URL } from '../cliente';
import { fetchMock, reiniciarMock } from './servidor';

/** Chama o mock como o cliente faria e devolve { status, corpo }. */
async function chamar(metodo, caminho, { token, corpo } = {}) {
  const headers = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (corpo !== undefined) headers['Content-Type'] = 'application/json';
  const r = await fetchMock(`${API_URL}${caminho}`, {
    method: metodo,
    headers,
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
  const texto = await r.text();
  return { status: r.status, corpo: texto ? JSON.parse(texto) : null };
}

const entrar = async (rm, senha) => (await chamar('POST', '/auth/login', { corpo: { rm, senha } })).corpo.access_token;

beforeEach(() => reiniciarMock({ atraso: false }));

describe('mock: revogação de tokens (contrato 1.2, ADR-0008)', () => {
  it('PUT /auth/me/senha responde 200 com token novo e o antigo passa a dar 401', async () => {
    const antigo = await entrar('123456', 'senha1234');
    const r = await chamar('PUT', '/auth/me/senha', {
      token: antigo,
      corpo: { senha_atual: 'senha1234', nova_senha: 'novaSenha456' },
    });
    expect(r.status).toBe(200);
    expect(r.corpo).toMatchObject({ token_type: 'bearer', usuario: { rm: '123456' } });
    expect(r.corpo.access_token).not.toBe(antigo);
    expect(r.corpo.usuario).not.toHaveProperty('senha');
    expect(r.corpo.usuario).not.toHaveProperty('token_versao');

    expect((await chamar('GET', '/auth/me', { token: antigo })).status).toBe(401);
    expect((await chamar('GET', '/auth/me', { token: r.corpo.access_token })).status).toBe(200);
  });

  it('senha atual errada não muda nada: o token segue valendo', async () => {
    const token = await entrar('123456', 'senha1234');
    const r = await chamar('PUT', '/auth/me/senha', { token, corpo: { senha_atual: 'x', nova_senha: 'novaSenha456' } });
    expect(r.corpo.codigo).toBe('SENHA_ATUAL_INCORRETA');
    expect((await chamar('GET', '/auth/me', { token })).status).toBe(200);
  });

  it('redefinição pelo admin derruba as sessões da conta, inclusive a do próprio admin', async () => {
    const admin = await entrar('admin', 'admin1234');
    const prof = await entrar('123456', 'senha1234');
    expect((await chamar('PUT', '/professores/2/senha', { token: admin, corpo: { nova_senha: 'outraSenha1' } })).status).toBe(204);
    expect((await chamar('GET', '/auth/me', { token: prof })).status).toBe(401);
    expect((await chamar('GET', '/auth/me', { token: admin })).status).toBe(200);

    expect((await chamar('PUT', '/professores/1/senha', { token: admin, corpo: { nova_senha: 'outraSenha1' } })).status).toBe(204);
    expect((await chamar('GET', '/auth/me', { token: admin })).status).toBe(401);
  });

  it('mudança de papel e desativação derrubam; nome e reativação não', async () => {
    const admin = await entrar('admin', 'admin1234');
    let prof = await entrar('123456', 'senha1234');
    const put = (dados) => chamar('PUT', '/professores/2', { token: admin, corpo: { nome: 'Maria Souza', email: null, ...dados } });

    await put({ nome: 'Maria S.', papel: 'professor', ativo: true });
    expect((await chamar('GET', '/auth/me', { token: prof })).status).toBe(200);

    await put({ papel: 'admin', ativo: true });
    expect((await chamar('GET', '/auth/me', { token: prof })).status).toBe(401);

    prof = await entrar('123456', 'senha1234');
    await put({ papel: 'admin', ativo: false });
    await put({ papel: 'admin', ativo: true });
    expect((await chamar('GET', '/auth/me', { token: prof })).status).toBe(401);
  });
});

describe('mock: alinhamentos do contrato 1.1', () => {
  it('GET /reservas aceita 62 dias contando as duas pontas e recusa 63', async () => {
    expect((await chamar('GET', '/reservas?de=2026-09-01&ate=2026-11-01')).status).toBe(200);
    const r = await chamar('GET', '/reservas?de=2026-09-01&ate=2026-11-02');
    expect(r.status).toBe(422);
    expect(r.corpo.codigo).toBe('INTERVALO_INVALIDO');
  });

  it('PUT de sala e de horário sem `ativo` dá 422 VALIDACAO', async () => {
    const admin = await entrar('admin', 'admin1234');
    const sala = (await chamar('GET', '/salas/1')).corpo;
    const corpoSala = { nome: sala.nome, tipo: sala.tipo, descricao: sala.descricao, capacidade: sala.capacidade, localizacao: sala.localizacao };
    const semAtivo = await chamar('PUT', '/salas/1', { token: admin, corpo: corpoSala });
    expect(semAtivo.status).toBe(422);
    expect(semAtivo.corpo).toMatchObject({ codigo: 'VALIDACAO', erros: [{ campo: 'body.ativo' }] });
    expect((await chamar('PUT', '/salas/1', { token: admin, corpo: { ...corpoSala, ativo: true } })).status).toBe(200);

    const h = (await chamar('GET', '/horarios/1')).corpo;
    const corpoHorario = { turno: h.turno, ordem: h.ordem, inicio: h.inicio, fim: h.fim, dias_semana: h.dias_semana };
    const r = await chamar('PUT', '/horarios/1', { token: admin, corpo: corpoHorario });
    expect(r.status).toBe(422);
    expect(r.corpo.codigo).toBe('VALIDACAO');
    expect((await chamar('PUT', '/horarios/1', { token: admin, corpo: { ...corpoHorario, ativo: true } })).status).toBe(200);
  });
});

describe('mock: aprovação de reservas (contrato 1.5, ADR-0011)', () => {
  const dois = (n) => String(n).padStart(2, '0');
  const iso = (d) => `${d.getFullYear()}-${dois(d.getMonth() + 1)}-${dois(d.getDate())}`;
  /** Próxima segunda-feira a pelo menos 7 dias de hoje (sem reservas do seed no Auditório às 13:00). */
  const segundaLivre = () => {
    const d = new Date();
    d.setDate(d.getDate() + 7);
    while (d.getDay() !== 1) d.setDate(d.getDate() + 1);
    return iso(d);
  };
  const pedido = (data, extra = {}) => ({ sala_id: 10, data, horario_ids: [6, 7], ...extra });

  afterEach(() => vi.useRealTimers());

  it('professor cria pendente; admin cria aprovada, também em nome do professor', async () => {
    const prof = await entrar('123456', 'senha1234');
    const admin = await entrar('admin', 'admin1234');
    const data = segundaLivre();

    const p = await chamar('POST', '/reservas', { token: prof, corpo: pedido(data) });
    expect(p.status).toBe(201);
    expect(p.corpo).toMatchObject({ status: 'pendente', decidida_em: null, decidida_por: null, pode_cancelar: true, pode_decidir: false });
    expect(p.corpo.criado_por).toEqual({ id: 2, nome: 'Maria Souza' });

    const a = await chamar('POST', '/reservas', { token: admin, corpo: { ...pedido(data), horario_ids: [8, 9], professor_id: 3 } });
    expect(a.status).toBe(201);
    expect(a.corpo).toMatchObject({ status: 'aprovada', professor: { id: 3 }, criado_por: { id: 1 }, decidida_por: { id: 1 } });
    expect(a.corpo.decidida_em).toBe(a.corpo.criado_em);
  });

  it('a pendente segura o horário: conflito traz status "pendente"; disponibilidade também', async () => {
    const maria = await entrar('123456', 'senha1234');
    const joao = await entrar('654321', 'senha1234');
    const data = segundaLivre();
    await chamar('POST', '/reservas', { token: maria, corpo: pedido(data) });
    const r = await chamar('POST', '/reservas', { token: joao, corpo: { ...pedido(data), horario_ids: [7] } });
    expect(r.status).toBe(409);
    expect(r.corpo.conflitos[0]).toMatchObject({ status: 'pendente', professor: { nome: 'Maria Souza' } });
    expect(r.corpo.conflitos[0].professor).not.toHaveProperty('rm');

    const disp = await chamar('GET', `/salas/10/disponibilidade?data=${data}`);
    const aula = disp.corpo.aulas.find((x) => x.horario.id === 6);
    expect(aula).toMatchObject({ livre: false, reserva: { status: 'pendente', professor: { id: 2, nome: 'Maria Souza' } } });
  });

  it('pendente cujo início passou aparece expirada, sai da fila e libera o horário', async () => {
    const prof = await entrar('123456', 'senha1234');
    const admin = await entrar('admin', 'admin1234');
    const data = segundaLivre();
    const { corpo } = await chamar('POST', '/reservas', { token: prof, corpo: pedido(data) });
    const naFila = async () =>
      (await chamar('GET', '/reservas/solicitacoes', { token: admin })).corpo.some((i) => i.reserva_id === corpo.id);
    expect(await naFila()).toBe(true);

    vi.useFakeTimers({ toFake: ['Date'] });
    const [a, m, d] = data.split('-').map(Number);
    vi.setSystemTime(new Date(a, m - 1, d, 13, 0)); // exatamente o início: já é expirada
    const lida = await chamar('GET', `/reservas/${corpo.id}`, { token: prof });
    expect(lida.corpo).toMatchObject({ status: 'expirada', pode_cancelar: false });
    expect(await naFila()).toBe(false);
    const disp = await chamar('GET', `/salas/10/disponibilidade?data=${data}`);
    expect(disp.corpo.aulas.find((x) => x.horario.id === 6)).toMatchObject({ livre: true, passou: true });

    const aprovar = await chamar('POST', `/reservas/${corpo.id}/aprovar`, { token: admin });
    expect(aprovar.status).toBe(409);
    expect(aprovar.corpo.codigo).toBe('SOLICITACAO_EXPIRADA');
    const cancelar = await chamar('POST', `/reservas/${corpo.id}/cancelar`, { token: prof, corpo: {} });
    expect(cancelar.corpo.codigo).toBe('SOLICITACAO_EXPIRADA');
  });

  it('"Minhas reservas" vem sem canceladas por padrão; status repetível filtra pelo status efetivo', async () => {
    const prof = await entrar('123456', 'senha1234');
    const padrao = (await chamar('GET', '/reservas/minhas?periodo=todas', { token: prof })).corpo;
    expect(new Set(padrao.map((r) => r.status))).toEqual(new Set(['pendente', 'aprovada', 'recusada', 'expirada']));
    const recusada = padrao.find((r) => r.status === 'recusada');
    expect(recusada.motivo_recusa).toBeTruthy();
    const so = (await chamar('GET', '/reservas/minhas?periodo=todas&status=pendente&status=cancelada', { token: prof })).corpo;
    expect(new Set(so.map((r) => r.status))).toEqual(new Set(['pendente', 'cancelada']));
    expect((await chamar('GET', '/reservas/minhas?status=xyz', { token: prof })).status).toBe(422);
  });

  it('motivo da recusa só para o dono e para admin', async () => {
    const joao = await entrar('654321', 'senha1234');
    const admin = await entrar('admin', 'admin1234');
    const maria = await entrar('123456', 'senha1234');
    const recusada = (await chamar('GET', '/reservas/minhas?periodo=todas&status=recusada', { token: maria })).corpo[0];
    expect((await chamar('GET', `/reservas/${recusada.id}`)).corpo.motivo_recusa).toBeNull();
    expect((await chamar('GET', `/reservas/${recusada.id}`, { token: joao })).corpo.motivo_recusa).toBeNull();
    expect((await chamar('GET', `/reservas/${recusada.id}`, { token: admin })).corpo.motivo_recusa).toBe(recusada.motivo_recusa);
  });

  it('fila: item por avulsa e por série, ordenação por urgência ou chegada, filtros e contador', async () => {
    const admin = await entrar('admin', 'admin1234');
    const fila = (await chamar('GET', '/reservas/solicitacoes', { token: admin })).corpo;
    const expira = fila.map((i) => i.expira_em);
    expect([...expira].sort((a, b) => new Date(a) - new Date(b))).toEqual(expira);
    const serie = fila.find((i) => i.tipo === 'recorrente');
    expect(serie).toMatchObject({ reserva_id: null, grupo_recorrencia_id: 2 });
    expect(serie.pendentes).toBe(serie.reservas.length);
    expect(serie.reservas.every((r) => r.status === 'pendente')).toBe(true);
    expect(fila.filter((i) => i.tipo === 'avulsa').every((i) => i.reservas.length === 1 && i.reserva_id)).toBe(true);

    const chegada = (await chamar('GET', '/reservas/solicitacoes?ordem=chegada', { token: admin })).corpo.map((i) => i.criado_em);
    expect([...chegada].sort()).toEqual(chegada);
    const recorrentes = (await chamar('GET', '/reservas/solicitacoes?tipo=recorrente', { token: admin })).corpo;
    expect(recorrentes.every((i) => i.tipo === 'recorrente')).toBe(true);
    const doJoao = (await chamar('GET', '/reservas/solicitacoes?professor_id=3', { token: admin })).corpo;
    expect(doJoao.every((i) => i.professor.id === 3)).toBe(true);
    expect((await chamar('GET', '/reservas/solicitacoes?de=2030-02-01&ate=2030-01-01', { token: admin })).corpo.codigo).toBe('INTERVALO_INVALIDO');

    const contagem = (await chamar('GET', '/reservas/solicitacoes/contagem', { token: admin })).corpo;
    expect(contagem.solicitacoes).toBe(fila.length);
    expect(contagem.reservas).toBe(fila.reduce((n, i) => n + i.pendentes, 0));
    expect(contagem.proxima_expiracao).toBe(fila[0].expira_em);

    const prof = await entrar('123456', 'senha1234');
    expect((await chamar('GET', '/reservas/solicitacoes', { token: prof })).status).toBe(403);
    expect((await chamar('GET', '/reservas/solicitacoes/contagem')).status).toBe(401);
  });

  it('aprovar e recusar avulsa; segunda decisão dá 409', async () => {
    const admin = await entrar('admin', 'admin1234');
    const [a, b] = (await chamar('GET', '/reservas/solicitacoes?tipo=avulsa', { token: admin })).corpo;
    const ok = await chamar('POST', `/reservas/${a.reserva_id}/aprovar`, { token: admin });
    expect(ok.corpo).toMatchObject({ status: 'aprovada', decidida_por: { id: 1 }, pode_decidir: false });
    expect((await chamar('POST', `/reservas/${a.reserva_id}/aprovar`, { token: admin })).corpo.codigo).toBe('SOLICITACAO_JA_APROVADA');

    const longo = await chamar('POST', `/reservas/${b.reserva_id}/recusar`, { token: admin, corpo: { motivo: 'x'.repeat(201) } });
    expect(longo.status).toBe(422);
    const rec = await chamar('POST', `/reservas/${b.reserva_id}/recusar`, { token: admin, corpo: { motivo: ' Sala em manutenção ' } });
    expect(rec.corpo).toMatchObject({ status: 'recusada', motivo_recusa: 'Sala em manutenção' });
    expect((await chamar('POST', `/reservas/${b.reserva_id}/recusar`, { token: admin })).corpo.codigo).toBe('SOLICITACAO_RECUSADA');
  });

  it('série: recusar datas específicas e aprovar o resto; ids de fora do grupo dão 422', async () => {
    const admin = await entrar('admin', 'admin1234');
    const serie = (await chamar('GET', '/reservas/solicitacoes?tipo=recorrente', { token: admin })).corpo[0];
    const ids = serie.reservas.map((r) => r.id);
    const fora = await chamar('POST', `/reservas/grupos/${serie.grupo_recorrencia_id}/aprovar`, { token: admin, corpo: { recusar_ids: [1] } });
    expect(fora.corpo.codigo).toBe('RESERVA_FORA_DO_GRUPO');

    const r = await chamar('POST', `/reservas/grupos/${serie.grupo_recorrencia_id}/aprovar`, {
      token: admin,
      corpo: { recusar_ids: [ids[0]], motivo: 'Feriado' },
    });
    expect(r.status).toBe(200);
    expect(r.corpo.recusadas_ids).toEqual([ids[0]]);
    expect(r.corpo.aprovadas_ids).toEqual(ids.slice(1));
    expect(r.corpo.grupo.ocorrencias_pendentes).toBe(0);
    expect(r.corpo.reservas.find((x) => x.id === ids[0])).toMatchObject({ status: 'recusada', motivo_recusa: 'Feriado' });

    const vazio = await chamar('POST', `/reservas/grupos/${serie.grupo_recorrencia_id}/recusar`, { token: admin });
    expect(vazio.corpo).toMatchObject({ aprovadas_ids: [], recusadas_ids: [] });
  });

  it('professor cancela a própria pendente e o horário fica livre', async () => {
    const prof = await entrar('123456', 'senha1234');
    const data = segundaLivre();
    const { corpo } = await chamar('POST', '/reservas', { token: prof, corpo: pedido(data) });
    const c = await chamar('POST', `/reservas/${corpo.id}/cancelar`, { token: prof, corpo: {} });
    expect(c.corpo).toMatchObject({ status: 'cancelada', decidida_em: null });
    const disp = await chamar('GET', `/salas/10/disponibilidade?data=${data}`);
    expect(disp.corpo.aulas.find((x) => x.horario.id === 6).livre).toBe(true);
  });
});
