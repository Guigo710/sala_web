/* Apoio dos testes E2E: chamadas diretas à API (preparação de dados) e datas no fuso da escola. */
import fs from 'node:fs';
import path from 'node:path';
import { expect } from '@playwright/test';

export const API_URL = (process.env.E2E_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
export const ADMIN_RM = process.env.E2E_ADMIN_RM || process.env.ADMIN_RM || 'admin';
export const ADMIN_SENHA = process.env.E2E_ADMIN_SENHA || process.env.ADMIN_SENHA || 'senhaAdmin123';
const PASTA_TELAS = process.env.E2E_SCREENSHOTS || 'test-results/telas';

let contadorTela = 0;
/** Captura numerada do fluxo (sempre, não só em falha). */
export async function tela(page, nome) {
  fs.mkdirSync(PASTA_TELAS, { recursive: true });
  contadorTela += 1;
  const arquivo = path.join(PASTA_TELAS, `${String(contadorTela).padStart(2, '0')}-${nome}.png`);
  await page.screenshot({ path: arquivo, fullPage: true });
  return arquivo;
}

/** Hoje em America/Sao_Paulo, "YYYY-MM-DD". */
export function hojeSP() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' }).format(new Date());
}

export function somarDias(iso, dias) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
}

export function diaIso(iso) {
  const d = new Date(`${iso}T12:00:00Z`).getUTCDay();
  return d === 0 ? 7 : d;
}

/** Primeira data >= `de` (e > hoje) com o dia da semana ISO pedido. */
export function proximoDia(isoSemana, de = somarDias(hojeSP(), 1)) {
  let d = de <= hojeSP() ? somarDias(hojeSP(), 1) : de;
  while (diaIso(d) !== isoSemana) d = somarDias(d, 1);
  return d;
}

/** "2026-11-17" → "17/11" (como a interface mostra datas curtas, sem o dia da semana). */
export function ddmm(iso) {
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
}

async function json(resposta, esperado) {
  const corpo = await resposta.json().catch(() => null);
  if (esperado && resposta.status() !== esperado) {
    throw new Error(`API ${resposta.url()} → ${resposta.status()} (esperado ${esperado}): ${JSON.stringify(corpo)}`);
  }
  return corpo;
}

export async function tokenApi(request, rm, senha) {
  const r = await request.post(`${API_URL}/auth/login`, { data: { rm, senha } });
  return (await json(r, 200)).access_token;
}

export const auth = (token) => ({ Authorization: `Bearer ${token}` });

export async function criarSalaApi(request, token, nome) {
  const r = await request.post(`${API_URL}/salas`, {
    headers: auth(token),
    data: { nome, tipo: 'lab_informatica', capacidade: 30, localizacao: 'Bloco E2E' },
  });
  return json(r, 201);
}

export async function criarProfessorApi(request, token, dados) {
  const r = await request.post(`${API_URL}/professores`, { headers: auth(token), data: { papel: 'professor', ...dados } });
  return json(r, 201);
}

export async function horariosManha(request) {
  const r = await request.get(`${API_URL}/horarios`, { params: { turno: 'manha' } });
  return json(r, 200);
}

export async function reservarApi(request, token, corpo, esperado = 201) {
  const r = await request.post(`${API_URL}/reservas`, { headers: auth(token), data: corpo });
  return json(r, esperado);
}

export async function agendaApi(request, params) {
  const r = await request.get(`${API_URL}/reservas`, { params });
  return json(r, 200);
}

/** Primeira quarta-feira (a partir da semana que vem) dentro de um semestre, com pelo menos 3 semanas até o fim. */
export async function quartaDeSemestre(request) {
  const semestres = await json(await request.get(`${API_URL}/semestres`), 200);
  const ordenados = [...semestres].sort((a, b) => a.data_inicio.localeCompare(b.data_inicio));
  for (const s of ordenados) {
    const candidata = proximoDia(3, s.data_inicio > somarDias(hojeSP(), 7) ? s.data_inicio : somarDias(hojeSP(), 7));
    if (candidata >= s.data_inicio && somarDias(candidata, 14) <= s.data_fim) return { semestre: s, data: candidata };
  }
  throw new Error('Nenhum semestre cadastrado comporta uma série de 3 semanas: rode o seed.');
}

/* ------------------------------------------------------------ rodada 6: aprovação (ADR-0011, contrato 1.5 §4.11) */
export async function entrar(page, rm, senha) {
  await page.goto('/login');
  await page.getByLabel('RM').fill(rm);
  await page.getByLabel('Senha').fill(senha);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).toHaveURL(/\/agenda$/);
}

/**
 * Abre o modal pela agenda: "Solicitar reserva" (professor) ou "Nova reserva" (admin), escolhe sala e data.
 * `titulo` é o do botão e do diálogo.
 */
export async function abrirModalReserva(page, salaId, data, titulo = 'Solicitar reserva') {
  await page.goto('/agenda');
  await page.getByRole('button', { name: titulo }).click();
  const dialogo = page.getByRole('dialog', { name: titulo });
  await dialogo.getByLabel('Ambiente').selectOption(String(salaId));
  await dialogo.getByLabel(/^Data/).fill(data);
  await expect(dialogo.getByText(/Aulas em/)).toBeVisible();
  return dialogo;
}

/** Na agenda (mês), avança até achar um evento com o texto; devolve o locator. */
export async function eventoNaAgenda(page, texto) {
  const evento = page.locator('.fc-event', { hasText: texto });
  for (let i = 0; i < 3; i += 1) {
    await page.locator('.fc-daygrid-body').waitFor();
    await page.waitForLoadState('networkidle');
    if (await evento.count()) return evento;
    await page.locator('.fc-next-button').click();
  }
  return evento;
}

export async function getApi(request, token, caminho, params, esperado = 200) {
  const r = await request.get(`${API_URL}${caminho}`, { headers: token ? auth(token) : {}, params });
  return json(r, esperado);
}

export async function postApi(request, token, caminho, data, esperado = 200) {
  const r = await request.post(`${API_URL}${caminho}`, { headers: token ? auth(token) : {}, data });
  return json(r, esperado);
}

/** Texto cru da resposta (para procurar RM e motivo em qualquer lugar do corpo). */
export async function textoApi(request, token, caminho, params) {
  const r = await request.get(`${API_URL}${caminho}`, { headers: token ? auth(token) : {}, params });
  expect(r.status(), caminho).toBe(200);
  return r.text();
}

export const contagemApi = (request, tokenAdmin) => getApi(request, tokenAdmin, '/reservas/solicitacoes/contagem');
