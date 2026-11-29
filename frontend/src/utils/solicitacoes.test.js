import { consultaFila, lerFiltrosFila, paramsDaFila, textoExpiracao } from './solicitacoes';

describe('textoExpiracao (dica pelo relógio local, §1.7)', () => {
  const agora = new Date(2030, 2, 5, 10, 0); // terça 05/03/2030 10:00 local
  const local = (d, h, m) => new Date(2030, 2, d, h, m).toISOString();

  it('hoje, amanhã e em N dias; urgente com menos de 24 h', () => {
    expect(textoExpiracao(local(5, 19, 0), agora)).toEqual({ texto: 'expira hoje às 19:00', urgente: true });
    expect(textoExpiracao(local(6, 7, 30), agora)).toEqual({ texto: 'expira amanhã às 07:30', urgente: true });
    expect(textoExpiracao(local(6, 13, 0), agora)).toEqual({ texto: 'expira amanhã às 13:00', urgente: false });
    const tres = textoExpiracao(local(8, 7, 30), agora);
    expect(tres.texto).toMatch(/^expira em 3 dias \(.*08\/03 às 07:30\)$/);
    expect(tres.urgente).toBe(false);
    expect(textoExpiracao(local(5, 9, 0), agora)).toEqual({ texto: 'expira agora', urgente: true });
  });
});

describe('filtros da fila', () => {
  it('URL → filtros → chamada e de volta para a URL', () => {
    const f = lerFiltrosFila(new URLSearchParams('sala=3&sala=5&sala=3&professor=9&tipo=avulsa&de=2030-03-01&ordem=chegada'));
    expect(f).toEqual({ salas: [3, 5], professor: 9, tipo: 'avulsa', de: '2030-03-01', ate: '', ordem: 'chegada' });
    expect(consultaFila(f)).toEqual({
      sala_id: [3, 5],
      professor_id: 9,
      tipo: 'avulsa',
      de: '2030-03-01',
      ate: undefined,
      ordem: 'chegada',
    });
    expect(paramsDaFila(f).toString()).toBe('sala=3&sala=5&professor=9&tipo=avulsa&de=2030-03-01&ordem=chegada');
  });

  it('padrão: urgência, sem filtros, nada na chamada', () => {
    const f = lerFiltrosFila(new URLSearchParams('ordem=xyz&tipo=outro&professor=abc'));
    expect(f.ordem).toBe('urgencia');
    expect(Object.values(consultaFila(f)).filter((v) => v !== undefined)).toEqual([]);
    expect(paramsDaFila(f).toString()).toBe('');
  });
});
