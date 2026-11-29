import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router';
import { contarSolicitacoes } from '../api/reservas';
import { useAuth } from '../auth/contexto';
import { SolicitacoesContext } from './solicitacoes';

/**
 * Mantém o contador de solicitações pendentes do menu do admin.
 * **Sem consulta periódica** (ADR-0009, ADR-0011: não manter a API e o Neon acordados). Atualiza:
 * ao entrar (login ou recarga), a cada troca de rota, quando a aba volta a ficar visível e depois de cada
 * decisão (`atualizar()`). Professor e visitante: nenhuma chamada. Falha (rede, API dormindo): esconde o badge.
 */
export default function SolicitacoesProvider({ children }) {
  const { usuario } = useAuth();
  const ehAdmin = usuario?.papel === 'admin';
  const idUsuario = usuario?.id;
  const { pathname } = useLocation();
  const [estado, setEstado] = useState({ solicitacoes: null, carregado: false });
  const pedido = useRef(0);

  const atualizar = useCallback(() => {
    if (!ehAdmin) return Promise.resolve();
    const meu = ++pedido.current;
    return contarSolicitacoes().then(
      (r) => {
        if (meu === pedido.current) setEstado({ solicitacoes: Number(r?.solicitacoes) || 0, carregado: true });
      },
      () => {
        if (meu === pedido.current) setEstado({ solicitacoes: null, carregado: true });
      },
    );
  }, [ehAdmin]);

  // Login/logout e troca de papel: zera e busca de novo.
  useEffect(() => {
    pedido.current += 1;
    setEstado({ solicitacoes: null, carregado: false });
  }, [ehAdmin, idUsuario]);

  // Ao entrar e a cada troca de rota.
  useEffect(() => {
    atualizar();
  }, [atualizar, pathname, idUsuario]);

  // Quando a aba volta a ficar visível.
  useEffect(() => {
    if (!ehAdmin) return undefined;
    const aoMudarVisibilidade = () => {
      if (document.visibilityState === 'visible') atualizar();
    };
    document.addEventListener('visibilitychange', aoMudarVisibilidade);
    return () => document.removeEventListener('visibilitychange', aoMudarVisibilidade);
  }, [ehAdmin, atualizar]);

  const valor = useMemo(
    () => ({ solicitacoes: ehAdmin ? estado.solicitacoes : null, carregado: ehAdmin && estado.carregado, atualizar }),
    [ehAdmin, estado, atualizar],
  );

  return <SolicitacoesContext.Provider value={valor}>{children}</SolicitacoesContext.Provider>;
}
