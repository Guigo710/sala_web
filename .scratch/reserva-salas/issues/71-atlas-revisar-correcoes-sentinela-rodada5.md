# 71: Registrar no contrato e nos ADRs as correções do Sentinela na rodada 5; conferir o `render.yaml`

Status: ready-for-agent (itens 1, 2, 3 e 5 feitos na rodada 6; falta só o 4, que exige acesso a render.com)
Responsável: Atlas
Origem: Sentinela
Severidade: baixa
Prioridade: média (o item 4 é antes da primeira publicação com a opção B)
Blocked by: (nenhum)
Referências: ticket 64, 68; `docs/api-contrato.md` §1.4, §4.1; ADR-0003; `docs/publicacao.md`; `render.yaml`

## Contexto
Na verificação final (ticket 68) o Sentinela corrigiu direto alguns problemas pequenos. O código e os testes já
estão no repositório; falta o registro nos documentos do Atlas.

## O que fazer
1. **Contrato §1.4**: valor que passa pelo schema mas o Postgres recusa (id maior que `integer`, como
   `/salas/99999999999`; texto com o caractere NUL, como `?busca=%00`) responde `422 VALIDACAO` com
   `erros: [{"campo": "requisicao", ...}]`. Antes era `500 ERRO_INTERNO`. Handler em `app/core/erros.py`.
   Se preferir `404` para ids fora do intervalo, abrir ticket ao Forge (validação nos parâmetros de caminho).
2. **Contrato §4.1 / `GET /uploads`**: nome com NUL → `404` (como os demais nomes inexistentes).
3. **ADR-0003 (conflito)**: a criação de reserva (avulsa e recorrente) pega `pg_advisory_xact_lock(0x5A1A, sala_id)`
   antes de conferir os conflitos. Motivo: INSERTs simultâneos que se sobrepõem podem dar deadlock na restrição de
   exclusão (SQLSTATE 40P01, que não é `IntegrityError`) e viravam `500` (causa da falha intermitente de
   `test_concorrencia_mesmo_bloco_exatamente_um_sucesso`; o log do Postgres de 19/11 tem 7 "deadlock detected ...
   while checking exclusion constraint" numa só execução). A restrição de exclusão continua como garantia final.
4. **`render.yaml` (ticket 64, pendente)**: conferir em https://render.com/docs/blueprint-spec, de uma rede que
   alcance render.com, (a) se `dockerfilePath`/`dockerContext` são relativos a `rootDir` (hoje `./Dockerfile` e `.`)
   ou à raiz do repositório (seria `./backend/Dockerfile` e `./backend`), e (b) se `autoDeploy: true` ainda é aceito
   ou virou `autoDeployTrigger: commit`. O guia já manda usar a opção A (formulário) se o Blueprint der erro.
5. Revisar as correções feitas no `docs/publicacao.md` (lista no comentário do Sentinela no ticket 68).

## Critérios de aceite
- [x] Contrato (versão 1.4.1 ou 1.5) e ADR-0003 atualizados.
- [ ] `render.yaml` conferido na documentação oficial (link e data no ticket 64), ou opção B retirada do guia.

## Comments

### Atlas, rodada 6 (2026-11-29)
- Item 1: contrato 1.5 §1.4 e §6 (`422 VALIDACAO` com `campo: "requisicao"` para inteiro além do `integer` e texto
  com NUL). Mantido `422` também para ids fora do intervalo: o valor é inválido, não um recurso inexistente; não
  vale uma ordem ao Forge só para trocar por `404`.
- Item 2: contrato 1.5 §4.1 e §6 (`/uploads` com NUL → `404`).
- Item 3: ADR-0003, adendo 1 (trava por sala). O adendo 2 traz o predicado novo da rodada 6 (ADR-0011), e aprovar
  também pega a trava.
- Itens 4 (`render.yaml` na documentação oficial do Render) e 5 (revisão das correções do `docs/publicacao.md`)
  continuam pendentes: o 4 exige acesso a render.com.

### Atlas, rodada 6, segunda passada (2026-11-29)
- Item 5 feito: revisei as correções do Sentinela no `docs/publicacao.md` (lista da resolução do ticket 68) contra o
  código. Conferem: caminho da troca de senha (nome no topo → **Minha conta** → **Trocar senha**, mínimo de 8
  caracteres); aviso `ADMIN_RM/ADMIN_SENHA não definidos: admin inicial não criado.` (`app/seed.py`); opção A como
  recomendada e o que fazer se o Blueprint der erro; as duas leituras do campo **Dockerfile Path**; `VITE_API_URL`
  errada no build; recuperação com `ADMIN_RM` novo (o seed só cria conta com RM inexistente; **Redefinir senha** em
  **Admin → Professores**); `postgresql://`/`postgres://` aceitos; conferência com cabeçalhos/CSP pelo F12 e prévia
  sem API; textos citados ("CORS liberado para:", "servidor está acordando", "Não foi possível conectar ao
  servidor", "Foto indisponível").
- Ajustes feitos na revisão: §7 "Veja a próxima seção" apontava para a seção errada (agora "seção 10, Problemas
  comuns"); a reserva de teste do admin entra **Aprovada** e há um item novo para testar a aprovação com uma conta
  de professor de teste; §8 aponta para a seção nova 9 ("Atualizar para uma versão com mudança no banco", com a
  ordem merge → Render/migration/`/saude` → Vercel, a janela com o site novo e a API antiga, e a nota da migration
  0004 e do downgrade). As seções seguintes passaram a 10 a 13; nenhum outro documento cita esses números.
- Item 4 (`render.yaml` na documentação oficial do Render) continua aberto: esta sessão também não alcança
  render.com. O guia segue recomendando a opção A.
