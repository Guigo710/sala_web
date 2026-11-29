# ADR-0011: Reservas com aprovação do admin e expiração sem worker

Status: aceito · Data: 2026-11-29 · Autor: Atlas · Rodada 6 · **Altera o ADR-0003** (predicado da restrição de
exclusão) e o fluxo de criação de reservas do contrato até a 1.4.

## Contexto
Regra nova do dono: o professor não reserva mais direto. O pedido dele vira uma **solicitação** que o admin aprova ou
recusa; sem aprovação não há reserva. Decisões do dono (`decisoes.md`, "Aprovação de reservas"):
1. A solicitação **pendente bloqueia o horário**: quem pediu primeiro segura a sala; os outros veem "aguardando
   aprovação" e não conseguem pedir o mesmo horário. Recusar libera.
2. Recorrência: o admin aprova ou recusa a **série inteira** com um clique, ou recusa **datas específicas** e aprova o resto.
3. Reserva feita pelo admin (inclusive em nome de um professor) **já nasce aprovada**.
4. Sem resposta até o **início da aula**, o pedido **expira** e o horário é liberado. A fila do admin vem por urgência.

Restrição de infraestrutura (ADR-0009): a API roda no Render Free, que **dorme** após 15 minutos sem tráfego, e o
Neon suspende o banco. Não há processo em segundo plano confiável (cron, worker, `pg_cron`), e "ping" para manter
acordado é proibido pelo ADR-0009.

Restrição técnica: o predicado `WHERE` de uma restrição de exclusão do PostgreSQL só aceita expressões
**imutáveis**. `now()` não pode entrar nele. Logo o banco não consegue, sozinho, deixar de considerar uma pendente
cujo início já passou.

## Alternativas para a expiração
| Opção | Avaliação |
|---|---|
| Worker/cron que marca `expirada` | Não existe no Render Free dormindo; serviço de cron externo = mais uma conta e acorda a API à toa. Rejeitada. |
| Varredura global (`UPDATE ... SET status='expirada'`) no começo de toda requisição | Escrita em rota pública `GET`, travas de linha concorrentes entre leituras, risco de *deadlock* entre varreduras que pegam as mesmas linhas em ordem diferente. Rejeitada. |
| **Status efetivo calculado na leitura + persistência preguiçosa só nas escritas que precisam** | Nenhuma escrita em `GET`; correto a qualquer momento, mesmo com a API recém-acordada; o banco só é atualizado quando a linha atrapalha uma escrita. **Escolhida.** |

## Decisão

### Ciclo de status
```
              aprovar (admin)            cancelar (dono antes do início; admin sempre)
  pendente ───────────────────▶ aprovada ──────────────────────────────▶ cancelada
     │  │  └── recusar (admin) ──▶ recusada
     │  └───── início da aula sem resposta ──▶ expirada
     └──────── cancelar (dono ou admin, antes do início) ──▶ cancelada
```
- `pendente` e `aprovada` **ocupam o horário** (bloqueiam outras reservas). `recusada`, `expirada` e `cancelada` não.
- Estados finais: `recusada`, `expirada`, `cancelada`. Nenhuma transição sai deles.
- Professor cria `pendente`; admin cria `aprovada` (também em nome de outro), com `decidida_por_id` = o próprio admin.
- O status `ativa` deixa de existir: a migration `0004_aprovacao_reservas` converte toda `ativa` em `aprovada`.

### Restrição de exclusão (substitui o predicado do ADR-0003)
```sql
CONSTRAINT ex_reservas_sem_sobreposicao
    EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente', 'aprovada'))
```
A garantia continua no banco: duas linhas que ocupam o horário nunca se sobrepõem, nem com concorrência. Aprovar
nunca gera conflito (a pendente já segurava o horário).

### Status efetivo (expiração na leitura)
Uma linha gravada como `pendente` cujo início (`data + inicio`) já chegou **é** `expirada`, mesmo antes de o banco
ser atualizado:
```
status_efetivo = 'expirada'  se status = 'pendente' e agora >= data + inicio
               = status      nos demais casos
```
- "Agora" é o relógio do servidor no fuso `TZ` (contrato §1.7), comparado com `data + inicio` sem fuso, como já se
  faz em `DATA_PASSADA` e `RESERVA_JA_INICIADA`.
- **Toda** resposta da API mostra o status efetivo (`Reserva.status`, `Conflito.status`, disponibilidade, fila,
  contador, filtros `status=`). Nenhuma leitura compara `status = 'pendente'` cru: o backend tem **um** lugar que
  define a regra, em Python (para objetos) e em SQL (para filtros), ex.:
  ```sql
  CASE WHEN status = 'pendente' AND (data + inicio) <= :agora THEN 'expirada' ELSE status END
  ```
  Filtro "pendentes de verdade": `status = 'pendente' AND (data + inicio) > :agora`, que usa o índice parcial
  `ix_reservas_pendentes (data, inicio) WHERE status = 'pendente'`.
- Rotas `GET` **nunca escrevem**.

### Persistência preguiçosa (quando o banco é atualizado)
A linha vencida só precisa virar `expirada` no banco quando atrapalha a restrição de exclusão, ou seja, quando uma
**nova** linha vai ocupar um período que a sobrepõe. Isso acontece de verdade: pendente das 07:30 às 09:10 (2 aulas)
sem resposta; às 08:00 alguém pede a 2ª aula (08:20–09:10), que ainda não começou. Para a API a pendente expirou;
para a restrição ela ainda está lá e o `INSERT` falharia.

Por isso:
1. **Criação** (avulsa e recorrente), dentro da trava da sala (`pg_advisory_xact_lock(0x5A1A, sala_id)`, ADR-0003):
   busca as linhas que sobrepõem o pedido com `status IN ('pendente','aprovada')`; as pendentes vencidas são
   trancadas em ordem de `id` (`FOR UPDATE`) e gravadas como `expirada` **na mesma transação**; as demais são o
   conflito (`409 CONFLITO_RESERVA`). Depois vem o `INSERT`. Se a transação falhar, a expiração volta junto (sem
   problema: a leitura continua mostrando `expirada`).
2. **Decisões e cancelamento** (aprovar, recusar, cancelar, avulsa ou série): ao trancar uma linha que já venceu,
   o service grava `expirada` e responde `409 SOLICITACAO_EXPIRADA` (avulsa) ou a deixa de fora (série), com
   `commit` antes de responder.
3. Linhas vencidas que ninguém toca podem ficar `pendente` no banco para sempre; isso é aceito, porque todas as
   leituras usam o status efetivo. Não há varredura global.

### Concorrência
- A trava por sala continua só na criação e passa também para **aprovar** (avulsa e série), que reescreve linhas da
  restrição. Ordem fixa: trava da sala → linhas por `id`. Recusar, cancelar e expirar só tiram linhas do predicado e
  não pegam a trava (trancam as linhas por `id`). Com essa ordem não há ciclo de espera.
- Admin aprovando no instante em que a aula começa: o mesmo relógio decide; quem chegar depois do início recebe
  `409 SOLICITACAO_EXPIRADA`.

### Decisão do admin
- Avulsa ou uma ocorrência: `POST /reservas/{id}/aprovar` e `POST /reservas/{id}/recusar` (motivo opcional).
- Série: `POST /reservas/grupos/{id}/aprovar` (com `recusar_ids` opcional: recusa essas e aprova as demais
  pendentes, numa transação) e `POST /reservas/grupos/{id}/recusar`.
- Fila: `GET /reservas/solicitacoes`, um item por reserva avulsa pendente e um por série com alguma ocorrência
  pendente, ordenada por urgência (`expira_em` = início da ocorrência pendente mais próxima). Contador:
  `GET /reservas/solicitacoes/contagem`.
- Aprovar confere de novo sala ativa e conta do professor ativa (`422 SALA_INATIVA`, `422 PROFESSOR_INATIVO`); a
  saída para o admin nesses casos é recusar.

## Consequências
- O professor não tem mais confirmação imediata; o horário fica seguro desde o pedido, então ninguém "rouba" a vaga
  enquanto o admin não responde.
- Um professor pode segurar horários com pedidos que o admin ainda não viu (inclusive uma série inteira). Aceito na
  v1: a fila mostra tudo por urgência e recusar libera na hora. Limite de pendentes por professor fica para o futuro.
- Sem e-mail (fora da v1): o professor descobre a decisão em "Minhas reservas"; o admin, pelo contador no menu.
- O contador **não** faz consulta periódica (ADR-0009: nada de manter a API e o Neon acordados): o frontend atualiza
  ao navegar, ao voltar o foco para a aba e depois de cada decisão.
- Pedido feito poucos minutos antes da aula pode expirar antes de alguém ver. Aceito; o professor vê `expirada`.
- `status` deixa de ter `ativa`: mudança incompatível para clientes antigos. O backend aceita `status=ativa` nos
  filtros como sinônimo obsoleto de "ocupa o horário" (`pendente` + `aprovada`) durante a transição; Vercel e Render
  publicam separados (ADR-0009), então por alguns minutos o frontend antigo verá status que não conhece.
- Banco com linhas `pendente` vencidas é normal; quem consultar o banco direto (fora da API) deve aplicar a regra
  do status efetivo.
- Implementação: tickets 80 a 84 (Forge), 85 a 88 (Pixel), 89 (Sentinela). Contrato 1.5.
