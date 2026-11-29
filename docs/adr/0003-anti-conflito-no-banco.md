# ADR-0003: Garantia anti-conflito com constraint de exclusão (btree_gist + tsrange)

Status: aceito (predicado alterado pelo ADR-0011; adendos 1 e 2 abaixo) · Data: 2026-11-12 · Autor: Atlas

## Contexto
Regra principal: nunca duas reservas ativas sobrepostas na mesma sala. Uma checagem só no service
(`SELECT` antes do `INSERT`) tem condição de corrida: duas requisições simultâneas veem a sala livre e
ambas gravam. Reservas canceladas permanecem na tabela (histórico) e não podem bloquear.

Alternativas consideradas:
1. UNIQUE parcial `(sala_id, data, horario_id) WHERE status='ativa'`: exige uma linha por aula (rejeitado no ADR-0002)
   e não detecta sobreposição se a grade mudar.
2. Lock pessimista (`SELECT ... FOR UPDATE` na sala / advisory lock): funciona, mas depende de todo código
   lembrar do lock.
3. **Constraint de exclusão do PostgreSQL sobre intervalo de tempo.**

## Decisão
Opção 3, mais validação no service:
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
-- em reservas:
periodo tsrange GENERATED ALWAYS AS (tsrange(data + inicio, data + fim, '[)')) STORED,
CONSTRAINT ex_reservas_sem_sobreposicao
    EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status = 'ativa')
```
- Intervalo semiaberto `[)`: aulas encostadas (08:20 fim / 08:20 início) não conflitam.
- `btree_gist` permite `=` em inteiro dentro de índice GiST.
- O service faz a checagem antes (para listar os conflitos com mensagem amigável) e trata a violação
  `23P01` / `ex_reservas_sem_sobreposicao` como o mesmo `409 CONFLITO_RESERVA`.
- Recorrência: todas as ocorrências numa única transação; uma violação desfaz tudo.
- Cancelar (`status → 'cancelada'`) tira a linha do predicado e libera o horário automaticamente.
  (Rodada 6: o predicado mudou; ver adendo 2.)

## Consequências
- Integridade garantida mesmo com concorrência e com inserções fora da API.
- Exige PostgreSQL (não roda em SQLite); os testes usam Postgres real.
- A mesma técnica é usada para impedir semestres sobrepostos (`daterange`).

## Adendo 1 (rodada 5, ticket 68, registrado no ticket 71): trava por sala na criação
Dois `INSERT` simultâneos que se sobrepõem podem dar *deadlock* dentro da própria restrição de exclusão: cada um
grava a entrada no índice GiST e depois espera a transação do outro ao conferir (SQLSTATE `40P01`, que é
`OperationalError`, não `IntegrityError`, e virava `500 ERRO_INTERNO`). Visto no log do Postgres de 19/11
(7 × "deadlock detected ... while checking exclusion constraint") e causa da falha intermitente de
`test_concorrencia_mesmo_bloco_exatamente_um_sucesso`.

Decisão: a criação de reserva (avulsa e recorrente) pega `pg_advisory_xact_lock(0x5A1A, sala_id)` (`travar_sala`)
**antes** de `buscar_conflitos`. Uma criação por vez em cada sala, até o fim da transação; salas diferentes não se
esperam. A checagem feita depois da trava já enxerga a reserva de quem terminou antes e responde `409`. A restrição
de exclusão continua como garantia final (inserções fora da API, ou código que esqueça a trava).

## Adendo 2 (rodada 6, ADR-0011): solicitações pendentes também bloqueiam
Com a aprovação do admin, o status `ativa` some e o predicado passa a ser:
```sql
CONSTRAINT ex_reservas_sem_sobreposicao
    EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente', 'aprovada'))
```
- `recusada`, `expirada` e `cancelada` não ocupam o horário (saem do predicado ao mudar de status, como o cancelamento).
- O predicado não pode usar `now()` (precisa ser imutável). Uma `pendente` cujo início já passou é tratada como
  `expirada` na leitura e só é gravada como `expirada` quando atrapalha uma escrita: na criação, dentro da trava da
  sala, as pendentes vencidas que sobrepõem o pedido viram `expirada` na mesma transação, antes do `INSERT`
  (ADR-0011, "Persistência preguiçosa").
- **Aprovar** também pega a trava da sala (reescreve linhas da restrição). Ordem fixa em todo o código: trava da
  sala → linhas por `id` (`FOR UPDATE`). Recusar, cancelar e expirar não precisam da trava.
- Migration `0004_aprovacao_reservas`: `ativa` → `aprovada`; a restrição é recriada com o predicado novo.
