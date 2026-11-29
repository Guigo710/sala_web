import { render, screen } from '@testing-library/react';
import { obterDisponibilidade } from '../api/salas';
import DisponibilidadeDia from './DisponibilidadeDia';

vi.mock('../api/salas', () => ({ obterDisponibilidade: vi.fn() }));

const aula = (id, ordem, inicio, fim) => ({ id, turno: 'manha', ordem, inicio, fim, dias_semana: [2], ativo: true });

it('aula com solicitação pendente mostra "Aguardando aprovação · nome" com aparência própria; aprovada "Ocupada"', async () => {
  obterDisponibilidade.mockResolvedValue({
    sala_id: 3,
    data: '2030-03-05',
    dia_semana: 2,
    aulas: [
      { horario: aula(1, 1, '07:30', '08:20'), livre: false, passou: false, reserva: { id: 1, professor: { id: 7, nome: 'Maria Souza' }, inicio: '07:30', fim: '08:20', status: 'pendente' } },
      { horario: aula(2, 2, '08:20', '09:10'), livre: false, passou: false, reserva: { id: 2, professor: { id: 9, nome: 'João Lima' }, inicio: '08:20', fim: '09:10', status: 'aprovada' } },
      { horario: aula(3, 3, '09:30', '10:20'), livre: true, passou: false, reserva: null },
    ],
  });
  render(<DisponibilidadeDia salaId={3} data="2030-03-05" />);
  const pendente = await screen.findByText('Aguardando aprovação · Maria Souza');
  expect(pendente.closest('li')).toHaveClass('disp-pendente');
  expect(screen.getByText('Ocupada · João Lima').closest('li')).toHaveClass('disp-ocupada');
  expect(screen.getByText('Livre').closest('li')).toHaveClass('disp-livre');
});
