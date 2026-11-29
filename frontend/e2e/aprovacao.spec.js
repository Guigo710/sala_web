/*
 * E2E da aprovação de reservas pelo admin contra o sistema real (rodada 6, ADR-0011, contrato 1.5 §4.10–§4.11,
 * tickets 85 a 89). Cada execução cria um ambiente e três professores com nomes únicos, então roda várias vezes
 * no mesmo banco sem limpar nada (o contador do admin é comparado com a API, não com um número fixo).
 */
import { expect, test } from '@playwright/test';
import {
  ADMIN_RM,
  ADMIN_SENHA,
  abrirModalReserva,
  contagemApi,
  criarProfessorApi,
  criarSalaApi,
  entrar,
  eventoNaAgenda,
  getApi,
  horariosManha,
  postApi,
  proximoDia,
  quartaDeSemestre,
  reservarApi,
  somarDias,
  tela,
  textoApi,
  tokenApi,
} from './apoio';

const sufixo = Date.now().toString(36).slice(-6);
const SALA = `Lab Aprov ${sufixo}`;
const PROF_A = { rm: `apra${sufixo}`, nome: `Alice Aprov ${sufixo}`, senha: 'senhaAlice123' };
const PROF_B = { rm: `aprb${sufixo}`, nome: `Beto Aprov ${sufixo}`, senha: 'senhaBeto1234' };
const PROF_C = { rm: `aprc${sufixo}`, nome: `Carla Aprov ${sufixo}`, senha: 'senhaCarla123' };
const MOTIVO = `Laboratório em manutenção ${sufixo}`;
const MOTIVO_SERIE = `Semana de provas ${sufixo}`;
const RMS = [PROF_A.rm, PROF_B.rm, PROF_C.rm];

const ctx = {};

const textoContador = (n) => `${n} ${n === 1 ? 'solicitação aguardando aprovação' : 'solicitações aguardando aprovação'}`;

/** Nenhum RM de professor de teste no texto (corpo de API ou página). */
function semRm(texto) {
  for (const rm of RMS) expect(texto, `RM ${rm} vazou`).not.toContain(rm);
}

test.describe.configure({ mode: 'serial' });

test.beforeAll(async ({ request }) => {
  ctx.tokenAdmin = await tokenApi(request, ADMIN_RM, ADMIN_SENHA);
  ctx.sala = await criarSalaApi(request, ctx.tokenAdmin, SALA);
  ctx.manha = await horariosManha(request); // 1ª 07:30–08:20, 2ª 08:20–09:10, 3ª 09:30–10:20, 4ª 10:20–11:10
  ctx.a = await criarProfessorApi(request, ctx.tokenAdmin, PROF_A);
  ctx.b = await criarProfessorApi(request, ctx.tokenAdmin, PROF_B);
  ctx.c = await criarProfessorApi(request, ctx.tokenAdmin, PROF_C);
  ctx.tokenA = await tokenApi(request, PROF_A.rm, PROF_A.senha);
  ctx.tokenB = await tokenApi(request, PROF_B.rm, PROF_B.senha);
  ctx.tokenC = await tokenApi(request, PROF_C.rm, PROF_C.senha);
  ctx.quinta = proximoDia(4, somarDias(new Date().toISOString().slice(0, 10), 2));
});

test('professor solicita 2 aulas e vê "aguardando aprovação" no aviso, na agenda e em Minhas reservas', async ({ page }) => {
  await entrar(page, PROF_A.rm, PROF_A.senha);
  const dialogo = await abrirModalReserva(page, ctx.sala.id, ctx.quinta);
  await expect(dialogo.getByText('Seu pedido vai para a coordenação aprovar.')).toBeVisible();
  await dialogo.getByLabel(/07:30–08:20/).check();
  await dialogo.getByLabel(/08:20–09:10/).check();
  await tela(page, 'aprov-professor-solicita');
  await dialogo.getByRole('button', { name: 'Enviar solicitação', exact: true }).click();
  await expect(dialogo).toBeHidden();
  await expect(page.getByText(/Solicitação enviada, aguardando aprovação:/)).toBeVisible();
  await expect(page.getByText('O horário fica reservado para você até a coordenação responder.')).toBeVisible();
  await tela(page, 'aprov-aviso-solicitacao-enviada');

  await page.goto(`/agenda?sala=${ctx.sala.id}`);
  const evento = await eventoNaAgenda(page, SALA);
  await expect(evento).toHaveCount(1);
  await expect(evento).toHaveClass(/evento-pendente/);
  await expect(evento).toContainText('Aguardando aprovação');
  await tela(page, 'aprov-agenda-pendente');

  await page.goto('/minhas-reservas');
  const item = page.locator('li.reserva-item', { hasText: SALA });
  await expect(item).toHaveCount(1);
  await expect(item.locator('.etiqueta-status')).toHaveText(/Aguardando aprovação/);
  await expect(item.getByRole('button', { name: 'Cancelar solicitação' })).toBeVisible();
  await tela(page, 'aprov-minhas-pendente');

  const [r] = await getApi(page.request, ctx.tokenA, '/reservas/minhas');
  expect(r).toMatchObject({ status: 'pendente', inicio: '07:30', fim: '09:10', pode_cancelar: true, pode_decidir: false });
  expect(r.decidida_em).toBeNull();
  ctx.pendenteA = r;
});

test('outro professor vê o horário bloqueado ("Aguardando aprovação", sem RM) e recebe o conflito pendente', async ({ page }) => {
  await entrar(page, PROF_B.rm, PROF_B.senha);
  const dialogo = await abrirModalReserva(page, ctx.sala.id, ctx.quinta);
  await expect(dialogo.getByLabel(/07:30–08:20/)).toBeDisabled();
  await expect(dialogo.getByLabel(/08:20–09:10/)).toBeDisabled();
  await expect(dialogo.getByText(`Aguardando aprovação · ${PROF_A.nome}`).first()).toBeVisible();
  semRm(await page.locator('body').innerText());

  // Corrida real: B escolhe a 3ª aula, mas Carla pede a mesma antes (pendente) → 409 com status "pendente".
  await dialogo.getByLabel(/09:30–10:20/).check();
  ctx.pendenteC = await reservarApi(page.request, ctx.tokenC, {
    sala_id: ctx.sala.id,
    data: ctx.quinta,
    horario_ids: [ctx.manha[2].id],
  });
  expect(ctx.pendenteC.status).toBe('pendente');
  await dialogo.getByRole('button', { name: 'Enviar solicitação', exact: true }).click();
  const alerta = dialogo.getByRole('alert').filter({ hasText: 'Horário aguardando aprovação de outra solicitação' });
  await expect(alerta).toBeVisible();
  await expect(alerta).toContainText('horário segurado por outra solicitação');
  await expect(alerta).toContainText(PROF_C.nome);
  semRm(await dialogo.innerText());
  await tela(page, 'aprov-conflito-pendente');
  await expect(dialogo.getByLabel(/09:30–10:20/)).toBeDisabled();

  // A API também: o 409 traz o status de quem segura o horário e nunca o RM; visitante e disponibilidade idem.
  const r = await page.request.post(`${process.env.E2E_API_URL || 'http://localhost:8000'}/reservas`, {
    headers: { Authorization: `Bearer ${ctx.tokenB}` },
    data: { sala_id: ctx.sala.id, data: ctx.quinta, horario_ids: [ctx.manha[1].id] },
  });
  expect(r.status()).toBe(409);
  const corpo = await r.text();
  semRm(corpo);
  expect(JSON.parse(corpo).conflitos[0]).toMatchObject({ status: 'pendente', reserva_id: ctx.pendenteA.id });
  semRm(await textoApi(page.request, null, '/reservas', { data: ctx.quinta, sala_id: ctx.sala.id }));
  semRm(await textoApi(page.request, ctx.tokenB, '/reservas', { data: ctx.quinta, sala_id: ctx.sala.id }));
  semRm(await textoApi(page.request, null, `/salas/${ctx.sala.id}/disponibilidade`, { data: ctx.quinta }));
  semRm(await textoApi(page.request, null, `/reservas/${ctx.pendenteA.id}`));
});

test('admin vê o contador e a fila, aprova, e o evento fica cheio na agenda', async ({ page }) => {
  const { solicitacoes: antes } = await contagemApi(page.request, ctx.tokenAdmin);
  expect(antes).toBeGreaterThanOrEqual(2); // a de Alice e a de Carla, no mínimo

  await entrar(page, ADMIN_RM, ADMIN_SENHA);
  // Contador no link "Admin" do cabeçalho (e no item "Solicitações" do menu do admin).
  const badgeAdmin = (n) => page.getByRole('link', { name: /^Admin/ }).getByRole('img', { name: textoContador(n) });
  await expect(badgeAdmin(antes)).toBeVisible();
  await page.goto(`/admin/solicitacoes?professor=${ctx.a.id}`);
  const item = page.getByRole('article', { name: `${SALA}, ${PROF_A.nome}` });
  await expect(item).toHaveCount(1);
  await expect(item).toContainText('07:30–09:10');
  semRm(await page.locator('main').innerText());
  await tela(page, 'aprov-admin-fila');
  // A fila (API) também não traz RM.
  semRm(await textoApi(page.request, ctx.tokenAdmin, '/reservas/solicitacoes', { sala_id: ctx.sala.id }));

  await item.getByRole('button', { name: 'Aprovar', exact: true }).click();
  await expect(page.getByText('Solicitação aprovada.')).toBeVisible();
  await expect(item).toHaveCount(0);
  await expect(badgeAdmin(antes - 1)).toBeVisible();
  await expect(page.getByRole('link', { name: /^Solicitações/ }).getByRole('img', { name: textoContador(antes - 1) })).toBeVisible();
  expect((await contagemApi(page.request, ctx.tokenAdmin)).solicitacoes).toBe(antes - 1);
  await tela(page, 'aprov-admin-aprovou');

  await page.goto(`/agenda?sala=${ctx.sala.id}`);
  const evento = (await eventoNaAgenda(page, PROF_A.nome)).first();
  await expect(evento).toHaveClass(/evento-aprovado/);
  await expect(evento).not.toHaveClass(/evento-pendente/);
  await tela(page, 'aprov-agenda-aprovada');

  const r = await getApi(page.request, ctx.tokenA, `/reservas/${ctx.pendenteA.id}`);
  expect(r).toMatchObject({ status: 'aprovada', decidida_por: { nome: 'Administrador' } });
  expect(r.decidida_em).not.toBeNull();
});

test('professor vê "Aprovada" em Minhas reservas', async ({ page }) => {
  await entrar(page, PROF_A.rm, PROF_A.senha);
  await page.goto('/minhas-reservas');
  const item = page.locator('li.reserva-item', { hasText: SALA });
  await expect(item.locator('.etiqueta-status')).toHaveText(/Aprovada/);
  await expect(item.getByRole('button', { name: 'Cancelar reserva' })).toBeVisible();
  await tela(page, 'aprov-minhas-aprovada');
});

test('admin recusa com motivo pela agenda; a professora vê o motivo e o horário é liberado', async ({ page, browser }) => {
  await entrar(page, ADMIN_RM, ADMIN_SENHA);
  await page.goto(`/agenda?sala=${ctx.sala.id}`);
  const evento = (await eventoNaAgenda(page, PROF_C.nome)).first();
  await expect(evento).toHaveClass(/evento-pendente/);
  await evento.click();
  const detalhe = page.getByRole('dialog', { name: 'Solicitação de reserva' });
  await expect(detalhe).toContainText(PROF_C.nome);
  await detalhe.getByRole('button', { name: 'Recusar…' }).click();
  const recusa = page.getByRole('dialog', { name: 'Recusar solicitação' });
  await recusa.getByLabel('Motivo (opcional, o professor verá)').fill(MOTIVO);
  await tela(page, 'aprov-admin-recusa-motivo');
  await recusa.getByRole('button', { name: 'Recusar', exact: true }).click();
  await expect(page.getByText('Solicitação recusada.')).toBeVisible();
  // Decidida, o popup deixa de ser "Solicitação de reserva" e mostra a recusa com o motivo.
  const decidida = page.getByRole('dialog', { name: 'Reserva', exact: true });
  await expect(decidida.locator('.etiqueta-status')).toHaveText(/Recusada/);
  await expect(decidida).toContainText(MOTIVO);
  await expect(decidida.getByRole('button', { name: 'Aprovar' })).toHaveCount(0);
  await tela(page, 'aprov-admin-recusou-popup');

  // motivo_recusa: só a dona e o admin veem; visitante e outro professor recebem null.
  const id = ctx.pendenteC.id;
  expect((await getApi(page.request, ctx.tokenC, `/reservas/${id}`)).motivo_recusa).toBe(MOTIVO);
  expect((await getApi(page.request, ctx.tokenAdmin, `/reservas/${id}`)).motivo_recusa).toBe(MOTIVO);
  for (const token of [null, ctx.tokenB, ctx.tokenA]) {
    const r = await getApi(page.request, token, `/reservas/${id}`);
    expect(r.status).toBe('recusada');
    expect(r.motivo_recusa).toBeNull();
    expect(await textoApi(page.request, token, '/reservas', { data: ctx.quinta, status: 'todas' })).not.toContain(MOTIVO);
  }

  // A professora vê o motivo em Minhas reservas.
  const ctxC = await browser.newContext();
  const pc = await ctxC.newPage();
  try {
    await entrar(pc, PROF_C.rm, PROF_C.senha);
    await pc.goto('/minhas-reservas');
    const item = pc.locator('li.reserva-item', { hasText: SALA });
    await expect(item.locator('.etiqueta-status')).toHaveText(/Recusada/);
    await expect(item).toContainText(`Motivo: ${MOTIVO}`);
    await expect(item.getByRole('button', { name: /Cancelar/ })).toHaveCount(0);
    await tela(pc, 'aprov-professora-ve-motivo');
  } finally {
    await ctxC.close();
  }

  // O horário foi liberado: Beto consegue pedir a 3ª aula pela interface.
  const ctxB = await browser.newContext();
  const pb = await ctxB.newPage();
  try {
    await entrar(pb, PROF_B.rm, PROF_B.senha);
    const dialogo = await abrirModalReserva(pb, ctx.sala.id, ctx.quinta);
    await expect(dialogo.getByLabel(/09:30–10:20/)).toBeEnabled();
    await dialogo.getByLabel(/09:30–10:20/).check();
    await dialogo.getByRole('button', { name: 'Enviar solicitação', exact: true }).click();
    await expect(dialogo).toBeHidden();
    await expect(pb.getByText(/Solicitação enviada, aguardando aprovação:/)).toBeVisible();
    await tela(pb, 'aprov-horario-liberado-apos-recusa');
  } finally {
    await ctxB.close();
  }
});

test('recorrência: o admin aprova a série recusando datas específicas; a professora vê o motivo nelas', async ({ page }) => {
  const { data: quarta } = await quartaDeSemestre(page.request);
  const corpo = { sala_id: ctx.sala.id, data_inicio: quarta, horario_ids: [ctx.manha[0].id, ctx.manha[1].id] };
  const previa = await postApi(page.request, ctx.tokenA, '/reservas/recorrentes/previa', corpo);
  const datas = previa.ocorrencias.filter((o) => o.livre).map((o) => o.data);
  expect(datas.length).toBeGreaterThanOrEqual(3);
  const criada = await postApi(
    page.request,
    ctx.tokenA,
    '/reservas/recorrentes',
    { ...corpo, datas, observacao: `Série E2E ${sufixo}` },
    201,
  );
  expect(criada.reservas.every((r) => r.status === 'pendente')).toBe(true);
  const total = criada.reservas.length;
  const recusar = [criada.reservas[1], criada.reservas[2]];

  await entrar(page, ADMIN_RM, ADMIN_SENHA);
  await page.goto(`/admin/solicitacoes?professor=${ctx.a.id}&tipo=recorrente`);
  const item = page.getByRole('article', { name: `${SALA}, ${PROF_A.nome}` });
  await expect(item).toHaveCount(1);
  await expect(item.getByRole('button', { name: `Aprovar série (${total} datas)` })).toBeVisible();
  await item.getByRole('button', { name: 'Escolher datas…' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Escolher datas da série' });
  await dialogo.locator('li.data-serie').nth(1).getByRole('checkbox').check();
  await dialogo.locator('li.data-serie').nth(2).getByRole('checkbox').check();
  await dialogo.getByLabel('Motivo das datas recusadas (opcional, o professor verá)').fill(MOTIVO_SERIE);
  await expect(dialogo.getByText(`Aprovar ${total - 2}, recusar 2.`)).toBeVisible();
  await tela(page, 'aprov-admin-escolhe-datas');
  await dialogo.getByRole('button', { name: `Aprovar ${total - 2}, recusar 2` }).click();
  await expect(dialogo).toBeHidden();
  await expect(item).toHaveCount(0);
  await tela(page, 'aprov-admin-serie-decidida');

  const grupo = await getApi(page.request, ctx.tokenA, `/reservas/grupos/${criada.grupo.id}`);
  expect(grupo.grupo).toMatchObject({ ocorrencias_pendentes: 0, ocorrencias_aprovadas: total - 2 });
  const recusadas = grupo.reservas.filter((r) => r.status === 'recusada');
  expect(recusadas.map((r) => r.id).sort()).toEqual(recusar.map((r) => r.id).sort());
  expect(recusadas.every((r) => r.motivo_recusa === MOTIVO_SERIE)).toBe(true);
  // Outro professor e visitante: motivo nulo nas mesmas datas.
  for (const token of [null, ctx.tokenB]) {
    expect((await getApi(page.request, token, `/reservas/${recusar[0].id}`)).motivo_recusa).toBeNull();
  }
  await getApi(page.request, ctx.tokenB, `/reservas/grupos/${criada.grupo.id}`, undefined, 403);

  // A professora vê as duas recusadas com o motivo.
  await page.getByRole('button', { name: 'Sair' }).click();
  await entrar(page, PROF_A.rm, PROF_A.senha);
  await page.goto('/minhas-reservas?status=recusada');
  const itens = page.locator('li.reserva-item', { hasText: SALA });
  await expect(itens).toHaveCount(2);
  for (let i = 0; i < 2; i += 1) await expect(itens.nth(i)).toContainText(`Motivo: ${MOTIVO_SERIE}`);
  await tela(page, 'aprov-professora-ve-recusadas-da-serie');
  ctx.grupoA = criada.grupo.id;
});

test('professor cancela um pedido pendente e o horário fica livre', async ({ page }) => {
  const outraQuinta = somarDias(ctx.quinta, 7);
  const pendente = await reservarApi(page.request, ctx.tokenA, {
    sala_id: ctx.sala.id,
    data: outraQuinta,
    horario_ids: [ctx.manha[3].id],
  });
  expect(pendente.status).toBe('pendente');
  // Beto não consegue pedir enquanto está pendente; IDOR: nem cancelar o pedido de Alice.
  await postApi(page.request, ctx.tokenB, `/reservas/${pendente.id}/cancelar`, {}, 403);

  await entrar(page, PROF_A.rm, PROF_A.senha);
  await page.goto('/minhas-reservas?status=pendente');
  const item = page.locator('li.reserva-item', { hasText: '10:20–11:10' }).filter({ hasText: SALA });
  await expect(item).toHaveCount(1);
  await item.getByRole('button', { name: 'Cancelar solicitação' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Cancelar solicitação' });
  await tela(page, 'aprov-professor-cancela-pendente');
  await dialogo.getByRole('button', { name: 'Cancelar solicitação' }).click();
  await expect(page.getByText('Solicitação cancelada. O horário foi liberado.')).toBeVisible();
  await expect(item).toHaveCount(0);

  const r = await getApi(page.request, ctx.tokenA, `/reservas/${pendente.id}`);
  expect(r).toMatchObject({ status: 'cancelada', decidida_em: null });
  const disp = await getApi(page.request, null, `/salas/${ctx.sala.id}/disponibilidade`, { data: outraQuinta });
  const aula = disp.aulas.find((a) => a.horario.id === ctx.manha[3].id);
  expect(aula.livre).toBe(true);
  // Cancelada não entra mais na fila.
  const fila = await getApi(page.request, ctx.tokenAdmin, '/reservas/solicitacoes', { professor_id: ctx.a.id });
  expect(fila.map((s) => s.reserva_id)).not.toContain(pendente.id);
});

test('admin reserva direto em nome de um professor e a reserva já sai aprovada', async ({ page }) => {
  const { solicitacoes: antes } = await contagemApi(page.request, ctx.tokenAdmin);
  await entrar(page, ADMIN_RM, ADMIN_SENHA);
  const dialogo = await abrirModalReserva(page, ctx.sala.id, ctx.quinta, 'Nova reserva');
  await dialogo.getByLabel(/10:20–11:10/).check();
  await dialogo.getByLabel('Reservar em nome de').selectOption(String(ctx.b.id));
  await expect(dialogo.getByText('Seu pedido vai para a coordenação aprovar.')).toHaveCount(0);
  await tela(page, 'aprov-admin-reserva-direto');
  await dialogo.getByRole('button', { name: 'Reservar', exact: true }).click();
  await expect(dialogo).toBeHidden();
  await expect(page.getByText(new RegExp(`Reserva confirmada em nome de ${PROF_B.nome}:`))).toBeVisible();
  expect((await contagemApi(page.request, ctx.tokenAdmin)).solicitacoes).toBe(antes);

  const reservas = await getApi(page.request, null, '/reservas', { data: ctx.quinta, sala_id: ctx.sala.id });
  const doAdmin = reservas.find((r) => r.inicio === '10:20');
  expect(doAdmin).toMatchObject({
    status: 'aprovada',
    professor: { nome: PROF_B.nome },
    criado_por: { nome: 'Administrador' },
    decidida_por: { nome: 'Administrador' },
  });
  expect(doAdmin.decidida_em).toBe(doAdmin.criado_em);
  semRm(JSON.stringify(reservas));

  await page.goto(`/agenda?sala=${ctx.sala.id}`);
  await eventoNaAgenda(page, SALA);
  const dia = page.locator(`td[data-date="${ctx.quinta}"] .fc-event`);
  await expect(dia.filter({ hasText: '10:20' })).toHaveClass(/evento-aprovado/);
  await tela(page, 'aprov-agenda-reserva-do-admin');
});

test('professor não acessa a fila nem decide (403) e não se aprova mandando status no corpo', async ({ page }) => {
  for (const caminho of ['/reservas/solicitacoes', '/reservas/solicitacoes/contagem']) {
    await getApi(page.request, ctx.tokenA, caminho, undefined, 403);
    await getApi(page.request, null, caminho, undefined, 401);
  }
  const alvo = await reservarApi(page.request, ctx.tokenA, {
    sala_id: ctx.sala.id,
    data: somarDias(ctx.quinta, 14),
    horario_ids: [ctx.manha[0].id],
    status: 'aprovada',
    decidida_por_id: 1,
    decidida_em: '2026-01-01T00:00:00-03:00',
  });
  expect(alvo.status).toBe('pendente');
  expect(alvo.decidida_por).toBeNull();
  for (const acao of ['aprovar', 'recusar']) {
    await postApi(page.request, ctx.tokenA, `/reservas/${alvo.id}/${acao}`, {}, 403);
    await postApi(page.request, ctx.tokenA, `/reservas/grupos/${ctx.grupoA}/${acao}`, {}, 403);
  }
  expect((await getApi(page.request, ctx.tokenA, `/reservas/${alvo.id}`)).status).toBe('pendente');

  // Interface: o professor que abre /admin/solicitacoes não vê a fila nem o contador.
  await entrar(page, PROF_A.rm, PROF_A.senha);
  await expect(page.getByRole('img', { name: /aguardando aprovação/ })).toHaveCount(0);
  await page.goto('/admin/solicitacoes');
  await expect(page.getByRole('heading', { name: 'Acesso restrito' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Solicitações' })).toHaveCount(0);
  await tela(page, 'aprov-professor-sem-fila');
});
