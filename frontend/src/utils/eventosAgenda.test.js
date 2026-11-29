import { contraste } from './cores';
import { CORES_TIPO } from './formatacao';
import { PROPORCAO_FUNDO_PENDENTE, TEXTO_EVENTO_PENDENTE, paraEvento } from './eventosAgenda';
import { clarear } from './cores';

const reserva = (extra) => ({
  id: 101,
  sala: { id: 3, nome: 'Laboratório 03', tipo: 'lab_informatica' },
  professor: { id: 7, nome: 'Maria Souza' },
  data: '2030-03-05',
  inicio: '07:30',
  fim: '09:10',
  status: 'aprovada',
  ...extra,
});

describe('paraEvento (ticket 87)', () => {
  it('gera classe, cores e título diferentes para pendente e aprovada', () => {
    const aprovada = paraEvento(reserva());
    const pendente = paraEvento(reserva({ status: 'pendente' }));

    expect(aprovada).toMatchObject({
      id: '101',
      start: '2030-03-05T07:30',
      end: '2030-03-05T09:10',
      title: 'Laboratório 03 · Maria Souza',
      classNames: ['evento-aprovado'],
      backgroundColor: CORES_TIPO.lab_informatica,
      borderColor: CORES_TIPO.lab_informatica,
      textColor: '#fff',
    });
    expect(pendente.classNames).toEqual(['evento-pendente']);
    expect(pendente.title).toBe('Laboratório 03 · Maria Souza (Aguardando aprovação)');
    expect(pendente.textColor).toBe(TEXTO_EVENTO_PENDENTE);
    // Mantém a cor do tipo na borda; o fundo é um tom claro dela.
    expect(pendente.borderColor).toBe(CORES_TIPO.lab_informatica);
    expect(pendente.backgroundColor).not.toBe(aprovada.backgroundColor);
    expect(pendente.extendedProps.reserva.status).toBe('pendente');
  });

  it('nunca usa RM: o título só tem nome do ambiente e do professor', () => {
    const e = paraEvento(reserva({ status: 'pendente', professor: { id: 7, nome: 'Maria Souza', rm: '123456' } }));
    expect(e.title).not.toContain('123456');
  });

  it.each(Object.entries(CORES_TIPO))('contraste AA do texto do evento (%s)', (_tipo, cor) => {
    const fundoPendente = clarear(cor, PROPORCAO_FUNDO_PENDENTE);
    expect(contraste(TEXTO_EVENTO_PENDENTE, fundoPendente)).toBeGreaterThanOrEqual(4.5);
    expect(contraste('#ffffff', cor)).toBeGreaterThanOrEqual(4.5);
  });
});

describe('cores', () => {
  it('contraste de referência (WCAG): preto × branco = 21, igual × igual = 1', () => {
    expect(contraste('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contraste('#777777', '#777777')).toBeCloseTo(1, 5);
    expect(clarear('#000000', 0.5)).toBe('#808080');
  });

  it.each([
    ['pendente', '#6b4400', '#fff6e0'],
    ['aprovada', '#166534', '#e8f6ec'],
    ['recusada', '#a11f15', '#fdecea'],
    ['expirada', '#454d59', '#f1f2f4'],
    ['cancelada', '#454d59', '#ffffff'],
  ])('etiqueta %s com contraste AA', (_s, texto, fundo) => {
    expect(contraste(texto, fundo)).toBeGreaterThanOrEqual(4.5);
  });
});
