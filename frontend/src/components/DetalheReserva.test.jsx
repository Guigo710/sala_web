import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ErroApi } from '../api/cliente';
import { aprovarReserva, obterReserva, recusarReserva } from '../api/reservas';
import { ADMIN, renderizar } from '../testes/render';
import DetalheReserva from './DetalheReserva';
import { SolicitacoesContext } from './solicitacoes';

vi.mock('../api/reservas', () => ({ aprovarReserva: vi.fn(), recusarReserva: vi.fn(), obterReserva: vi.fn() }));

const PENDENTE = {
  id: 101,
  sala: { id: 3, nome: 'Laboratório 03', tipo: 'lab_informatica' },
  professor: { id: 7, nome: 'Maria Souza' },
  data: '2030-03-05',
  inicio: '07:30',
  fim: '09:10',
  quantidade_aulas: 2,
  status: 'pendente',
  observacao: 'Programação I',
  grupo_recorrencia_id: null,
  criado_em: '2030-03-01T10:00:00-03:00',
  criado_por: { id: 7, nome: 'Maria Souza' },
  decidida_em: null,
  decidida_por: null,
  motivo_recusa: null,
  cancelada_em: null,
  cancelada_por: null,
  motivo_cancelamento: null,
  pode_cancelar: false,
  pode_decidir: false,
};

function abrir(reserva, opcoes) {
  const aoDecidir = vi.fn();
  const atualizar = vi.fn();
  renderizar(
    <SolicitacoesContext.Provider value={{ solicitacoes: 1, carregado: true, atualizar }}>
      <DetalheReserva reserva={reserva} aoFechar={vi.fn()} aoCancelar={vi.fn()} aoCancelarGrupo={vi.fn()} aoDecidir={aoDecidir} />
    </SolicitacoesContext.Provider>,
    opcoes,
  );
  return { aoDecidir, atualizar, dialogo: screen.getByRole('dialog') };
}

beforeEach(() => vi.clearAllMocks());

describe('DetalheReserva (ticket 87)', () => {
  it('visitante vê a pendente (nome, sala, horário, "Aguardando aprovação"), sem RM e sem botões de ação', () => {
    const { dialogo } = abrir(PENDENTE, { usuario: null });
    expect(dialogo).toHaveAccessibleName('Solicitação de reserva');
    expect(within(dialogo).getByText('Aguardando aprovação')).toBeInTheDocument();
    expect(within(dialogo).getByText('Maria Souza')).toBeInTheDocument();
    expect(within(dialogo).getByRole('link', { name: 'Laboratório 03' })).toBeInTheDocument();
    expect(within(dialogo).getByText(/07:30–09:10/)).toBeInTheDocument();
    expect(dialogo).not.toHaveTextContent('123456');
    expect(within(dialogo).getAllByRole('button').map((b) => b.textContent)).toEqual(['×', 'Fechar']);
  });

  it('aprovada mostra quem aprovou e quando; recusada mostra o motivo (para quem a API manda)', () => {
    const { dialogo } = abrir({
      ...PENDENTE,
      status: 'recusada',
      decidida_por: { id: 1, nome: 'Administrador' },
      decidida_em: '2030-03-02T09:00:00-03:00',
      motivo_recusa: 'Sala em manutenção.',
    });
    expect(dialogo).toHaveAccessibleName('Reserva');
    expect(within(dialogo).getByText('Recusada')).toBeInTheDocument();
    expect(within(dialogo).getByText(/Recusada por Administrador em 02\/03\/2030/)).toBeInTheDocument();
    expect(within(dialogo).getByText('Sala em manutenção.')).toBeInTheDocument();
  });

  it('admin aprova pelo popup: chama a API, avisa, atualiza o contador e devolve a reserva nova', async () => {
    const aprovada = { ...PENDENTE, status: 'aprovada', pode_decidir: false, decidida_por: { id: 1, nome: 'Administrador' } };
    aprovarReserva.mockResolvedValue(aprovada);
    const { dialogo, aoDecidir, atualizar } = abrir({ ...PENDENTE, pode_decidir: true, pode_cancelar: true }, { usuario: ADMIN });
    expect(within(dialogo).getByRole('link', { name: 'Ver na fila de solicitações' })).toHaveAttribute(
      'href',
      '/admin/solicitacoes?sala=3',
    );
    // Para a pendente de outro, a ação do admin é recusar (não "cancelar").
    expect(within(dialogo).queryByRole('button', { name: /Cancelar/ })).not.toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Aprovar' }));
    expect(aprovarReserva).toHaveBeenCalledWith(101);
    await waitFor(() => expect(aoDecidir).toHaveBeenCalledWith(aprovada));
    expect(atualizar).toHaveBeenCalled();
    // O botão "Aprovar" some; o foco não se perde (vai para "Fechar").
    await waitFor(() => expect(within(dialogo).getByText('Fechar', { selector: 'button' })).toHaveFocus());
    expect(await screen.findByText('Solicitação aprovada.')).toBeInTheDocument();
  });

  it('admin recusa pelo popup com motivo', async () => {
    recusarReserva.mockResolvedValue({ ...PENDENTE, status: 'recusada' });
    const { dialogo, aoDecidir } = abrir({ ...PENDENTE, pode_decidir: true }, { usuario: ADMIN });
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Recusar…' }));
    const recusa = screen.getByRole('dialog', { name: 'Recusar solicitação' });
    await userEvent.type(within(recusa).getByLabelText('Motivo (opcional, o professor verá)'), 'Manutenção');
    await userEvent.click(within(recusa).getByRole('button', { name: 'Recusar' }));
    expect(recusarReserva).toHaveBeenCalledWith(101, 'Manutenção');
    await waitFor(() => expect(aoDecidir).toHaveBeenCalled());
    expect(await screen.findByText('Solicitação recusada.')).toBeInTheDocument();
  });

  it('409 SOLICITACAO_EXPIRADA mostra o detail e relê a reserva', async () => {
    aprovarReserva.mockRejectedValue(
      new ErroApi({ status: 409, codigo: 'SOLICITACAO_EXPIRADA', detail: 'O horário desta solicitação já começou.' }),
    );
    const expirada = { ...PENDENTE, status: 'expirada' };
    obterReserva.mockResolvedValue(expirada);
    const { dialogo, aoDecidir } = abrir({ ...PENDENTE, pode_decidir: true }, { usuario: ADMIN });
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Aprovar' }));
    expect(await within(dialogo).findByText('O horário desta solicitação já começou.')).toBeInTheDocument();
    await waitFor(() => expect(aoDecidir).toHaveBeenCalledWith(expirada));
    expect(obterReserva).toHaveBeenCalledWith(101);
  });
});
