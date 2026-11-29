import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { contarSolicitacoes } from '../api/reservas';
import { AuthContext } from '../auth/contexto';
import AdminInicio from '../pages/admin/AdminInicio';
import { ADMIN, PROFESSOR, authFalso } from '../testes/render';
import Cabecalho from './Cabecalho';
import SolicitacoesProvider from './SolicitacoesProvider';
import { useContadorSolicitacoes } from './solicitacoes';

vi.mock('../api/reservas', () => ({ contarSolicitacoes: vi.fn() }));

const contagem = (n) => ({ solicitacoes: n, reservas: n * 2, proxima_expiracao: n ? '2030-03-05T07:30:00-03:00' : null });

function BotaoDecidir() {
  const { atualizar } = useContadorSolicitacoes();
  return (
    <button type="button" onClick={atualizar}>
      decidir
    </button>
  );
}

function montar(usuario = ADMIN, rota = '/agenda') {
  return render(
    <MemoryRouter initialEntries={[rota]}>
      <AuthContext.Provider value={authFalso(usuario)}>
        <SolicitacoesProvider>
          <Cabecalho />
          <Link to="/ambientes">ir para ambientes</Link>
          <BotaoDecidir />
          <Routes>
            <Route path="/admin" element={<AdminInicio />} />
            <Route path="/admin/solicitacoes" element={<p>fila</p>} />
            <Route path="/admin/ambientes" element={<p>ambientes admin</p>} />
            <Route path="*" element={null} />
          </Routes>
        </SolicitacoesProvider>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

const linkAdmin = () => screen.getByRole('link', { name: /^Admin( \d| solicitaç|$)/ });

beforeEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
  contarSolicitacoes.mockResolvedValue(contagem(3));
});
afterEach(() => vi.useRealTimers());

describe('contador de solicitações no menu (ticket 88)', () => {
  it('badge aparece com o número e um nome acessível', async () => {
    montar();
    await waitFor(() => expect(linkAdmin()).toHaveAccessibleName('Admin 3 solicitações aguardando aprovação'));
    expect(screen.getByRole('img', { name: '3 solicitações aguardando aprovação' })).toHaveTextContent('3');
  });

  it('singular com 1 e some com 0', async () => {
    contarSolicitacoes.mockResolvedValue(contagem(1));
    montar();
    expect(await screen.findByRole('img', { name: '1 solicitação aguardando aprovação' })).toBeInTheDocument();
    contarSolicitacoes.mockResolvedValue(contagem(0));
    await userEvent.click(screen.getByRole('button', { name: 'decidir' }));
    await waitFor(() => expect(screen.queryByRole('img', { name: /aguardando aprovação/ })).not.toBeInTheDocument());
    expect(linkAdmin()).toHaveAccessibleName('Admin');
  });

  it('não é buscado para professor (nem para visitante)', async () => {
    montar(PROFESSOR);
    await userEvent.click(screen.getByRole('link', { name: 'ir para ambientes' }));
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    expect(contarSolicitacoes).not.toHaveBeenCalled();
  });

  it('falha (rede, API dormindo) só esconde o badge, sem erro na tela', async () => {
    contarSolicitacoes.mockRejectedValue(new Error('rede'));
    montar();
    await waitFor(() => expect(contarSolicitacoes).toHaveBeenCalled());
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('atualiza ao trocar de rota, ao voltar o foco da aba e depois de uma decisão', async () => {
    montar();
    await screen.findByRole('img', { name: /3 solicitações/ });
    const inicial = contarSolicitacoes.mock.calls.length;

    await userEvent.click(screen.getByRole('link', { name: 'ir para ambientes' }));
    await waitFor(() => expect(contarSolicitacoes).toHaveBeenCalledTimes(inicial + 1));

    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    expect(contarSolicitacoes).toHaveBeenCalledTimes(inicial + 1); // escondida: nada
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    await waitFor(() => expect(contarSolicitacoes).toHaveBeenCalledTimes(inicial + 2));

    contarSolicitacoes.mockResolvedValue(contagem(2));
    await userEvent.click(screen.getByRole('button', { name: 'decidir' }));
    expect(await screen.findByRole('img', { name: '2 solicitações aguardando aprovação' })).toBeInTheDocument();
  });

  it('sem timer periódico: com relógio falso, avançar 10 minutos não gera chamada', async () => {
    vi.useFakeTimers();
    const intervalo = vi.spyOn(globalThis, 'setInterval');
    montar();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    const chamadas = contarSolicitacoes.mock.calls.length;
    expect(chamadas).toBeGreaterThan(0);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10 * 60 * 1000);
    });
    expect(contarSolicitacoes).toHaveBeenCalledTimes(chamadas);
    expect(intervalo).not.toHaveBeenCalled();
    intervalo.mockRestore();
  });

  it('/admin vai para a fila quando há pendentes e para ambientes quando não há', async () => {
    montar(ADMIN, '/admin');
    expect(await screen.findByText('fila')).toBeInTheDocument();
  });

  it('/admin sem pendentes vai para ambientes', async () => {
    contarSolicitacoes.mockResolvedValue(contagem(0));
    montar(ADMIN, '/admin');
    expect(await screen.findByText('ambientes admin')).toBeInTheDocument();
  });
});
