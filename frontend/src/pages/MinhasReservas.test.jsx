import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ErroApi } from '../api/cliente';
import {
  cancelarGrupoRecorrencia,
  cancelarReserva,
  listarMinhasReservas,
  obterGrupoRecorrencia,
} from '../api/reservas';
import { renderizar } from '../testes/render';
import MinhasReservas from './MinhasReservas';

vi.mock('../api/reservas', () => ({
  listarMinhasReservas: vi.fn(),
  cancelarReserva: vi.fn(),
  cancelarGrupoRecorrencia: vi.fn(),
  obterGrupoRecorrencia: vi.fn(),
}));

const MARIA = { id: 7, nome: 'Maria Souza' };
const ADMIN = { id: 1, nome: 'Administrador' };

const reserva = (extra) => ({
  id: 101,
  sala: { id: 3, nome: 'Laboratório 03', tipo: 'lab_informatica' },
  professor: MARIA,
  data: '2030-03-05',
  inicio: '07:30',
  fim: '09:10',
  horario_inicio_id: 1,
  horario_fim_id: 2,
  quantidade_aulas: 2,
  status: 'aprovada',
  observacao: null,
  grupo_recorrencia_id: null,
  criado_em: '2030-03-01T10:00:00-03:00',
  criado_por: MARIA,
  decidida_em: '2030-03-01T11:00:00-03:00',
  decidida_por: ADMIN,
  motivo_recusa: null,
  cancelada_em: null,
  cancelada_por: null,
  motivo_cancelamento: null,
  pode_cancelar: true,
  pode_decidir: false,
  ...extra,
});

const PENDENTE = reserva({ id: 201, data: '2030-03-04', status: 'pendente', decidida_em: null, decidida_por: null });
const APROVADA = reserva({ id: 202, data: '2030-03-05' });
const RECUSADA = reserva({
  id: 203,
  data: '2030-03-06',
  status: 'recusada',
  motivo_recusa: 'Laboratório em manutenção.',
  pode_cancelar: false,
});
const EXPIRADA = reserva({ id: 204, data: '2030-03-07', status: 'expirada', decidida_em: null, decidida_por: null, pode_cancelar: false });
const CANCELADA = reserva({
  id: 205,
  data: '2030-03-08',
  status: 'cancelada',
  cancelada_em: '2030-03-02T09:00:00-03:00',
  cancelada_por: MARIA,
  motivo_cancelamento: 'Aula remanejada',
  pode_cancelar: false,
});
const EM_NOME = reserva({ id: 206, data: '2030-03-11', criado_por: ADMIN });
const INICIADA = reserva({ id: 207, data: '2030-03-12', pode_cancelar: false });
const SEMANAL_PENDENTE = reserva({ id: 120, data: '2030-03-13', status: 'pendente', grupo_recorrencia_id: 14 });

beforeEach(() => {
  vi.clearAllMocks();
  listarMinhasReservas.mockResolvedValue([PENDENTE, APROVADA, RECUSADA, EXPIRADA, CANCELADA, EM_NOME, INICIADA]);
});

const item = (ddmm) => screen.getByText(new RegExp(ddmm)).closest('li.reserva-item');

describe('Minhas reservas: status (contrato 1.5)', () => {
  it('mostra as cinco etiquetas, o motivo da recusa, o texto da expirada e o botão certo por status', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/04\/03\/2030/);

    const pendente = within(item('04/03/2030'));
    expect(pendente.getByText('Aguardando aprovação')).toBeInTheDocument();
    expect(pendente.getByRole('button', { name: 'Cancelar solicitação' })).toBeInTheDocument();

    const aprovada = within(item('05/03/2030'));
    expect(aprovada.getByText('Aprovada')).toBeInTheDocument();
    expect(aprovada.getByRole('button', { name: 'Cancelar reserva' })).toBeInTheDocument();

    const recusada = within(item('06/03/2030'));
    expect(recusada.getByText('Recusada')).toBeInTheDocument();
    expect(recusada.getByText('Motivo: Laboratório em manutenção.')).toBeInTheDocument();
    expect(recusada.queryByRole('button')).not.toBeInTheDocument();

    const expirada = within(item('07/03/2030'));
    expect(expirada.getByText('Expirada')).toBeInTheDocument();
    expect(expirada.getByText('Sem resposta até o início da aula; o horário foi liberado.')).toBeInTheDocument();
    expect(expirada.queryByRole('button')).not.toBeInTheDocument();

    const cancelada = within(item('08/03/2030'));
    expect(cancelada.getByText('Cancelada')).toBeInTheDocument();
    expect(cancelada.getByText(/por Maria Souza: Aula remanejada/)).toBeInTheDocument();

    // Reservada pelo admin em nome da professora; e a iniciada não oferece cancelar.
    expect(within(item('11/03/2030')).getByText('Reservada por Administrador')).toBeInTheDocument();
    expect(within(item('05/03/2030')).queryByText(/Reservada por/)).not.toBeInTheDocument();
    expect(within(item('12/03/2030')).queryByRole('button')).not.toBeInTheDocument();
  });

  it('recusada sem motivo diz que não houve motivo', async () => {
    listarMinhasReservas.mockResolvedValue([{ ...RECUSADA, motivo_recusa: null }]);
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    expect(await screen.findByText('Recusada sem motivo informado.')).toBeInTheDocument();
  });

  it('filtro "Situação": padrão sem status, opções novas viram parâmetro; ?status inválido cai no padrão', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas?status=ativa' });
    await screen.findByText(/04\/03\/2030/);
    expect(listarMinhasReservas).toHaveBeenCalledWith({ periodo: 'futuras', status: undefined });
    const filtro = screen.getByLabelText('Situação');
    expect(filtro).toHaveDisplayValue('Todas menos canceladas');
    expect([...filtro.options].map((o) => o.textContent)).toEqual([
      'Todas menos canceladas',
      'Aguardando aprovação',
      'Aprovadas',
      'Recusadas',
      'Expiradas',
      'Canceladas',
      'Todas',
    ]);

    await userEvent.selectOptions(filtro, 'pendente');
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenLastCalledWith({ periodo: 'futuras', status: 'pendente' }));
    await userEvent.click(screen.getByRole('tab', { name: 'Passadas' }));
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenLastCalledWith({ periodo: 'passadas', status: 'pendente' }));
    await userEvent.selectOptions(filtro, 'Todas menos canceladas');
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenLastCalledWith({ periodo: 'passadas', status: undefined }));
  });

  it('link de "Acompanhe em Minhas reservas" abre já filtrado em pendentes', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas?status=pendente' });
    await screen.findByText(/04\/03\/2030/);
    expect(listarMinhasReservas).toHaveBeenCalledWith({ periodo: 'futuras', status: 'pendente' });
    expect(screen.getByLabelText('Situação')).toHaveDisplayValue('Aguardando aprovação');
  });
});

describe('Minhas reservas: cancelar', () => {
  it('cancelar uma pendente chama POST /reservas/{id}/cancelar, avisa que o horário foi liberado e recarrega', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/04\/03\/2030/);
    await userEvent.click(within(item('04/03/2030')).getByRole('button', { name: 'Cancelar solicitação' }));
    const dialogo = screen.getByRole('dialog', { name: 'Cancelar solicitação' });
    expect(dialogo).toHaveTextContent('O horário será liberado');
    cancelarReserva.mockResolvedValue({ ...PENDENTE, status: 'cancelada' });
    listarMinhasReservas.mockResolvedValue([APROVADA]);
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Cancelar solicitação' }));

    expect(cancelarReserva).toHaveBeenCalledWith(201, undefined);
    expect(await screen.findByText('Solicitação cancelada. O horário foi liberado.')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/04\/03\/2030/)).not.toBeInTheDocument());
    expect(listarMinhasReservas).toHaveBeenCalledTimes(2);
  });

  it('409 SOLICITACAO_EXPIRADA mostra o detail e recarrega a lista', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/04\/03\/2030/);
    await userEvent.click(within(item('04/03/2030')).getByRole('button', { name: 'Cancelar solicitação' }));
    cancelarReserva.mockRejectedValue(
      new ErroApi({
        status: 409,
        codigo: 'SOLICITACAO_EXPIRADA',
        detail: 'O horário desta solicitação já começou; ela expirou e o horário foi liberado.',
      }),
    );
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar solicitação' }));
    expect(
      await screen.findByText('O horário desta solicitação já começou; ela expirou e o horário foi liberado.'),
    ).toBeInTheDocument();
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenCalledTimes(2));
  });

  it('409 SOLICITACAO_RECUSADA também mostra o detail e recarrega', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/04\/03\/2030/);
    await userEvent.click(within(item('04/03/2030')).getByRole('button', { name: 'Cancelar solicitação' }));
    cancelarReserva.mockRejectedValue(
      new ErroApi({ status: 409, codigo: 'SOLICITACAO_RECUSADA', detail: 'Esta solicitação foi recusada.' }),
    );
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar solicitação' }));
    expect(await screen.findByText('Esta solicitação foi recusada.')).toBeInTheDocument();
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenCalledTimes(2));
  });

  it('cancela uma reserva aprovada com motivo', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/05\/03\/2030/);
    await userEvent.click(within(item('05/03/2030')).getByRole('button', { name: 'Cancelar reserva' }));
    const dialogo = screen.getByRole('dialog', { name: 'Cancelar reserva' });
    await userEvent.type(within(dialogo).getByLabelText('Motivo (opcional)'), 'Aula remanejada');
    cancelarReserva.mockResolvedValue({ ...APROVADA, status: 'cancelada' });
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Cancelar reserva' }));
    expect(cancelarReserva).toHaveBeenCalledWith(202, 'Aula remanejada');
    expect(await screen.findByText('Reserva cancelada.')).toBeInTheDocument();
  });

  it('erro RESERVA_JA_INICIADA aparece no diálogo e atualiza a lista', async () => {
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/05\/03\/2030/);
    await userEvent.click(within(item('05/03/2030')).getByRole('button', { name: 'Cancelar reserva' }));
    cancelarReserva.mockRejectedValue(
      new ErroApi({ status: 422, codigo: 'RESERVA_JA_INICIADA', detail: 'A aula já começou; não é mais possível cancelar.' }),
    );
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar reserva' }));
    expect(await screen.findByText('A aula já começou; não é mais possível cancelar.')).toBeInTheDocument();
    await waitFor(() => expect(listarMinhasReservas).toHaveBeenCalledTimes(2));
  });

  it('"Cancelar série" estima pendentes e aprovadas futuras; vale a contagem da resposta', async () => {
    listarMinhasReservas.mockResolvedValue([SEMANAL_PENDENTE]);
    obterGrupoRecorrencia.mockResolvedValue({
      grupo: { id: 14 },
      reservas: [
        reserva({ id: 119, data: '2020-03-05', grupo_recorrencia_id: 14 }), // já passou
        SEMANAL_PENDENTE,
        reserva({ id: 121, data: '2030-03-20', grupo_recorrencia_id: 14 }), // aprovada futura
        reserva({ id: 122, data: '2030-03-27', grupo_recorrencia_id: 14, status: 'recusada' }),
        reserva({ id: 123, data: '2030-04-03', grupo_recorrencia_id: 14, status: 'cancelada' }),
      ],
    });
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/13\/03\/2030/);
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar todas as próximas desta recorrência' }));
    const dialogo = screen.getByRole('dialog', { name: 'Cancelar recorrência' });
    expect(await within(dialogo).findByText(/Serão canceladas 2 reservas/)).toBeInTheDocument();
    cancelarGrupoRecorrencia.mockResolvedValue({ grupo_recorrencia_id: 14, canceladas: 3, reservas_ids: [120, 121, 124] });
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Cancelar todas as próximas' }));
    expect(cancelarGrupoRecorrencia).toHaveBeenCalledWith(14, undefined);
    expect(await screen.findByText('3 reservas canceladas nesta recorrência.')).toBeInTheDocument();
  });

  it('sem "Cancelar série" em ocorrência recusada ou expirada', async () => {
    listarMinhasReservas.mockResolvedValue([
      { ...RECUSADA, grupo_recorrencia_id: 14 },
      { ...EXPIRADA, grupo_recorrencia_id: 14 },
    ]);
    renderizar(<MinhasReservas />, { rota: '/minhas-reservas' });
    await screen.findByText(/06\/03\/2030/);
    expect(screen.queryByRole('button', { name: /Cancelar todas as próximas/ })).not.toBeInTheDocument();
  });
});
