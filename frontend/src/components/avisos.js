import { createContext, useContext } from 'react';

export const AvisosContext = createContext({ avisar: () => {} });

/**
 * avisar(texto, tipo = 'sucesso', { duracao = 6000 }): mensagem temporária no canto da tela (aria-live).
 * `texto` pode ser texto ou elementos (ex.: com um link).
 */
export const useAvisos = () => useContext(AvisosContext);
