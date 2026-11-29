import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { ErroApi } from '../../api/cliente';
import {
  aprovarGrupo,
  aprovarReserva,
  listarSolicitacoes,
  recusarGrupo,
  recusarReserva,
} from '../../api/reservas';
import { AuthContext } from '../../auth/contexto';
import AvisosProvider from '../../components/AvisosProvider';
import { SolicitacoesContext } from '../../components/solicitacoes';
import { ADMIN, authFalso } from '../../testes/render';
import AdminSolicitacoes from './AdminSolicitacoes';

vi.mock('../../api/reservas', () => ({
  listarSolicitacoes: vi.fn(),
  aprovarReserva: vi.fn(),
  recusarReserva: vi.fn(),
  aprovarGrupo: vi.fn(),
  recusarGrupo: vi.fn(),
}));
vi.mock('../../api/salas', () => ({
  listarSalas: vi.fn().mockResolvedValue([
    { id: 3, nome: 'Laboratório 03', tipo: 'lab_informatica' },
    { id: 5, nome: 'Laboratório 01', tipo: 'lab_informatica' },
  ]),
}));
vi.mock('../../api/professores', () => ({
  listarProfessores: vi.fn().mockResolvedValue([
    { id: 7, nome: 'Maria Souza' },
    { id: 9, nome: 'João Lima' },
  ]),
}));

const MARIA = { id: 7, nome: 'Maria Souza' };
const JOAO = { id: 9, nome: 'João Lima' };
const SALA = { id: 3, nome: 'Laboratório 03', tipo: 'lab_informatica' };
const reserva = (id, data, extra) => ({
  id,
  sala: SALA,
  professor: MARIA,
  data,
  inicio: '07:30',
  fim: '09:10',
  quantidade_aulas: 2,
  status: 'pendente',
  grupo_recorrencia_id: null,
  ...extra,
});

const AVULSA = {
  tipo: 'avulsa',
  reserva_id: 101,
  grupo_recorrencia_id: null,
  sala: SALA,
  professor: MARIA,
  criado_por: MARIA,
  criado_em: '2030-03-01T10:00:00-03:00',
  dia_semana: 2,
  inicio: '07:30',
  fim: '09:10',
  observacao: 'Programação I',
  primeira_data: '2030-03-05',
  ultima_data: '2030-03-05',
  pendentes: 1,
  expira_em: '2030-03-05T07:30:00-03:00',
  reservas: [reserva(101, '2030-03-05')],
};
const SERIE = {
  ...AVULSA,
  tipo: 'recorrente',
  reserva_id: null,
  grupo_recorrencia_id: 14,
  professor: JOAO,
  criado_por: { id: 1, nome: 'Administrador' },
  observacao: null,
  primeira_data: '2030-03-12',
  ultima_data: '2030-03-26',
  pendentes: 3,
  expira_em: '2030-03-12T07:30:00-03:00',
  reservas: [
    reserva(120, '2030-03-12', { grupo_recorrencia_id: 14, professor: JOAO }),
    reserva(121, '2030-03-19', { grupo_recorrencia_id: 14, professor: JOAO }),
    reserva(122, '2030-03-26', { grupo_recorrencia_id: 14, professor: JOAO }),
  ],
};

function Endereco() {
  const { search } = useLocation();
  return <output data-testid="busca">{search}</output>;
}

function abrir(rota = '/admin/solicitacoes') {
  const atualizar = vi.fn();
  render(
    <MemoryRouter initialEntries={[rota]}>
      <AuthContext.Provider value={authFalso(ADMIN)}>
        <SolicitacoesContext.Provider value={{ solicitacoes: 2, carregado: true, atualizar }}>
          <AvisosProvider>
            <Routes>
              <Route path="/admin/solicitacoes" element={<AdminSolicitacoes />} />
            </Routes>
            <Endereco />
          </AvisosProvider>
        </SolicitacoesContext.Provider>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
  return { atualizar };
}

const itemDe = (sala, professor) =>
  screen.getByRole('article', { name: `${sala}, ${professor}` });

beforeEach(() => {
  vi.clearAllMocks();
  listarSolicitacoes.mockResolvedValue([AVULSA, SERIE]);
});

describe('Fila de aprovação: itens', () => {
  it('renderiza avulsa e série com os dados e as ações de cada tipo', async () => {
    abrir();
    await screen.findByText('2 solicitações, as mais urgentes primeiro.');
    expect(listarSolicitacoes).toHaveBeenCalledWith({});

    const avulsa = within(itemDe('Laboratório 03', 'Maria Souza'));
    expect(avulsa.getByText('Aguardando aprovação')).toBeInTheDocument();
    expect(avulsa.getByText('Avulsa')).toBeInTheDocument();
    expect(itemDe('Laboratório 03', 'Maria Souza')).toHaveTextContent(/terça-feira, 05 de março de 2030 · 07:30–09:10 \(2 aulas\)/i);
    expect(avulsa.getByText('Programação I')).toBeInTheDocument();
    expect(avulsa.getByText(/^expira/)).toBeInTheDocument();
    expect(avulsa.queryByText('Reservada por')).not.toBeInTheDocument();
    expect(avulsa.getByRole('button', { name: 'Aprovar' })).toBeInTheDocument();
    expect(avulsa.getByRole('button', { name: 'Recusar…' })).toBeInTheDocument();

    const serie = within(itemDe('Laboratório 03', 'João Lima'));
    expect(serie.getByText('↻ Semanal')).toBeInTheDocument();
    expect(serie.getByText(/Toda terça-feira, 07:30–09:10 \(2 aulas\) · 3 datas pendentes, de 12\/03\/2030 a 26\/03\/2030/)).toBeInTheDocument();
    expect(serie.getByText('Reservada por')).toBeInTheDocument();
    expect(serie.getByText('Administrador')).toBeInTheDocument();
    expect(serie.getByRole('button', { name: 'Aprovar série (3 datas)' })).toBeInTheDocument();
    expect(serie.getByRole('button', { name: 'Escolher datas…' })).toBeInTheDocument();
    expect(serie.getByRole('button', { name: 'Recusar série…' })).toBeInTheDocument();
  });

  it('estado vazio: "Nenhuma solicitação aguardando aprovação."', async () => {
    listarSolicitacoes.mockResolvedValue([]);
    abrir();
    expect(await screen.findByText('Nenhuma solicitação aguardando aprovação.')).toBeInTheDocument();
  });

  it('aprovar avulsa: avisa, recarrega a fila e o contador', async () => {
    const { atualizar } = abrir();
    await screen.findByText(/2 solicitações/);
    aprovarReserva.mockResolvedValue({ ...AVULSA.reservas[0], status: 'aprovada' });
    listarSolicitacoes.mockResolvedValue([SERIE]);
    await userEvent.click(within(itemDe('Laboratório 03', 'Maria Souza')).getByRole('button', { name: 'Aprovar' }));
    expect(aprovarReserva).toHaveBeenCalledWith(101);
    expect(await screen.findByText('Solicitação aprovada.')).toBeInTheDocument();
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenCalledTimes(2));
    expect(atualizar).toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Laboratório 03, Maria Souza' })).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Solicitações' })).toHaveFocus());
  });

  it('aprovar série inteira; resposta com listas vazias → "Nada mais pendente nesta série."', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    aprovarGrupo.mockResolvedValue({ grupo: {}, reservas: [], aprovadas_ids: [], recusadas_ids: [] });
    await userEvent.click(screen.getByRole('button', { name: 'Aprovar série (3 datas)' }));
    expect(aprovarGrupo).toHaveBeenCalledWith(14);
    expect(await screen.findByText('Nada mais pendente nesta série.')).toBeInTheDocument();
  });

  it('recusar série com motivo', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    recusarGrupo.mockResolvedValue({ grupo: {}, reservas: [], aprovadas_ids: [], recusadas_ids: [120, 121, 122] });
    await userEvent.click(screen.getByRole('button', { name: 'Recusar série…' }));
    const dialogo = screen.getByRole('dialog', { name: 'Recusar série' });
    expect(dialogo).toHaveTextContent('Recusar as 3 datas pendentes da série de João Lima em Laboratório 03?');
    await userEvent.type(within(dialogo).getByLabelText('Motivo (opcional, o professor verá)'), 'Semana de provas');
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Recusar série' }));
    expect(recusarGrupo).toHaveBeenCalledWith(14, 'Semana de provas');
    expect(await screen.findByText('Série recusada: 3 datas recusadas.')).toBeInTheDocument();
  });
});

describe('Fila de aprovação: diálogo de recusa', () => {
  it('envia sem motivo quando o campo fica vazio', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    recusarReserva.mockResolvedValue({ ...AVULSA.reservas[0], status: 'recusada' });
    await userEvent.click(screen.getByRole('button', { name: 'Recusar…' }));
    const dialogo = screen.getByRole('dialog', { name: 'Recusar solicitação' });
    expect(within(dialogo).getByLabelText('Motivo (opcional, o professor verá)')).toHaveFocus();
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Recusar' }));
    expect(recusarReserva).toHaveBeenCalledWith(101, '');
    expect(await screen.findByText('Solicitação recusada.')).toBeInTheDocument();
  });

  it('envia o motivo e limita a 200 caracteres, com contador', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    recusarReserva.mockResolvedValue({ ...AVULSA.reservas[0], status: 'recusada' });
    await userEvent.click(screen.getByRole('button', { name: 'Recusar…' }));
    const dialogo = screen.getByRole('dialog', { name: 'Recusar solicitação' });
    const campo = within(dialogo).getByLabelText('Motivo (opcional, o professor verá)');
    expect(campo).toHaveAttribute('maxLength', '200');
    await userEvent.click(campo);
    await userEvent.paste('x'.repeat(205));
    expect(campo.value).toHaveLength(200);
    expect(within(dialogo).getByText('200/200')).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Recusar' }));
    expect(recusarReserva).toHaveBeenCalledWith(101, 'x'.repeat(200));
  });
});

describe('Fila de aprovação: escolher datas da série', () => {
  it('envia recusar_ids corretos e o motivo; resumo "Aprovar X, recusar Y"', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    await userEvent.click(screen.getByRole('button', { name: 'Escolher datas…' }));
    const dialogo = screen.getByRole('dialog', { name: 'Escolher datas da série' });
    expect(within(dialogo).getByText('Aprovar 3, recusar 0.')).toBeInTheDocument();
    expect(within(dialogo).getByLabelText(/Motivo das datas recusadas/)).toBeDisabled();

    await userEvent.click(within(dialogo).getByRole('checkbox', { name: /26\/03\/2030/ }));
    await userEvent.click(within(dialogo).getByRole('checkbox', { name: /12\/03\/2030/ }));
    expect(within(dialogo).getByText('Aprovar 1, recusar 2.')).toBeInTheDocument();
    await userEvent.type(within(dialogo).getByLabelText(/Motivo das datas recusadas/), 'Feriado');

    aprovarGrupo.mockResolvedValue({ grupo: {}, reservas: [], aprovadas_ids: [121], recusadas_ids: [120, 122] });
    await userEvent.click(within(dialogo).getByRole('button', { name: 'Aprovar 1, recusar 2' }));
    expect(aprovarGrupo).toHaveBeenCalledWith(14, { recusarIds: [120, 122], motivo: 'Feriado' });
    expect(await screen.findByText('Série aprovada: 1 data aprovada, 2 recusadas.')).toBeInTheDocument();
  });

  it('teclado: caixas e botões focáveis com Tab, espaço marca, Esc fecha', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    await userEvent.click(screen.getByRole('button', { name: 'Escolher datas…' }));
    const dialogo = screen.getByRole('dialog', { name: 'Escolher datas da série' });
    expect(within(dialogo).getByRole('button', { name: 'Voltar' })).toHaveFocus();

    const caixas = within(dialogo).getAllByRole('checkbox');
    caixas[0].focus();
    await userEvent.keyboard(' ');
    expect(caixas[0]).toBeChecked();
    await userEvent.tab();
    expect(caixas[1]).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Escolher datas da série' })).not.toBeInTheDocument();
    expect(aprovarGrupo).not.toHaveBeenCalled();
  });
});

describe('Fila de aprovação: erros', () => {
  it('409 SOLICITACAO_EXPIRADA mostra o detail e recarrega a fila e o contador', async () => {
    const { atualizar } = abrir();
    await screen.findByText(/2 solicitações/);
    aprovarReserva.mockRejectedValue(
      new ErroApi({
        status: 409,
        codigo: 'SOLICITACAO_EXPIRADA',
        detail: 'O horário desta solicitação já começou; ela expirou e o horário foi liberado.',
      }),
    );
    listarSolicitacoes.mockResolvedValue([SERIE]);
    await userEvent.click(within(itemDe('Laboratório 03', 'Maria Souza')).getByRole('button', { name: 'Aprovar' }));
    expect(
      await screen.findByText('O horário desta solicitação já começou; ela expirou e o horário foi liberado.'),
    ).toBeInTheDocument();
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenCalledTimes(2));
    expect(atualizar).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText('1 solicitação, as mais urgentes primeiro.')).toBeInTheDocument());
  });

  it.each(['SOLICITACAO_JA_APROVADA', 'SOLICITACAO_RECUSADA', 'RESERVA_JA_CANCELADA'])(
    '409 %s também recarrega a fila',
    async (codigo) => {
      abrir();
      await screen.findByText(/2 solicitações/);
      recusarReserva.mockRejectedValue(new ErroApi({ status: 409, codigo, detail: `detalhe ${codigo}` }));
      await userEvent.click(screen.getByRole('button', { name: 'Recusar…' }));
      await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Recusar' }));
      expect(await screen.findByText(`detalhe ${codigo}`)).toBeInTheDocument();
      await waitFor(() => expect(listarSolicitacoes).toHaveBeenCalledTimes(2));
    },
  );

  it('422 SALA_INATIVA mostra o detail e mantém o item (o admin pode recusar)', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);
    aprovarGrupo.mockRejectedValue(
      new ErroApi({ status: 422, codigo: 'SALA_INATIVA', detail: 'Este ambiente foi desativado.' }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Aprovar série (3 datas)' }));
    expect(await screen.findByText('Este ambiente foi desativado.')).toBeInTheDocument();
    expect(listarSolicitacoes).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Recusar série…' })).toBeEnabled();
  });
});

describe('Fila de aprovação: ordenação e filtros na URL e na chamada', () => {
  it('ordem, tipo, professor, período e ambientes viram parâmetros', async () => {
    abrir();
    await screen.findByText(/2 solicitações/);

    await userEvent.selectOptions(screen.getByLabelText('Ordenar'), 'chegada');
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenLastCalledWith({ ordem: 'chegada' }));
    expect(screen.getByTestId('busca')).toHaveTextContent('?ordem=chegada');

    await userEvent.selectOptions(screen.getByLabelText('Tipo'), 'recorrente');
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenLastCalledWith({ ordem: 'chegada', tipo: 'recorrente' }));

    await screen.findByRole('option', { name: 'João Lima' });
    await userEvent.selectOptions(screen.getByLabelText('Professor'), '9');
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenLastCalledWith(expect.objectContaining({ professor_id: 9 })));

    await userEvent.type(screen.getByLabelText('De'), '2030-03-01');
    await waitFor(() => expect(listarSolicitacoes).toHaveBeenLastCalledWith(expect.objectContaining({ de: '2030-03-01' })));

    await userEvent.click(screen.getByText('Ambientes: todos'));
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Laboratório 01' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Laboratório 03' }));
    await waitFor(() =>
      expect(listarSolicitacoes).toHaveBeenLastCalledWith({
        sala_id: [5, 3],
        professor_id: 9,
        tipo: 'recorrente',
        de: '2030-03-01',
        ordem: 'chegada',
      }),
    );
    expect(screen.getByTestId('busca')).toHaveTextContent(
      '?sala=5&sala=3&professor=9&tipo=recorrente&de=2030-03-01&ordem=chegada',
    );
  });

  it('lê os filtros da URL ao abrir e ignora valores inválidos', async () => {
    abrir('/admin/solicitacoes?ordem=chegada&tipo=xyz&sala=3&sala=abc&de=ontem&ate=2030-04-01');
    await screen.findByText(/2 solicitações, por ordem de chegada/);
    expect(listarSolicitacoes).toHaveBeenCalledWith({ sala_id: [3], ate: '2030-04-01', ordem: 'chegada' });
    expect(screen.getByLabelText('Ordenar')).toHaveDisplayValue('Por ordem de chegada');
    expect(screen.getByText('Ambientes (1)')).toBeInTheDocument();
  });
});
