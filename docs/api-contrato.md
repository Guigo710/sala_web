# Contrato da API: sala_web v1

Responsável: Atlas. **Forge implementa e Pixel consome exatamente este documento.**
Mudanças no contrato só via ticket `Responsável: Atlas`. Regras de negócio detalhadas: `.scratch/reserva-salas/spec.md`.
Versão: **1.6** (2026-11-29). O que mudou desde a 1.0 está no §7 (Histórico).
Rodada 6 (1.5): reservas passam a precisar de **aprovação do admin** (ADR-0011): status novos (§2.3), fila e decisões (§4.11).
1.6: só esclarecimentos do §4.11 (ticket 90), sem mudança de código.

Sumário
1. Convenções gerais
2. Modelo de dados (PostgreSQL 16)
3. Objetos JSON
4. Rotas
   - 4.1 Saúde e estáticos · 4.2 Auth · 4.3 Salas · 4.4 Fotos · 4.5 Equipamentos · 4.6 Softwares
   - 4.7 Professores · 4.8 Horários de aula · 4.9 Semestres · 4.10 Reservas · 4.11 Aprovação de reservas (admin)
5. Matriz de permissões
6. Catálogo de códigos de erro
7. Histórico de mudanças

---

## 1. Convenções gerais

### 1.1 Base, formato e nomes
- Base URL: `http://localhost:8000` no Compose; na publicação, a URL do web service no Render, ex.:
  `https://sala-web-api.onrender.com` (ADR-0009). O frontend usa `VITE_API_URL`. **Sem prefixo** de versão; rotas
  **sem barra final** (`/salas`, nunca `/salas/`).
- Na publicação a API pode estar **dormindo** (Render Free): a primeira requisição depois de 15 minutos sem tráfego
  demora cerca de 1 minuto e depois responde normalmente. Não é erro; o cliente deve esperar (ADR-0009, ticket 66).
- Corpo e respostas em JSON UTF-8 (`Content-Type: application/json`), exceto upload de foto (`multipart/form-data`).
- Tamanho máximo do corpo: **1 MB** em todas as rotas, exceto o upload de foto (§4.4). Acima disso →
  `413 CORPO_GRANDE` ("A requisição passa do tamanho máximo de 1 MB."), com ou sem `Content-Length`
  (corpo `chunked` é contado enquanto chega e a leitura para ao passar do limite). O maior corpo legítimo da API
  tem poucos KB; o Pixel não precisa conferir antes de enviar.
- Nomes de campos em `snake_case` e em português.
- IDs são inteiros (`integer`, `serial` no banco).
- Listas são devolvidas como **array JSON puro**, sem paginação na v1.
- Campos opcionais ausentes na resposta aparecem como `null` (nunca omitidos).

### 1.2 Datas e horas
- Fuso de referência: `America/Sao_Paulo` (variável `TZ`). "Agora" = hora local do servidor nesse fuso.
- Data: `"YYYY-MM-DD"` (ex.: `"2026-09-15"`).
- Hora: `"HH:MM"` 24h, sem segundos (ex.: `"07:30"`). O backend aceita `"HH:MM:SS"` na entrada, **descarta os segundos** ao gravar e sempre responde `"HH:MM"`.
- Data-hora (`criado_em`, `expira_em`, ...): ISO 8601 com fuso, ex.: `"2026-09-01T10:15:00-03:00"`.
- Dia da semana: inteiro ISO, **1 = segunda … 6 = sábado, 7 = domingo** (Python `date.isoweekday()`).
  Atenção Pixel: FullCalendar usa 0 = domingo; converter com `iso % 7`.

### 1.3 Autenticação
- Header `Authorization: Bearer <token>`.
- Três níveis de acesso, usados em todo o documento:
  - **público**: não exige token. Se um token válido vier, ele é usado (ex.: `pode_cancelar`, `pode_decidir`, `motivo_recusa`); token inválido numa rota pública é **ignorado** (tratado como visitante).
  - **professor**: exige token válido de conta ativa com papel `professor` **ou** `admin`.
  - **admin**: exige token válido de conta ativa com papel `admin`.
- Sem token / token inválido / expirado / revogado (`ver` diferente de `token_versao`, ADR-0008) / conta inativa em rota protegida → `401 NAO_AUTENTICADO`.
- Token válido sem papel suficiente → `403 SEM_PERMISSAO`.

### 1.4 Envelope de erro (todas as respostas 4xx)
```json
{
  "detail": "Mensagem em português, pronta para mostrar ao usuário.",
  "codigo": "CODIGO_DE_ERRO"
}
```
Campos extras, só quando indicados:
- `erros` (apenas `codigo = VALIDACAO`, status 422): lista de `{ "campo": "body.capacidade", "mensagem": "deve ser maior que 0" }`.
  O backend substitui o handler padrão de `RequestValidationError` do FastAPI para produzir esse formato.
- `conflitos` (apenas `codigo = CONFLITO_RESERVA`, status 409): lista de objetos `Conflito` (§3.12).

Erros 500 seguem o mesmo envelope com `codigo = ERRO_INTERNO` e mensagem genérica (sem stack trace).

Valor que passa pelo schema mas o PostgreSQL recusa (contrato 1.5, ticket 71; o backend já faz assim desde a
rodada 5): inteiro além do `integer` do banco (ex.: `GET /salas/99999999999`, `?sala_id=3000000000`) ou texto com o
caractere NUL (ex.: `?busca=%00`, `"rm": "a\u0000b"`) → `422 VALIDACAO` com
`erros: [{"campo": "requisicao", "mensagem": "número grande demais ou caractere inválido"}]` e
`detail` "Dados inválidos: valor fora do permitido." (antes era `500 ERRO_INTERNO`). O `campo` é sempre `requisicao`:
o backend não sabe qual parâmetro foi. Ids fora do intervalo respondem `422`, não `404`. Exceção: `GET /uploads/...`
com NUL no nome responde `404` (§4.1).

Erros gerados pelo próprio framework (rota/método inexistente, corpo multipart malformado, ...) também usam o
envelope, com os códigos genéricos do §6 (`NAO_ENCONTRADO`, `METODO_NAO_PERMITIDO`, `REQUISICAO_INVALIDA`,
`ERRO_HTTP`). **Pixel:** trate qualquer `codigo` que não conheça mostrando o `detail`; não dependa de a lista
do §6 ser fechada.

### 1.5 CORS
Origens permitidas em `CORS_ORIGENS` (separadas por vírgula; padrão `http://localhost:5173`). Métodos `GET, POST, PUT, PATCH, DELETE`; headers `Authorization, Content-Type`.
- Comparação **exata** de origem (esquema + host + porta). A API tira a barra final de cada item
  (`https://x.vercel.app/` vale como `https://x.vercel.app`), registra no log as origens aceitas ao iniciar e
  **recusa subir** com `*`. Sem curingas nem expressões regulares.
- Publicação (ADR-0009): `CORS_ORIGENS` = origem do site oficial do Vercel (ex.: `https://sala-web.vercel.app`).
  As **implantações de prévia** do Vercel têm outras origens e **não** acessam a API, a menos que a URL do branch
  seja acrescentada em `CORS_ORIGENS`.
**Toda** resposta, inclusive as de erro (`4xx`, `413` recusado pelo `Content-Length` ou no meio da leitura, `500`),
leva os cabeçalhos CORS quando a origem é permitida. Sem eles o navegador esconde o envelope e o frontend só vê "sem conexão".

### 1.6 Semântica de `PUT`
- `PUT` **substitui** o recurso inteiro (campos editáveis). Campo opcional omitido é gravado como `null`.
- Campos que no `POST` têm valor padrão (ex.: `ativo`) são **obrigatórios no `PUT`**: omitir `ativo` num `PUT`
  é `422 VALIDACAO` (evita reativar sem querer um ambiente ou aula desativados).
- Não há `PATCH` parcial na v1 (exceto a legenda de foto, §4.4). Para ativar/desativar, o cliente lê o recurso
  (`GET /salas/{id}`, ou o item já listado) e envia o `PUT` completo com `ativo` trocado.

### 1.7 Relógio ("agora")
- "Agora" é sempre o relógio do **servidor** no fuso `TZ` (§1.2). Os campos `passou` (disponibilidade),
  `pode_cancelar`, `pode_decidir` e o **status efetivo** da reserva (`pendente` que vira `expirada` no início da
  aula, §2.4) são calculados no servidor e são a referência.
- O cliente pode usar o próprio relógio só para **dicas de interface** (desabilitar um dia passado no calendário,
  estimar quantas ocorrências serão canceladas, mostrar "expira em 2 h"). A decisão final é do servidor
  (`DATA_PASSADA`, `RESERVA_JA_INICIADA`, `SOLICITACAO_EXPIRADA`, contagens devolvidas pelas rotas de grupo).

### 1.8 Limites de texto em credenciais
| Campo | Limite | Fora do limite |
|---|---|---|
| `rm` no login | 1–50 caracteres | `422 VALIDACAO` |
| `senha` no login, `senha_atual` | 1–128 caracteres | `422 VALIDACAO` |
| `senha` (criação de conta), `nova_senha` | 8–128 caracteres | `422 VALIDACAO` |
| `rm` na criação de conta | regex `^[A-Za-z0-9]{3,20}$` | `422 VALIDACAO` |

O bcrypt só considera os primeiros 72 bytes da senha (ADR-0004); senhas maiores são aceitas, mas o excedente não conta.

### 1.9 Cabeçalhos de segurança
Toda resposta da API (JSON, erros e `/uploads`) leva:
- `X-Content-Type-Options: nosniff`;
- `X-Frame-Options: DENY`;
- `Referrer-Policy: no-referrer`.

Fotos servidas com sucesso em `/uploads/...` (`200` e `304`) levam também `Content-Disposition: inline`,
`Content-Security-Policy: default-src 'none'; sandbox` e
**`Cache-Control: public, max-age=31536000, immutable`** (contrato 1.4; era `max-age=86400`): o nome tem um UUID e o
conteúdo de um nome nunca muda (não existe "trocar" uma foto, só excluir e enviar outra). Os `200` levam ainda
`Content-Type` (hoje sempre `image/jpeg`), `Content-Length` e `ETag` forte (`"<uuid>"`); ver §4.1.
Sem `Cross-Origin-Resource-Policy` restritivo (frontend e API têm origens diferentes na publicação).
Nada disso muda o uso pelo frontend: as fotos continuam em `<img src>`, que não depende de CSP do arquivo nem de frames.

---

## 2. Modelo de dados (PostgreSQL 16)

Migrations com Alembic. A primeira migration cria a extensão:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
```

Migrations existentes: `0001_inicial` (tudo do §2.1, exceto o abaixo), `0002_token_versao` (contrato 1.2),
`0003_fotos_no_banco` (contrato 1.4, ADR-0010) e `0004_aprovacao_reservas` (contrato 1.5, ADR-0011):

```sql
-- 0002_token_versao
ALTER TABLE professores ADD COLUMN token_versao integer NOT NULL DEFAULT 0;

-- 0003_fotos_no_banco
ALTER TABLE fotos_sala ADD COLUMN conteudo  bytea;
ALTER TABLE fotos_sala ADD COLUMN tipo_mime varchar(30);
ALTER TABLE fotos_sala ADD COLUMN tamanho   integer;
ALTER TABLE fotos_sala ALTER COLUMN conteudo SET STORAGE EXTERNAL;  -- JPEG não comprime

-- 0004_aprovacao_reservas (ADR-0011). Tudo numa transação.
ALTER TABLE reservas DROP CONSTRAINT ex_reservas_sem_sobreposicao;
ALTER TABLE reservas DROP CONSTRAINT reservas_status_check;
ALTER TABLE reservas DROP CONSTRAINT ck_reservas_cancelamento;
ALTER TABLE reservas ADD COLUMN decidida_em     timestamptz;
ALTER TABLE reservas ADD COLUMN decidida_por_id integer REFERENCES professores(id) ON DELETE RESTRICT;
ALTER TABLE reservas ADD COLUMN motivo_recusa   varchar(200);
UPDATE reservas SET status = 'aprovada' WHERE status = 'ativa';   -- reservas existentes viram aprovadas
ALTER TABLE reservas ALTER COLUMN status SET DEFAULT 'pendente';
ALTER TABLE reservas ADD CONSTRAINT reservas_status_check
    CHECK (status IN ('pendente','aprovada','recusada','expirada','cancelada'));
ALTER TABLE reservas ADD CONSTRAINT ck_reservas_cancelamento CHECK (...);   -- texto no §2.1
ALTER TABLE reservas ADD CONSTRAINT ck_reservas_decisao CHECK (...);        -- texto no §2.1
ALTER TABLE reservas ADD CONSTRAINT ex_reservas_sem_sobreposicao
    EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente','aprovada'));
CREATE INDEX ix_reservas_pendentes ON reservas (data, inicio) WHERE status = 'pendente';
```
`downgrade` da 0004 (perde informação, aceito): `pendente` e `aprovada` → `ativa`; `recusada` e `expirada` →
`cancelada` com `cancelada_em = coalesce(decidida_em, now())`, `cancelada_por_id = coalesce(decidida_por_id,
criado_por_id)` e `motivo_cancelamento = coalesce(motivo_recusa, motivo_cancelamento)`; depois recria as
restrições antigas e remove as colunas e o índice. As reservas aprovadas migradas ficam com `decidida_em` e
`decidida_por_id` nulos (não houve decisão de ninguém).

Depois das migrations, o `CMD` do backend roda o seed (ADR-0006) e `python -m app.importar_fotos`, que leva para o
banco as fotos antigas ainda em disco (`UPLOAD_DIR`) e é idempotente (ADR-0010).

Todas as tabelas têm PK `id serial` (exceto as de associação). `criado_em`/`atualizado_em` são `timestamptz NOT NULL DEFAULT now()`; `atualizado_em` é atualizado pelo ORM (`onupdate`).

### 2.1 DDL de referência

```sql
-- Contas (professores e admins na mesma tabela)
CREATE TABLE professores (
    id             serial PRIMARY KEY,
    rm             varchar(20)  NOT NULL UNIQUE,          -- regex ^[A-Za-z0-9]{3,20}$
    nome           varchar(120) NOT NULL,
    email          varchar(160),
    senha_hash     varchar(255) NOT NULL,                 -- bcrypt
    papel          varchar(20)  NOT NULL DEFAULT 'professor'
                   CHECK (papel IN ('professor', 'admin')),
    ativo          boolean      NOT NULL DEFAULT true,
    token_versao   integer      NOT NULL DEFAULT 0,       -- ADR-0008; migration 0002; nunca exposto no JSON
    criado_em      timestamptz  NOT NULL DEFAULT now(),
    atualizado_em  timestamptz  NOT NULL DEFAULT now()
);

-- Ambientes (salas e laboratórios)
CREATE TABLE salas (
    id             serial PRIMARY KEY,
    nome           varchar(80)  NOT NULL UNIQUE,
    tipo           varchar(30)  NOT NULL
                   CHECK (tipo IN ('sala','lab_informatica','lab_ciencias','lab_outro','auditorio','outro')),
    descricao      text,
    capacidade     integer      NOT NULL CHECK (capacidade > 0),
    localizacao    varchar(120),                          -- ex.: "Bloco A, 2º andar"
    ativo          boolean      NOT NULL DEFAULT true,
    criado_em      timestamptz  NOT NULL DEFAULT now(),
    atualizado_em  timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE fotos_sala (
    id         serial PRIMARY KEY,
    sala_id    integer      NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    arquivo    varchar(255) NOT NULL UNIQUE,              -- nome público: "salas/3/<uuid>.jpg" (url = "/uploads/" || arquivo)
    conteudo   bytea,                                     -- JPEG já reduzido (ADR-0010); NULL só em foto antiga não encontrada na importação
    tipo_mime  varchar(30),                               -- "image/jpeg"
    tamanho    integer,                                   -- bytes de conteudo
    legenda    varchar(200),
    ordem      integer      NOT NULL DEFAULT 0,
    criado_em  timestamptz  NOT NULL DEFAULT now()
);
CREATE INDEX ix_fotos_sala_sala_ordem ON fotos_sala (sala_id, ordem);

CREATE TABLE equipamentos (
    id         serial PRIMARY KEY,
    nome       varchar(80) NOT NULL UNIQUE,
    descricao  text
);

CREATE TABLE sala_equipamentos (
    sala_id         integer NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    equipamento_id  integer NOT NULL REFERENCES equipamentos(id) ON DELETE CASCADE,
    quantidade      integer NOT NULL DEFAULT 1 CHECK (quantidade > 0),
    especificacao   varchar(255),                         -- ex.: "i5 10ª geração, 16 GB RAM, SSD 256 GB"
    PRIMARY KEY (sala_id, equipamento_id)
);

CREATE TABLE softwares (
    id         serial PRIMARY KEY,
    nome       varchar(80) NOT NULL,
    versao     varchar(40),
    categoria  varchar(60),                               -- texto livre: "IDE", "Banco de dados", ...
    CONSTRAINT uq_softwares_nome_versao UNIQUE NULLS NOT DISTINCT (nome, versao)
);

CREATE TABLE sala_softwares (
    sala_id      integer NOT NULL REFERENCES salas(id) ON DELETE CASCADE,
    software_id  integer NOT NULL REFERENCES softwares(id) ON DELETE CASCADE,
    PRIMARY KEY (sala_id, software_id)
);

-- Grade de aulas (slots)
CREATE TABLE horarios_aula (
    id           serial PRIMARY KEY,
    turno        varchar(10) NOT NULL CHECK (turno IN ('manha','tarde','noite')),
    ordem        smallint    NOT NULL CHECK (ordem > 0),   -- 1ª, 2ª, ... aula do turno
    inicio       time        NOT NULL,
    fim          time        NOT NULL,
    dias_semana  smallint[]  NOT NULL,                     -- ISO 1..7
    ativo        boolean     NOT NULL DEFAULT true,
    CONSTRAINT ck_horarios_fim_maior CHECK (fim > inicio),
    CONSTRAINT ck_horarios_dias CHECK (
        cardinality(dias_semana) > 0
        AND dias_semana <@ ARRAY[1,2,3,4,5,6,7]::smallint[]
    ),
    CONSTRAINT uq_horarios_turno_ordem UNIQUE (turno, ordem)
);

CREATE TABLE semestres (
    id           serial PRIMARY KEY,
    nome         varchar(20) NOT NULL UNIQUE,              -- ex.: "2026-2"
    data_inicio  date        NOT NULL,
    data_fim     date        NOT NULL,
    CONSTRAINT ck_semestres_datas CHECK (data_fim > data_inicio),
    CONSTRAINT ex_semestres_sem_sobreposicao
        EXCLUDE USING gist (daterange(data_inicio, data_fim, '[]') WITH &&)
);

CREATE TABLE grupos_recorrencia (
    id             serial PRIMARY KEY,
    sala_id        integer  NOT NULL REFERENCES salas(id) ON DELETE RESTRICT,
    professor_id   integer  NOT NULL REFERENCES professores(id) ON DELETE RESTRICT,
    semestre_id    integer  NOT NULL REFERENCES semestres(id) ON DELETE RESTRICT,
    dia_semana     smallint NOT NULL CHECK (dia_semana BETWEEN 1 AND 7),
    inicio         time     NOT NULL,
    fim            time     NOT NULL,
    criado_por_id  integer  NOT NULL REFERENCES professores(id) ON DELETE RESTRICT,
    criado_em      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE reservas (
    id                    serial PRIMARY KEY,
    sala_id               integer  NOT NULL REFERENCES salas(id) ON DELETE RESTRICT,
    professor_id          integer  NOT NULL REFERENCES professores(id) ON DELETE RESTRICT,
    data                  date     NOT NULL,
    inicio                time     NOT NULL,              -- snapshot do início da 1ª aula
    fim                   time     NOT NULL,              -- snapshot do fim da última aula
    periodo               tsrange  GENERATED ALWAYS AS (tsrange(data + inicio, data + fim, '[)')) STORED,
    horario_inicio_id     integer  NOT NULL REFERENCES horarios_aula(id) ON DELETE RESTRICT,
    horario_fim_id        integer  NOT NULL REFERENCES horarios_aula(id) ON DELETE RESTRICT,
    quantidade_aulas      smallint NOT NULL CHECK (quantidade_aulas > 0),
    status                varchar(12) NOT NULL DEFAULT 'pendente'
                          CHECK (status IN ('pendente','aprovada','recusada','expirada','cancelada')),
    observacao            varchar(200),
    grupo_recorrencia_id  integer  REFERENCES grupos_recorrencia(id) ON DELETE RESTRICT,
    criado_por_id         integer  NOT NULL REFERENCES professores(id) ON DELETE RESTRICT,
    criado_em             timestamptz NOT NULL DEFAULT now(),
    cancelada_em          timestamptz,
    cancelada_por_id      integer  REFERENCES professores(id) ON DELETE RESTRICT,
    motivo_cancelamento   varchar(200),
    decidida_em           timestamptz,                    -- aprovação/recusa (0004); na criação pelo admin = criado_em
    decidida_por_id       integer  REFERENCES professores(id) ON DELETE RESTRICT,
    motivo_recusa         varchar(200),                   -- opcional; só em recusada

    CONSTRAINT ck_reservas_fim_maior CHECK (fim > inicio),
    CONSTRAINT ck_reservas_cancelamento CHECK (
        (status <> 'cancelada' AND cancelada_em IS NULL AND cancelada_por_id IS NULL)
     OR (status =  'cancelada' AND cancelada_em IS NOT NULL AND cancelada_por_id IS NOT NULL)
    ),
    CONSTRAINT ck_reservas_decisao CHECK (
        (status IN ('pendente','expirada') AND decidida_em IS NULL AND decidida_por_id IS NULL AND motivo_recusa IS NULL)
     OR (status = 'recusada' AND decidida_em IS NOT NULL AND decidida_por_id IS NOT NULL)
     OR (status IN ('aprovada','cancelada') AND motivo_recusa IS NULL
         AND (decidida_em IS NULL) = (decidida_por_id IS NULL))   -- nulos: aprovada migrada, ou cancelada quando pendente
    ),
    -- Garantia anti-conflito (ADR-0003, ADR-0011): nunca duas reservas que OCUPAM O HORÁRIO
    -- (pendente ou aprovada) sobrepostas na mesma sala. Não pode usar now(): ver §2.4.
    CONSTRAINT ex_reservas_sem_sobreposicao
        EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente','aprovada'))
);
CREATE INDEX ix_reservas_data            ON reservas (data);
CREATE INDEX ix_reservas_professor_data  ON reservas (professor_id, data);
CREATE INDEX ix_reservas_grupo           ON reservas (grupo_recorrencia_id);
CREATE INDEX ix_reservas_pendentes       ON reservas (data, inicio) WHERE status = 'pendente';   -- fila (0004)
```

Notas para Forge:
- `periodo` é coluna gerada: no SQLAlchemy use `Computed("tsrange(data + inicio, data + fim, '[)')", persisted=True)` e **nunca** escreva nela. A restrição usa `sqlalchemy.dialects.postgresql.ExcludeConstraint`.
- Violação da exclusão chega como `IntegrityError` com SQLSTATE `23P01` e nome `ex_reservas_sem_sobreposicao`: o service converte em `409 CONFLITO_RESERVA` (buscando as reservas conflitantes para preencher `conflitos`).
- Trava por sala (ADR-0003, adendos 1 e 2): criar reserva e **aprovar** pegam `pg_advisory_xact_lock(0x5A1A, sala_id)`
  antes de conferir conflitos/trancar linhas. Ordem fixa: trava da sala → linhas por `id` (`FOR UPDATE ... ORDER BY id`).
- Status: nenhuma leitura compara `status = 'pendente'` cru; sempre pelo status efetivo (§2.4), definido num lugar só.
- Violação de `ex_semestres_sem_sobreposicao` → `409 SEMESTRE_SOBREPOSTO`. Violação de UNIQUE → o `409` de duplicidade da rota.
- `professores.rm` é comparado exatamente como gravado (sem normalizar maiúsculas).

### 2.2 Relacionamentos
```
professores 1─N reservas (professor_id, criado_por_id, cancelada_por_id, decidida_por_id)
salas       1─N reservas, 1─N fotos_sala, N─N equipamentos (sala_equipamentos), N─N softwares (sala_softwares)
horarios_aula 1─N reservas (horario_inicio_id, horario_fim_id)
semestres   1─N grupos_recorrencia 1─N reservas
```

### 2.3 Enumerações (valores fixos)

| Enum | Valores (valor → rótulo) |
|---|---|
| `tipo` de sala | `sala` → "Sala de aula", `lab_informatica` → "Laboratório de informática", `lab_ciencias` → "Laboratório de ciências", `lab_outro` → "Outro laboratório", `auditorio` → "Auditório", `outro` → "Outro" |
| `papel` | `professor`, `admin` |
| `turno` | `manha` → "Manhã", `tarde` → "Tarde", `noite` → "Noite" (ordem de exibição: manha, tarde, noite) |
| `status` de reserva | `pendente` → "Aguardando aprovação", `aprovada` → "Aprovada", `recusada` → "Recusada", `expirada` → "Expirada" (sem resposta até o início), `cancelada` → "Cancelada". Até a 1.4: `ativa`, `cancelada` (§2.4) |

Os rótulos de `tipo` são servidos por `GET /salas/tipos`; Pixel não deve fixá-los no código. Os rótulos de `status`
de reserva são fixos e o Pixel pode tê-los no código (são texto de interface, não dado editável).

### 2.4 Status da reserva e status efetivo (ADR-0011)
```
pendente ──aprovar──▶ aprovada ──cancelar──▶ cancelada
pendente ──recusar──▶ recusada
pendente ──início da aula sem resposta──▶ expirada
pendente ──cancelar──▶ cancelada
```
- **Ocupam o horário** (bloqueiam outras reservas, aparecem na agenda por padrão): `pendente` e `aprovada`.
  `recusada`, `expirada` e `cancelada` são finais e não ocupam.
- Status inicial: `pendente` quando quem cria é professor; `aprovada` quando quem cria é admin (também com
  `professor_id` de outro), com `decidida_em = criado_em` e `decidida_por_id = criado_por_id`.
- **Status efetivo**: `expirada` se `status = 'pendente'` e `agora >= data + inicio` (§1.7); senão, o gravado.
  **Toda** resposta e **todo** filtro usam o status efetivo. O valor gravado no banco pode continuar `pendente`
  depois do início (não há worker; o Render dorme): o backend só grava `expirada` quando a linha atrapalha uma escrita
  (criação de reserva sobreposta, decisão ou cancelamento daquela linha). Rotas `GET` nunca escrevem.
- **Expiração** acontece por ocorrência: numa série, cada data expira no seu início; as outras continuam pendentes.
- `ativa` (até a 1.4) virou `aprovada` na migration 0004. Nos **filtros** `status=` o valor `ativa` continua aceito
  como sinônimo obsoleto de "ocupa o horário" (`pendente` + `aprovada`), para o frontend antigo durante a publicação;
  nas respostas `ativa` nunca aparece.

---

## 3. Objetos JSON

### 3.1 `Usuario` (conta logada ou visão admin de professor)
```json
{
  "id": 7,
  "rm": "123456",
  "nome": "Maria Souza",
  "email": "maria@fatec.sp.gov.br",
  "papel": "professor",
  "ativo": true,
  "criado_em": "2026-08-01T09:00:00-03:00"
}
```

### 3.2 `PessoaResumo` (exposição pública: nunca RM)
```json
{ "id": 7, "nome": "Maria Souza" }
```

### 3.3 `SalaEquipamento`
```json
{ "equipamento_id": 1, "nome": "Computador", "quantidade": 30, "especificacao": "i5, 16 GB RAM, SSD 256 GB" }
```

### 3.4 `Software`
```json
{ "id": 4, "nome": "Visual Studio Code", "versao": "1.95", "categoria": "IDE" }
```

### 3.5 `Foto`
```json
{
  "id": 12,
  "sala_id": 3,
  "url": "/uploads/salas/3/5b0d6f0e-8a1c-4c55-9a3b-1f2e3d4c5b6a.jpg",
  "legenda": "Vista da porta",
  "ordem": 1,
  "criado_em": "2026-08-02T14:00:00-03:00"
}
```
`url` é relativa à base da API; Pixel monta `${VITE_API_URL}${url}`. Formato `/uploads/salas/{sala_id}/{uuid}.jpg`,
igual ao da 1.3 (contrato 1.4: o conteúdo vem do banco, não mais de disco; ADR-0010). Toda foto nova é JPEG reduzido
(§4.4). Os bytes **nunca** vêm no JSON: só pela `url`. Uma foto antiga cujo arquivo se perdeu pode responder `404`
na `url` (o frontend mostra um substituto; ticket 67).

### 3.6 `SalaResumo` (listagem)
```json
{
  "id": 3,
  "nome": "Laboratório 03",
  "tipo": "lab_informatica",
  "tipo_rotulo": "Laboratório de informática",
  "capacidade": 30,
  "localizacao": "Bloco B, térreo",
  "ativo": true,
  "foto_capa_url": "/uploads/salas/3/5b0d6f0e-8a1c-4c55-9a3b-1f2e3d4c5b6a.jpg",
  "equipamentos": [
    { "equipamento_id": 1, "nome": "Computador", "quantidade": 30, "especificacao": "i5, 16 GB RAM" },
    { "equipamento_id": 2, "nome": "Projetor", "quantidade": 1, "especificacao": null }
  ]
}
```
`foto_capa_url` = foto de menor `ordem` (desempate por `id`), ou `null`.

### 3.7 `SalaDetalhe`
Todos os campos de `SalaResumo` mais:
```json
{
  "descricao": "Laboratório usado pelas disciplinas de programação.",
  "fotos": [ /* Foto[], ordenadas por ordem, id */ ],
  "softwares": [ /* Software[], ordenados por nome */ ],
  "criado_em": "2026-08-01T09:00:00-03:00",
  "atualizado_em": "2026-08-10T16:30:00-03:00"
}
```
`equipamentos` (já presente no resumo) vem ordenado por nome.

### 3.8 `Equipamento`
```json
{ "id": 1, "nome": "Computador", "descricao": "Desktop para alunos" }
```

### 3.9 `HorarioAula`
```json
{
  "id": 5,
  "turno": "manha",
  "ordem": 3,
  "inicio": "09:30",
  "fim": "10:20",
  "dias_semana": [1, 2, 3, 4, 5, 6],
  "ativo": true
}
```

### 3.10 `Semestre`
```json
{ "id": 2, "nome": "2026-2", "data_inicio": "2026-08-03", "data_fim": "2026-12-19" }
```

### 3.11 `Reserva`
```json
{
  "id": 101,
  "sala": { "id": 3, "nome": "Laboratório 03", "tipo": "lab_informatica" },
  "professor": { "id": 7, "nome": "Maria Souza" },
  "data": "2026-09-15",
  "inicio": "07:30",
  "fim": "09:10",
  "horario_inicio_id": 1,
  "horario_fim_id": 2,
  "quantidade_aulas": 2,
  "status": "pendente",
  "observacao": "Programação I - ADS 1º sem.",
  "grupo_recorrencia_id": null,
  "criado_em": "2026-09-01T10:15:00-03:00",
  "criado_por": { "id": 7, "nome": "Maria Souza" },
  "decidida_em": null,
  "decidida_por": null,
  "motivo_recusa": null,
  "cancelada_em": null,
  "cancelada_por": null,
  "motivo_cancelamento": null,
  "pode_cancelar": true,
  "pode_decidir": false
}
```
- `status`: **status efetivo** (§2.4): `pendente` | `aprovada` | `recusada` | `expirada` | `cancelada`. Nunca `ativa`.
- `criado_por` (novo na 1.5): `PessoaResumo` de quem criou (o admin, quando reservou em nome do professor).
- `decidida_em` / `decidida_por` (novos na 1.5): quando e quem aprovou ou recusou; `PessoaResumo` ou `null`. Na
  reserva criada pelo admin, `decidida_em = criado_em` e `decidida_por` = o admin. `null` em `pendente`, `expirada`,
  em reservas aprovadas antes da 1.5 (migradas) e em `cancelada` que foi cancelada ainda pendente.
- `motivo_recusa` (novo na 1.5): texto do admin, ou `null`. Só em `recusada`. **Visível só para o dono da reserva e
  para admin**; para visitante e outros professores vem sempre `null` (o resto da reserva continua público).
- `cancelada_por`: `PessoaResumo` ou `null`.
- `pode_cancelar` (significado novo na 1.5), calculado para o usuário do token:
  - visitante: sempre `false`;
  - professor: `true` só se for o dono, o status efetivo for `pendente` ou `aprovada` e `agora < data + inicio`
    (para `pendente` a última condição é automática: depois do início ela já é `expirada`);
  - admin: `true` sempre que o status efetivo for `pendente` ou `aprovada` (a `aprovada`, a qualquer hora, inclusive
    depois do início; a `pendente`, até expirar). Para a pendente de outro professor a ação esperada do admin é
    **recusar** (fica registrado como recusa e o professor vê o motivo); cancelar continua permitido.
- `pode_decidir` (novo na 1.5): `true` só para admin e status efetivo `pendente` (pode aprovar/recusar, §4.11).
- Para FullCalendar: `start = data + "T" + inicio`, `end = data + "T" + fim`. A pendente aparece com aparência
  diferente da aprovada (ticket 87); a agenda pública nunca mostra RM (só `PessoaResumo`).

### 3.12 `Conflito`
```json
{
  "data": "2026-09-22",
  "inicio": "07:30",
  "fim": "08:20",
  "reserva_id": 88,
  "sala_id": 3,
  "professor": { "id": 9, "nome": "João Lima" },
  "status": "pendente"
}
```
`status` (novo na 1.5): status efetivo de quem ocupa, sempre `pendente` ou `aprovada`. Com `pendente` o Pixel mostra
"aguardando aprovação de outra solicitação" (o horário está segurado por quem pediu primeiro).

### 3.13 `GrupoRecorrencia`
```json
{
  "id": 14,
  "sala": { "id": 3, "nome": "Laboratório 03", "tipo": "lab_informatica" },
  "professor": { "id": 7, "nome": "Maria Souza" },
  "semestre": { "id": 2, "nome": "2026-2", "data_inicio": "2026-08-03", "data_fim": "2026-12-19" },
  "dia_semana": 2,
  "inicio": "07:30",
  "fim": "09:10",
  "criado_em": "2026-09-01T10:20:00-03:00",
  "total_ocorrencias": 15,
  "ocorrencias_ativas": 14,
  "ocorrencias_pendentes": 10,
  "ocorrencias_aprovadas": 4
}
```
Contagens pelo status efetivo (§2.4). `ocorrencias_ativas` (mantido por compatibilidade) = pendentes + aprovadas,
ou seja, as que ocupam o horário. `ocorrencias_pendentes` e `ocorrencias_aprovadas` são novos na 1.5.

### 3.14 `Solicitacao` (item da fila do admin, §4.11; novo na 1.5)
Um item por **reserva avulsa pendente** e um por **série** (grupo de recorrência) com pelo menos uma ocorrência
pendente. Só entram ocorrências com status efetivo `pendente` (as já expiradas saem sozinhas da fila).
```json
{
  "tipo": "recorrente",
  "reserva_id": null,
  "grupo_recorrencia_id": 14,
  "sala": { "id": 3, "nome": "Laboratório 03", "tipo": "lab_informatica" },
  "professor": { "id": 7, "nome": "Maria Souza" },
  "criado_por": { "id": 7, "nome": "Maria Souza" },
  "criado_em": "2026-09-01T10:20:00-03:00",
  "dia_semana": 2,
  "inicio": "07:30",
  "fim": "09:10",
  "observacao": "Programação I - ADS 1º sem.",
  "primeira_data": "2026-09-15",
  "ultima_data": "2026-12-15",
  "pendentes": 14,
  "expira_em": "2026-09-15T07:30:00-03:00",
  "reservas": [ /* Reserva[] só as pendentes, por data */ ]
}
```
- `tipo`: `avulsa` (então `reserva_id` preenchido, `grupo_recorrencia_id` nulo e `reservas` com 1 item) ou
  `recorrente` (o contrário).
- `primeira_data` / `ultima_data` / `pendentes`: das ocorrências **pendentes** do item.
- `expira_em`: início (`data + inicio`, ISO com fuso) da ocorrência pendente mais próxima: é a urgência do item.
- O item vem sempre **completo**, com todas as ocorrências pendentes da série, mesmo com o filtro `de`/`ate` da fila
  (1.6): o filtro só escolhe quais itens aparecem; `reservas`, `pendentes`, `primeira_data`, `ultima_data` e
  `expira_em` não são recortados pelo período. O admin decide a série inteira (§4.11).
- `observacao`: a da reserva (numa série, a das ocorrências, que é a mesma).

---

## 4. Rotas

Legenda de acesso: **público**, **professor** (professor ou admin), **admin**. Ver §1.3.
Erros comuns a toda rota protegida (`401 NAO_AUTENTICADO`, `403 SEM_PERMISSAO`) e a toda rota com corpo/parâmetros (`422 VALIDACAO`) não são repetidos em cada tabela.
`404 NAO_ENCONTRADO` vale para todo `{id}` inexistente.

### 4.1 Saúde e estáticos

| Método | Rota | Acesso | Resposta |
|---|---|---|---|
| GET | `/saude` | público | `200 {"status": "ok"}` (faz `SELECT 1` no banco; se falhar, `503 {"status": "erro"}`) |
| GET | `/uploads/{arquivo}` | público | `200` com os bytes da foto lidos do banco (`fotos_sala.arquivo = {arquivo}`), com os cabeçalhos do §1.9. Com `If-None-Match` igual ao `ETag` → `304` sem corpo. Nome inexistente, foto sem conteúdo, tentativa de caminho (`../`, `%2e%2e`) ou nome com o caractere NUL (`%00`; contrato 1.5, ticket 71) → `404 NAO_ENCONTRADO` (envelope, sem os cabeçalhos de foto). Vale também para foto de sala inativa (o nome é um UUID). |

Até a 1.3 esta rota era o `StaticFiles` sobre a pasta `UPLOAD_DIR`; a 1.4 mantém o caminho e troca a origem dos bytes (ADR-0010).
O `/saude` é o health check do Render (ADR-0009): `503` faz o deploy novo falhar e a versão anterior continua no ar.

### 4.2 Auth

#### `POST /auth/login` (público)
Corpo JSON (não é form OAuth2):
```json
{ "rm": "123456", "senha": "minhaSenha123" }
```
`200`:
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expira_em": "2026-09-01T18:15:00-03:00",
  "usuario": { /* Usuario */ }
}
```
Limites dos campos: §1.8.
Erros: `401 CREDENCIAIS_INVALIDAS` (RM inexistente, senha errada **ou conta inativa**: mesma mensagem "RM ou senha inválidos."), `429 MUITAS_TENTATIVAS` (ADR-0007):
- 5 falhas do mesmo **par (IP, RM)** em 5 min bloqueiam esse par por 5 min;
- 20 falhas do mesmo **IP** em 5 min (qualquer RM) bloqueiam o IP por 5 min;
- enquanto bloqueado, responde `429` mesmo com a senha certa; login certo zera as falhas daquele par.
O IP é o da conexão; `X-Forwarded-For` só vale vindo de proxy listado em `FORWARDED_ALLOW_IPS` (uvicorn; nunca `*`).
O teto por IP é configurável por `LOGIN_MAX_FALHAS_IP` (padrão 20; `0` desliga). Na publicação no Render todos os
clientes chegam com o IP do balanceador, então lá o teto fica **desligado** e a contagem por par vale, na prática,
por RM (ADR-0009, adendo 2 do ADR-0007).

JWT: HS256, segredo `JWT_SECRET`, expiração `JWT_EXPIRA_MINUTOS` (padrão 480). Claims: `sub` (id do professor, string), `papel`, `ver` (inteiro: `token_versao` da conta na emissão), `iat`, `exp`. A cada requisição o backend recarrega o professor do banco (papel e `ativo` valem do banco, não do token).

Revogação (ADR-0008): o token só vale se `ver` for igual ao `token_versao` atual da conta; token sem `ver` é inválido.
O backend incrementa `token_versao`, derrubando **todas** as sessões da conta, quando:
- a própria senha é trocada (`PUT /auth/me/senha`; a sessão atual recebe token novo na resposta);
- o admin redefine a senha (`PUT /professores/{id}/senha`);
- o admin muda o `papel` ou desativa a conta (`PUT /professores/{id}` com `papel` diferente do atual ou `ativo` de `true` para `false`).
Login, reativação e mudança de nome/e-mail não incrementam.

#### `GET /auth/me` (professor)
`200` → `Usuario`.

#### `PUT /auth/me/senha` (professor)
```json
{ "senha_atual": "minhaSenha123", "nova_senha": "novaSenha456" }
```
`200` com o **mesmo corpo do `POST /auth/login`** (`access_token`, `token_type`, `expira_em`, `usuario`): o token novo
substitui o da sessão atual; todos os tokens anteriores da conta, inclusive o usado nesta requisição, deixam de valer (ADR-0008).
(Até a 1.1 era `204`.) Erros: `422 SENHA_ATUAL_INCORRETA`; `422 VALIDACAO` se `nova_senha` fora de 8–128 caracteres (§1.8);
`429 MUITAS_TENTATIVAS` (contrato 1.4, tickets 50 e 53, adendo 1 do ADR-0007):
- 5 `SENHA_ATUAL_INCORRETA` da **mesma conta** (qualquer token dela) em 5 min bloqueiam a troca por 5 min;
- enquanto bloqueado, responde `429` **antes** de conferir a senha, mesmo com a `senha_atual` certa;
  corpo: `{"detail": "Muitas tentativas de troca de senha. Aguarde 5 minutos e tente novamente.", "codigo": "MUITAS_TENTATIVAS"}`;
- troca certa zera o contador; contador próprio, independente do login (errar aqui não bloqueia o login e vice-versa).
Erro não muda nada: `token_versao` e o token atual seguem valendo (também no `429`: as sessões não são revogadas).

### 4.3 Salas

#### `GET /salas/tipos` (público)
`200`:
```json
[
  { "valor": "sala", "rotulo": "Sala de aula" },
  { "valor": "lab_informatica", "rotulo": "Laboratório de informática" },
  { "valor": "lab_ciencias", "rotulo": "Laboratório de ciências" },
  { "valor": "lab_outro", "rotulo": "Outro laboratório" },
  { "valor": "auditorio", "rotulo": "Auditório" },
  { "valor": "outro", "rotulo": "Outro" }
]
```

#### `GET /salas` (público)
Query (todas opcionais, combinadas com **E**; listas = parâmetro repetido):

| Parâmetro | Tipo | Efeito |
|---|---|---|
| `tipo` | string, repetível | `?tipo=lab_informatica&tipo=lab_ciencias` → tipo em qualquer um deles |
| `capacidade_min` | int ≥ 1 | `capacidade >= capacidade_min` |
| `equipamento_id` | int, repetível | sala possui **todos** os equipamentos listados |
| `software_id` | int, repetível | sala possui **todos** os softwares listados |
| `busca` | string | `ILIKE '%busca%'` em nome, descrição ou localização |
| `data` | date | junto com `horario_ids`: só salas **livres** nesse bloco (sem reserva `pendente` ou `aprovada`, pelo status efetivo, sobrepondo; 1.5) |
| `horario_ids` | int, repetível | aulas do bloco (mesmas regras da reserva avulsa: §4.10 RN03) |
| `incluir_inativas` | bool | só tem efeito para admin; para os demais é ignorado (inativas nunca aparecem) |

- `data` sem `horario_ids` (ou o contrário) → `422 VALIDACAO`.
- Aulas inválidas para a data → `422 AULAS_NAO_SEGUIDAS` / `422 AULA_INVALIDA_NO_DIA`. Data passada **não** é erro aqui.
- Ordenação: `nome` ascendente.

`200` → `SalaResumo[]`.

Exemplo: `GET /salas?tipo=lab_informatica&capacidade_min=25&software_id=4&data=2026-09-15&horario_ids=1&horario_ids=2`

#### `GET /salas/{id}` (público)
`200` → `SalaDetalhe`. Sala inativa: `404` para visitante/professor; admin vê.

#### `GET /salas/{id}/disponibilidade?data=YYYY-MM-DD` (público)
Grade do dia para a sala: todas as aulas **ativas válidas no dia da semana de `data`**, ordenadas por turno e ordem.
`200`:
```json
{
  "sala_id": 3,
  "data": "2026-09-15",
  "dia_semana": 2,
  "aulas": [
    { "horario": { /* HorarioAula id 1 */ }, "livre": false, "passou": false,
      "reserva": { "id": 101, "professor": { "id": 7, "nome": "Maria Souza" }, "inicio": "07:30", "fim": "09:10" } },
    { "horario": { /* HorarioAula id 2 */ }, "livre": false, "passou": false,
      "reserva": { "id": 101, "professor": { "id": 7, "nome": "Maria Souza" }, "inicio": "07:30", "fim": "09:10" } },
    { "horario": { /* HorarioAula id 3 */ }, "livre": true, "passou": false, "reserva": null }
  ]
}
```
Cada item tem **sempre** os quatro campos: `horario`, `livre` (nenhuma reserva que ocupa o horário, `pendente` ou `aprovada` pelo status efetivo, sobrepõe a aula), `passou` (`agora >= data + horario.inicio`, relógio do servidor, §1.7; vale também para aulas ocupadas) e `reserva` (a reserva que ocupa, ou `null`). Domingo sem aulas → `aulas: []`. Sala inativa → `404` (exceto admin).

`reserva` (1.5) ganha `status` (`pendente` ou `aprovada`):
```json
"reserva": { "id": 101, "professor": { "id": 7, "nome": "Maria Souza" }, "inicio": "07:30", "fim": "09:10", "status": "pendente" }
```
Aula ocupada por `pendente`: `livre: false`; o Pixel mostra "Aguardando aprovação" (e o nome, nunca o RM). Uma
pendente cujo início já passou é `expirada` e **não** aparece (a aula volta a `livre: true`, normalmente com
`passou: true`).

#### `POST /salas` (admin)
```json
{
  "nome": "Laboratório 03",
  "tipo": "lab_informatica",
  "descricao": "Laboratório usado pelas disciplinas de programação.",
  "capacidade": 30,
  "localizacao": "Bloco B, térreo",
  "ativo": true
}
```
Obrigatórios: `nome` (1–80), `tipo`, `capacidade` (> 0). Opcionais: `descricao`, `localizacao` (≤ 120), `ativo` (padrão `true`).
`201` → `SalaDetalhe`. Erros: `409 NOME_DUPLICADO`.

#### `PUT /salas/{id}` (admin)
Mesmo corpo do `POST` (substituição completa dos campos básicos; equipamentos, softwares e fotos têm rotas próprias), mas com `ativo` **obrigatório** (§1.6). Ativar/desativar = `PUT` completo com `ativo` trocado.
`200` → `SalaDetalhe`. Erros: `409 NOME_DUPLICADO`.

#### `DELETE /salas/{id}` (admin)
`204`. Apaga fotos (registros, com o conteúdo; ADR-0010) e associações. Erros: `409 SALA_COM_RESERVAS` (existe qualquer reserva, de qualquer status: desative com `ativo=false`).

#### `PUT /salas/{id}/equipamentos` (admin)
Substitui **toda** a lista de equipamentos da sala.
```json
[
  { "equipamento_id": 1, "quantidade": 30, "especificacao": "i5, 16 GB RAM" },
  { "equipamento_id": 2, "quantidade": 1, "especificacao": null }
]
```
`quantidade` ≥ 1 (padrão 1). `[]` remove todos. `200` → `SalaDetalhe`.
Erros: `404 NAO_ENCONTRADO` (equipamento inexistente), `422 VALIDACAO` (equipamento repetido).

#### `PUT /salas/{id}/softwares` (admin)
```json
{ "software_ids": [4, 5, 9] }
```
Substitui toda a lista. Ids repetidos são ignorados (a lista é um conjunto; diferente de equipamentos, onde cada item traz quantidade e a repetição é ambígua). `200` → `SalaDetalhe`. Erros: `404 NAO_ENCONTRADO` (software inexistente).

### 4.4 Fotos

Formatos aceitos **na entrada**: JPEG, PNG, WebP, conferidos pelo conteúdo (assinatura), não só pela extensão/`Content-Type`.
Tamanho máximo **na entrada**: `UPLOAD_MAX_MB` (padrão 5 MB, sem mudança).

**Redução no upload** (contrato 1.4, ADR-0010). O servidor não guarda o arquivo enviado; guarda no banco esta versão:
| Item | Regra |
|---|---|
| Resolução de entrada | até 40 megapixels (conferido antes de decodificar); acima → `413 ARQUIVO_GRANDE` |
| Orientação | aplica a do EXIF (a foto fica em pé) |
| Tamanho | lado maior **≤ 1600 px**, proporção mantida; imagem menor **não** é ampliada |
| Cor / transparência | RGB; transparência composta sobre fundo branco |
| Formato de saída | **JPEG** (`image/jpeg`), qualidade 80, progressivo; se passar de 600 KB, regrava uma vez com qualidade 70 |
| Metadados | todos removidos (EXIF, inclusive GPS, XMP, comentários); mantém só o perfil de cor ICC |
| Nome | `salas/{sala_id}/{uuid4}.jpg` (gerado pelo servidor; o nome enviado é descartado) |

Tamanho típico guardado: 200–450 KB por foto.

#### `GET /salas/{id}/fotos` (público)
`200` → `Foto[]` ordenadas por `ordem`, `id`.

#### `POST /salas/{id}/fotos` (admin)
`multipart/form-data`: `arquivo` (file, obrigatório), `legenda` (texto ≤ 200, opcional). Uma foto por requisição (Pixel envia várias em sequência).
`201` → `Foto` com `ordem = (maior ordem da sala) + 1`.
Erros: `413 ARQUIVO_GRANDE` ("A foto passa do limite de N MB." ou, pela resolução, "A foto passa do limite de
40 megapixels."), `415 TIPO_ARQUIVO_INVALIDO` (não é JPEG/PNG/WebP, ou tem a assinatura mas não pode ser lida como imagem).
O `413` vale com ou sem `Content-Length`: a requisição inteira é barrada cedo acima de `UPLOAD_MAX_MB` + 512 KB
(folga do multipart), sem ler o resto do corpo, e o arquivo é conferido exatamente contra `UPLOAD_MAX_MB` na leitura.
Esta rota não usa o limite de 1 MB do §1.1.

#### `PATCH /salas/{id}/fotos/{foto_id}` (admin)
```json
{ "legenda": "Nova legenda" }
```
`legenda` ausente, `null` ou vazia remove a legenda. `200` → `Foto`. Foto de outra sala → `404`.

#### `DELETE /salas/{id}/fotos/{foto_id}` (admin)
`204`. Apaga o registro (com o conteúdo). A `url` passa a responder `404`; navegadores que já a guardaram em cache
podem continuar mostrando a imagem até limpar o cache, mas ela não aparece mais em nenhuma lista.

#### `PUT /salas/{id}/fotos/ordem` (admin)
```json
{ "foto_ids": [14, 12, 13] }
```
Deve conter **exatamente** os ids das fotos da sala, sem repetição; grava `ordem = posição (1..n)`.
`200` → `Foto[]` na nova ordem. Erros: `422 ORDEM_FOTOS_INVALIDA`.

### 4.5 Equipamentos

| Método | Rota | Acesso | Corpo | Resposta | Erros |
|---|---|---|---|---|---|
| GET | `/equipamentos` | público | query `busca` opcional | `200 Equipamento[]` (por nome) | |
| GET | `/equipamentos/{id}` | público | | `200 Equipamento` | |
| POST | `/equipamentos` | admin | `{"nome": "Projetor", "descricao": null}` | `201 Equipamento` | `409 NOME_DUPLICADO` |
| PUT | `/equipamentos/{id}` | admin | idem POST | `200 Equipamento` | `409 NOME_DUPLICADO` |
| DELETE | `/equipamentos/{id}` | admin | | `204` (remove também das salas) | |

`nome` obrigatório, 1–80.

### 4.6 Softwares

| Método | Rota | Acesso | Corpo | Resposta | Erros |
|---|---|---|---|---|---|
| GET | `/softwares` | público | query `busca`, `categoria` opcionais | `200 Software[]` (por nome, versão) | |
| GET | `/softwares/categorias` | público | | `200 ["Banco de dados", "IDE", ...]` (distintas, não nulas, ordenadas) | |
| GET | `/softwares/{id}` | público | | `200 Software` | |
| POST | `/softwares` | admin | `{"nome": "PostgreSQL", "versao": "16", "categoria": "Banco de dados"}` | `201 Software` | `409 NOME_DUPLICADO` (mesmo nome+versão) |
| PUT | `/softwares/{id}` | admin | idem POST | `200 Software` | `409 NOME_DUPLICADO` |
| DELETE | `/softwares/{id}` | admin | | `204` (remove também das salas) | |

`nome` obrigatório (1–80); `versao` (≤ 40) e `categoria` (≤ 60) opcionais.

### 4.7 Professores (admin)

Todas as rotas desta seção: **admin**.

#### `GET /professores`
Query opcional: `busca` (nome ou RM, ILIKE), `papel`, `ativo` (bool). `200` → `Usuario[]` por nome.

#### `GET /professores/{id}`
`200` → `Usuario`.

#### `POST /professores`
```json
{ "rm": "123456", "nome": "Maria Souza", "email": null, "senha": "senhaInicial1", "papel": "professor" }
```
`rm` regex `^[A-Za-z0-9]{3,20}$`; `senha` 8–128 (§1.8); `papel` padrão `professor`; `email` opcional (formato e-mail). Conta nasce `ativo = true`.
`201` → `Usuario`. Erros: `409 RM_DUPLICADO`.

#### `PUT /professores/{id}`
```json
{ "nome": "Maria Souza", "email": "maria@fatec.sp.gov.br", "papel": "admin", "ativo": true }
```
Substituição (§1.6): `nome`, `papel` e `ativo` **obrigatórios**; `email` opcional (omitido ou `null` → grava `null`). Pixel envia sempre os quatro.
RM não é editável. `200` → `Usuario`.
Erros: `422 OPERACAO_EM_SI_MESMO` (admin tentando se desativar ou tirar o próprio papel admin).
Mudar `papel` ou passar `ativo` de `true` para `false` encerra todas as sessões da conta editada (§4.2, ADR-0008).

#### `PUT /professores/{id}/senha`
```json
{ "nova_senha": "outraSenha789" }
```
`204`. (Redefinição pelo admin; não pede senha atual. `nova_senha` 8–128.) Encerra todas as sessões da conta
(§4.2, ADR-0008). Se `{id}` for o próprio admin, a sessão dele também cai e ele precisa entrar de novo; para trocar a
própria senha mantendo a sessão, use `PUT /auth/me/senha`.

#### `DELETE /professores/{id}`
`204`. Erros: `409 PROFESSOR_COM_RESERVAS` (a conta aparece em alguma reserva ou grupo de recorrência, como professor, `criado_por`, `cancelada_por` ou `decidida_por`, de qualquer status: desative), `422 OPERACAO_EM_SI_MESMO`.
Desativar uma conta **não** mexe nas solicitações pendentes dela: continuam segurando o horário até o admin recusar
(aprovar dá `422 PROFESSOR_INATIVO`, §4.11) ou até expirarem.

### 4.8 Horários de aula

#### `GET /horarios` (público)
Query opcional: `dia_semana` (1–7: só aulas que valem nesse dia), `turno`, `incluir_inativos` (só admin; ignorado para os demais).
`200` → `HorarioAula[]` ordenados por turno (manha, tarde, noite) e `ordem`.

#### `GET /horarios/{id}` (público)
`200` → `HorarioAula`.

#### `POST /horarios` (admin)
```json
{ "turno": "manha", "ordem": 3, "inicio": "09:30", "fim": "10:20", "dias_semana": [1,2,3,4,5,6], "ativo": true }
```
`201` → `HorarioAula`.
Erros: `409 ORDEM_DUPLICADA` (turno+ordem já existe), `409 HORARIO_SOBREPOSTO` (sobrepõe outra aula ativa que vale em algum dia em comum), `422 VALIDACAO` (`fim <= inicio`, dias fora de 1–7, lista vazia).

#### `PUT /horarios/{id}` (admin)
Mesmo corpo, com `ativo` **obrigatório** (§1.6); mesmas regras. Não altera reservas existentes (elas guardam `inicio`/`fim`). `200` → `HorarioAula`.

#### `DELETE /horarios/{id}` (admin)
`204`. Erros: `409 HORARIO_EM_USO` (a aula é `horario_inicio_id` ou `horario_fim_id` de alguma reserva: use `ativo=false`).
A aula do meio de um bloco de 3+ aulas não é referenciada por FK e **pode** ser excluída; a reserva continua válida
porque guarda `inicio`/`fim` (ADR-0002).

### 4.9 Semestres

| Método | Rota | Acesso | Corpo | Resposta | Erros |
|---|---|---|---|---|---|
| GET | `/semestres` | público | | `200 Semestre[]` (por `data_inicio` desc) | |
| GET | `/semestres/atual` | público | | `200 Semestre` que contém hoje; se nenhum, o próximo que começa depois de hoje | `404 NAO_ENCONTRADO` |
| GET | `/semestres/{id}` | público | | `200 Semestre` | |
| POST | `/semestres` | admin | `{"nome": "2026-2", "data_inicio": "2026-08-03", "data_fim": "2026-12-19"}` | `201 Semestre` | `409 NOME_DUPLICADO`, `409 SEMESTRE_SOBREPOSTO`, `422 VALIDACAO` (fim ≤ início) |
| PUT | `/semestres/{id}` | admin | idem POST | `200 Semestre` | idem POST |
| DELETE | `/semestres/{id}` | admin | | `204` | `409 SEMESTRE_EM_USO` (há grupo de recorrência) |

### 4.10 Reservas

#### Regras comuns de criação
- **RN03 aulas seguidas** (`horario_ids`): lista não vazia, sem repetição (senão `422 VALIDACAO`); todas existentes (`404`), ativas e do **mesmo turno** com `ordem` consecutiva (senão `422 AULAS_NAO_SEGUIDAS`); todas valem no dia da semana da data (senão `422 AULA_INVALIDA_NO_DIA`). A ordem dos ids no array não importa. `inicio` = início da aula de menor ordem; `fim` = fim da de maior ordem.
- Sala inexistente → `404`; inativa → `422 SALA_INATIVA`.
- `data + inicio <= agora` → `422 DATA_PASSADA`.
- `professor_id` no corpo: só admin (reserva em nome do professor; deve existir → `404`, e estar ativo → `422 PROFESSOR_INATIVO`). Professor que envia `professor_id` → `403 SEM_PERMISSAO`. Ausente → dono é o usuário do token. `criado_por_id` é sempre o usuário do token.
- Conflito com reserva que **ocupa o horário** (`pendente` ou `aprovada`, pelo status efetivo; service ou constraint)
  → `409 CONFLITO_RESERVA` com `conflitos` (cada um com `status`). Vale também para o admin: ele não passa por cima de
  uma solicitação pendente; recusa primeiro (§4.11).
- Pendentes vencidas que sobrepõem o pedido não são conflito: o backend as grava como `expirada` na mesma transação,
  dentro da trava da sala, antes do `INSERT` (§2.4, ADR-0011).
- **Status inicial (1.5)**: professor → `pendente` (solicitação; precisa da aprovação do admin, §4.11);
  admin → `aprovada`, também com `professor_id` de outro (`decidida_por` = o admin, `decidida_em = criado_em`).
- `observacao` opcional, ≤ 200.

#### `POST /reservas` (professor): reserva avulsa
```json
{ "sala_id": 3, "data": "2026-09-15", "horario_ids": [1, 2], "observacao": "Programação I - ADS 1º sem." }
```
`201` → `Reserva` com `status: "pendente"` (professor) ou `status: "aprovada"` (admin). O código continua `201`
nos dois casos: a linha foi criada e já segura o horário. O Pixel decide o texto pelo `status` da resposta
("Solicitação enviada, aguardando aprovação." × "Reserva confirmada."), não pelo papel.
Exemplo de conflito `409`:
```json
{
  "detail": "Sala não disponível neste horário.",
  "codigo": "CONFLITO_RESERVA",
  "conflitos": [
    { "data": "2026-09-15", "inicio": "08:20", "fim": "09:10", "reserva_id": 77, "sala_id": 3,
      "professor": { "id": 9, "nome": "João Lima" }, "status": "pendente" }
  ]
}
```

#### `POST /reservas/recorrentes/previa` (professor): não grava nada
```json
{ "sala_id": 3, "data_inicio": "2026-09-15", "horario_ids": [1, 2] }
```
(`professor_id` opcional, mesmas regras; não afeta o resultado, só é validado.)
Série: `data_inicio`, `+7`, `+14`, … até `semestre.data_fim` inclusive, onde `semestre` contém `data_inicio`.
- As regras comuns (aulas, sala ativa, `DATA_PASSADA`) são avaliadas sobre `data_inicio`, **na prévia e na
  confirmação**. Se a aula de hoje já começou, a série tem de começar na semana seguinte.
- `data_inicio` **não** precisa estar livre: se estiver ocupada, aparece na prévia com `livre: false`, e o cliente
  simplesmente não a envia em `datas`. Por isso, ao montar a recorrência, a interface pode deixar escolher aulas
  ocupadas na primeira data.
`200`:
```json
{
  "sala": { "id": 3, "nome": "Laboratório 03", "tipo": "lab_informatica" },
  "semestre": { "id": 2, "nome": "2026-2", "data_inicio": "2026-08-03", "data_fim": "2026-12-19" },
  "dia_semana": 2,
  "inicio": "07:30",
  "fim": "09:10",
  "horario_ids": [1, 2],
  "ocorrencias": [
    { "data": "2026-09-15", "livre": true,  "conflitos": [] },
    { "data": "2026-09-22", "livre": false, "conflitos": [ /* Conflito[] */ ] },
    { "data": "2026-09-29", "livre": true,  "conflitos": [] }
  ],
  "total": 14,
  "livres": 13,
  "em_conflito": 1
}
```
Erros: regras comuns (exceto conflito, que aparece nas ocorrências), `422 SEM_SEMESTRE` (nenhum semestre contém `data_inicio`).
Validade das aulas no dia da semana é a mesma em todas as datas da série (mesmo dia da semana).

#### `POST /reservas/recorrentes` (professor): confirma
```json
{
  "sala_id": 3,
  "data_inicio": "2026-09-15",
  "horario_ids": [1, 2],
  "datas": ["2026-09-15", "2026-09-29", "2026-10-06"],
  "observacao": "Programação I - ADS 1º sem."
}
```
- `datas`: não vazia, sem repetição; cada uma deve pertencer à série da prévia (senão `422 DATA_FORA_DA_SERIE`). Normalmente Pixel envia as `livres` da prévia, permitindo ao professor desmarcar outras. `datas` não precisa conter `data_inicio`.
- O **dono do grupo** é `grupos_recorrencia.professor_id` (o professor da reserva), não `criado_por_id`: é ele quem vê e cancela o grupo, mesmo quando foi o admin que criou.
- Tudo numa transação: cria 1 `grupos_recorrencia` + 1 `reservas` por data. Se **qualquer** data conflitar → nada é gravado, `409 CONFLITO_RESERVA` com **todos** os conflitos encontrados (o cliente refaz a prévia).
- **Status inicial (1.5)**: todas as ocorrências nascem `pendente` (professor) ou `aprovada` (admin). A série
  pendente aparece **um item só** na fila do admin (§3.14), que pode aprovar tudo, recusar tudo ou recusar datas
  específicas (§4.11).
- Prévia e confirmação contam como conflito as datas ocupadas por `pendente` ou `aprovada` (status efetivo).

`201`:
```json
{
  "grupo": { /* GrupoRecorrencia */ },
  "reservas": [ /* Reserva[] ordenadas por data */ ]
}
```
Erros: regras comuns, `422 SEM_SEMESTRE`, `422 DATA_FORA_DA_SERIE`, `409 CONFLITO_RESERVA`.

#### `GET /reservas` (público): agenda
Exatamente **um** dos modos de período é obrigatório:
- `mes=YYYY-MM`, ou
- `data=YYYY-MM-DD`, ou
- `de=YYYY-MM-DD&ate=YYYY-MM-DD` (inclusivos, `ate >= de`, no máximo **62 dias contando as duas pontas**, ou seja `ate - de <= 61`; ex.: `de=2026-09-01&ate=2026-11-01` vale, `ate=2026-11-02` não).

Nenhum modo, mais de um, só `de` ou só `ate`, `ate < de`, intervalo acima de 62 dias ou `mes` fora do formato `AAAA-MM` → `422 INTERVALO_INVALIDO`.
`data`, `de` ou `ate` que não são datas válidas → `422 VALIDACAO` (erro de tipo do parâmetro, com `erros`).
A maior visão do FullCalendar (mês, 6 semanas) tem 42 dias, dentro do limite.
Filtros opcionais: `sala_id` (repetível), `professor_id`, `status` (repetível, status efetivo, §2.4):
`pendente` | `aprovada` | `recusada` | `expirada` | `cancelada` | `todas` | `ativa` (obsoleto = `pendente` + `aprovada`).
**Padrão (sem `status`): `pendente` + `aprovada`**, ou seja, o que ocupa o horário (até a 1.4: `ativa`).
`todas` junto com outros valores vale como `todas`. Valor desconhecido → `422 VALIDACAO`.
Ex.: `?mes=2026-09&status=pendente&status=aprovada`. A agenda pública mostra a pendente com o nome do professor
(nunca o RM) e o Pixel a desenha diferente (ticket 87). `motivo_recusa` só vem preenchido para o dono e para admin.
Ordenação: `data`, `inicio`, nome da sala.
`200` → `Reserva[]`. (Nota Pixel: FullCalendar entrega `end` exclusivo; envie `ate = end - 1 dia`.)

#### `GET /reservas/minhas` (professor)
Reservas em que `professor_id` = usuário do token.
Query: `periodo` = `futuras` (padrão: ainda não terminaram, `data + fim > agora`) | `passadas` | `todas`;
`status` repetível, mesmos valores do `GET /reservas`. **Padrão (1.5): `pendente` + `aprovada` + `recusada` +
`expirada`** (tudo menos `cancelada`), para o professor ver as decisões do admin sem filtrar. Até a 1.4 o padrão era
`ativa`; `status=ativa` continua aceito (= `pendente` + `aprovada`).
Ordenação: `futuras` ascendente; `passadas` e `todas` descendente (data, inicio).
`200` → `Reserva[]`.

#### `GET /reservas/{id}` (público)
`200` → `Reserva`.

#### `GET /reservas/grupos/{grupo_id}` (professor: dono do grupo; admin: qualquer)
`200`:
```json
{ "grupo": { /* GrupoRecorrencia */ }, "reservas": [ /* Reserva[] todas, incl. canceladas, por data */ ] }
```
Professor que não é dono → `403 SEM_PERMISSAO`.

#### `POST /reservas/{id}/cancelar` (professor: só as próprias; admin: qualquer)
Corpo opcional:
```json
{ "motivo": "Aula remanejada" }
```
Vale para reserva `aprovada` **e para solicitação `pendente`** (1.5: o professor desiste do pedido; o horário é
liberado na hora). `200` → `Reserva` atualizada (`status = cancelada`, `cancelada_em`, `cancelada_por`,
`motivo_cancelamento`; `decidida_*` mantidos se havia aprovação).
Ordem das checagens: `404` → `403 SEM_PERMISSAO` (professor, reserva de outro) → status efetivo:
| Status efetivo | Resultado |
|---|---|
| `pendente` | cancela (dono ou admin) |
| `aprovada` | cancela; professor só se `agora < data + inicio`, senão `422 RESERVA_JA_INICIADA` (admin nunca recebe esse erro) |
| `expirada` | `409 SOLICITACAO_EXPIRADA` (se estava gravada `pendente`, o backend grava `expirada` antes de responder) |
| `recusada` | `409 SOLICITACAO_RECUSADA` |
| `cancelada` | `409 RESERVA_JA_CANCELADA` |

#### `POST /reservas/grupos/{grupo_id}/cancelar` (professor: dono; admin: qualquer)
Corpo opcional `{ "motivo": "..." }`. Cancela todas as ocorrências do grupo com status efetivo `pendente` ou
`aprovada` e `data + inicio > agora` (vale também para admin). Assim o professor desiste de uma série ainda pendente,
ou de parte aprovada e parte pendente, com um clique. A contagem que o cliente mostra antes de confirmar é estimativa (§1.7); vale a `canceladas` da resposta.
`200`:
```json
{ "grupo_recorrencia_id": 14, "canceladas": 9, "reservas_ids": [120, 121, 122, 123, 124, 125, 126, 127, 128] }
```
Sem nada a cancelar → `200` com `canceladas: 0`. Erros: `403 SEM_PERMISSAO`.

### 4.11 Aprovação de reservas (admin; novo na 1.5, ADR-0011)

Todas as rotas desta seção: **admin**. Professor → `403 SEM_PERMISSAO`; sem token → `401`.
Declarar `/reservas/solicitacoes...` **antes** de `/reservas/{reserva_id}` no router (como `/reservas/minhas`).

#### `GET /reservas/solicitacoes`: fila de aprovação
Query (todas opcionais, combinadas com **E**):
| Parâmetro | Tipo | Efeito |
|---|---|---|
| `sala_id` | int, repetível | item da sala em qualquer uma delas |
| `professor_id` | int | item cujo dono (`professor`) é ele |
| `tipo` | `avulsa` \| `recorrente` | só esse tipo |
| `de`, `ate` | date | item com alguma ocorrência pendente com `data` em `[de, ate]` (cada um pode vir sozinho; `ate < de` → `422 INTERVALO_INVALIDO`). Só escolhe o item: ele vem com **todas** as pendentes da série (§3.14, 1.6) |
| `ordem` | `urgencia` (padrão) \| `chegada` | `urgencia`: `expira_em` ascendente, depois `criado_em`, depois id; `chegada`: `criado_em` ascendente (quem pediu primeiro), depois `expira_em` |

`200` → `Solicitacao[]` (§3.14). Sem paginação (a fila é pequena). Só ocorrências com status efetivo `pendente`;
nada é gravado na leitura.

#### `GET /reservas/solicitacoes/contagem`: contador do menu
`200`:
```json
{ "solicitacoes": 4, "reservas": 17, "proxima_expiracao": "2026-09-15T07:30:00-03:00" }
```
`solicitacoes` = itens da fila sem filtros (é o número do menu); `reservas` = ocorrências pendentes somadas;
`proxima_expiracao` = menor `expira_em`, ou `null` com a fila vazia. Consulta leve (índice parcial
`ix_reservas_pendentes`). **Pixel não faz consulta periódica** (ADR-0009, ADR-0011): atualiza ao navegar, quando a
aba volta a ter foco e depois de cada decisão.

#### `POST /reservas/{id}/aprovar`
Sem corpo. Aprova uma reserva avulsa **ou uma ocorrência** de série. Pega a trava da sala e tranca a linha.
`200` → `Reserva` (`status = aprovada`, `decidida_em`, `decidida_por`).
Ordem das checagens: `404` → status efetivo:
| Status efetivo | Resultado |
|---|---|
| `pendente` | sala ativa (senão `422 SALA_INATIVA`) e conta do professor ativa (senão `422 PROFESSOR_INATIVO`) → aprova. Nunca dá conflito: a pendente já segurava o horário. |
| `expirada` | `409 SOLICITACAO_EXPIRADA` "O horário desta solicitação já começou; ela expirou e o horário foi liberado." (se estava gravada `pendente`, o backend grava `expirada` e faz `commit` antes de responder) |
| `aprovada` | `409 SOLICITACAO_JA_APROVADA` "Esta reserva já foi aprovada. Para desfazer a aprovação, cancele a reserva." |
| `recusada` | `409 SOLICITACAO_RECUSADA` "Esta solicitação já foi recusada pelo administrador." |
| `cancelada` | `409 RESERVA_JA_CANCELADA` (o professor desistiu) |

Os textos de `detail` acima (1.6) valem para todas as rotas que devolvem esses códigos (aprovar, recusar, cancelar,
§4.10). O Pixel mostra o `detail` como veio.

#### `POST /reservas/{id}/recusar`
Corpo opcional:
```json
{ "motivo": "Laboratório reservado para manutenção do semestre." }
```
`motivo` opcional, ≤ 200 (ausente, `null` ou vazio → sem motivo). O professor vê o motivo em "Minhas reservas".
`200` → `Reserva` (`status = recusada`, `decidida_em`, `decidida_por`, `motivo_recusa`). O horário é liberado na hora.
Mesma tabela de status do aprovar, sem a checagem de sala/conta ativa (recusar sempre pode, enquanto pendente).
`aprovada` → `409 SOLICITACAO_JA_APROVADA` (para desfazer uma aprovação, use `POST /reservas/{id}/cancelar`).

#### `POST /reservas/grupos/{grupo_id}/aprovar`: série inteira, ou tudo menos algumas datas
Corpo opcional:
```json
{ "recusar_ids": [123, 125], "motivo": "Feriado / semana de provas" }
```
- Sem corpo, ou `recusar_ids` vazio: aprova **todas** as ocorrências com status efetivo `pendente`.
- Com `recusar_ids`: recusa essas (com `motivo`, opcional, ≤ 200) e aprova as demais pendentes. É o "recusar datas
  específicas, aprovando o resto". Ids sem repetição (senão `422 VALIDACAO`); todos devem ser ocorrências **deste**
  grupo (senão `422 RESERVA_FORA_DO_GRUPO`, nada é gravado). Ids que não estão `pendente` no momento são ignorados
  (aparecem em `reservas` com o status atual).
- Uma transação, com a trava da sala; linhas trancadas por `id`. Pendentes já vencidas são gravadas `expirada` e
  não entram em nenhuma lista.
- Sala inativa → `422 SALA_INATIVA`; conta do professor inativa → `422 PROFESSOR_INATIVO` (nada é gravado; o admin
  pode recusar a série). Essas duas checagens só valem quando sobra **pelo menos uma** ocorrência a aprovar (1.6):
  se todas as pendentes estão em `recusar_ids`, a operação é uma recusa e responde `200` mesmo com a sala ou a conta
  inativa, como `POST /reservas/grupos/{grupo_id}/recusar`.
- Sem nenhuma pendente no grupo → `200` com listas vazias (a fila do Pixel se atualiza; não é erro).

`200` (`DecisaoGrupo`):
```json
{
  "grupo": { /* GrupoRecorrencia, contagens já atualizadas */ },
  "reservas": [ /* Reserva[] todas do grupo, por data, com o status efetivo */ ],
  "aprovadas_ids": [120, 121, 122, 124, 126],
  "recusadas_ids": [123, 125]
}
```

#### `POST /reservas/grupos/{grupo_id}/recusar`: série inteira
Corpo opcional `{ "motivo": "..." }`. Recusa todas as ocorrências com status efetivo `pendente` (mesmo motivo em
todas). Não precisa de sala/conta ativa. `200` → `DecisaoGrupo` com `aprovadas_ids: []`. Sem pendentes → `200` com
listas vazias.

Para recusar **uma** data e deixar as outras pendentes (decidir depois), use `POST /reservas/{id}/recusar` na
ocorrência.

---

## 5. Matriz de permissões

| Rota | Público | Professor | Admin |
|---|:-:|:-:|:-:|
| `GET /saude`, `GET /uploads/*` | ✔ | ✔ | ✔ |
| `POST /auth/login` | ✔ | ✔ | ✔ |
| `GET /auth/me`, `PUT /auth/me/senha` | | ✔ | ✔ |
| `GET /salas*` (tipos, lista, detalhe, disponibilidade, fotos) | ✔ (só ativas) | ✔ (só ativas) | ✔ (+ inativas) |
| `POST/PUT/DELETE /salas*`, fotos, associações | | | ✔ |
| `GET /equipamentos*`, `GET /softwares*`, `GET /horarios*`, `GET /semestres*` | ✔ | ✔ | ✔ |
| `POST/PUT/DELETE` equipamentos, softwares, horários, semestres | | | ✔ |
| `/professores*` | | | ✔ |
| `GET /reservas`, `GET /reservas/{id}` | ✔ | ✔ | ✔ |
| `GET /reservas/minhas` | | ✔ | ✔ |
| `POST /reservas`, `POST /reservas/recorrentes*` | | ✔ (dono = token; nasce `pendente`) | ✔ (pode `professor_id`; nasce `aprovada`) |
| `GET /reservas/grupos/{id}` | | ✔ (dono) | ✔ |
| `POST /reservas/{id}/cancelar` | | ✔ (dono; pendente, ou aprovada antes do início) | ✔ (pendente; aprovada sempre) |
| `POST /reservas/grupos/{id}/cancelar` | | ✔ (dono, futuras pendentes/aprovadas) | ✔ (futuras pendentes/aprovadas) |
| `GET /reservas/solicitacoes`, `GET /reservas/solicitacoes/contagem` | | | ✔ |
| `POST /reservas/{id}/aprovar`, `POST /reservas/{id}/recusar` | | | ✔ |
| `POST /reservas/grupos/{id}/aprovar`, `POST /reservas/grupos/{id}/recusar` | | | ✔ |

Campo `motivo_recusa` em qualquer `Reserva`: só o dono e admin o veem preenchido (§3.11).

---

## 6. Catálogo de códigos de erro

| HTTP | `codigo` | Quando |
|---|---|---|
| 400 | `REQUISICAO_INVALIDA` | Corpo que o framework não consegue ler (ex.: multipart malformado) |
| 401 | `NAO_AUTENTICADO` | Token ausente/inválido/expirado/revogado ou conta inativa em rota protegida |
| 401 | `CREDENCIAIS_INVALIDAS` | Login com RM/senha errados ou conta inativa |
| 403 | `SEM_PERMISSAO` | Papel insuficiente (inclusive professor nas rotas de aprovação, §4.11); reserva/grupo de outro professor; professor enviando `professor_id` |
| 404 | `NAO_ENCONTRADO` | Recurso inexistente (ou sala inativa para não-admin); rota inexistente; nome inválido em `/uploads` (inclusive com NUL) |
| 405 | `METODO_NAO_PERMITIDO` | Rota existe, mas não com esse método |
| 409 | `CONFLITO_RESERVA` | Sobreposição com reserva que ocupa o horário, `pendente` ou `aprovada` (traz `conflitos`, cada um com `status`) |
| 409 | `RESERVA_JA_CANCELADA` | Cancelar, aprovar ou recusar reserva já cancelada |
| 409 | `SOLICITACAO_EXPIRADA` | Aprovar, recusar ou cancelar solicitação cujo início já passou sem resposta (1.5) |
| 409 | `SOLICITACAO_JA_APROVADA` | Aprovar ou recusar reserva já aprovada (para desfazer: cancelar) (1.5) |
| 409 | `SOLICITACAO_RECUSADA` | Aprovar, recusar ou cancelar solicitação já recusada (1.5) |
| 409 | `NOME_DUPLICADO` | Nome único repetido (sala, equipamento, software nome+versão, semestre) |
| 409 | `RM_DUPLICADO` | RM já cadastrado |
| 409 | `SALA_COM_RESERVAS` | Excluir sala com reservas |
| 409 | `PROFESSOR_COM_RESERVAS` | Excluir professor com reservas |
| 409 | `ORDEM_DUPLICADA` | Horário com turno+ordem repetidos |
| 409 | `HORARIO_SOBREPOSTO` | Horário sobrepõe outro ativo em dia comum |
| 409 | `HORARIO_EM_USO` | Excluir horário referenciado por reserva |
| 409 | `SEMESTRE_SOBREPOSTO` | Semestres com datas sobrepostas |
| 409 | `SEMESTRE_EM_USO` | Excluir semestre com grupo de recorrência |
| 413 | `ARQUIVO_GRANDE` | Foto acima de `UPLOAD_MAX_MB` (com ou sem `Content-Length`) ou acima de 40 megapixels (só `POST /salas/{id}/fotos`) |
| 413 | `CORPO_GRANDE` | Corpo da requisição acima de 1 MB (rotas que não são upload de foto; §1.1) |
| 415 | `TIPO_ARQUIVO_INVALIDO` | Foto que não é JPEG/PNG/WebP, ou que tem a assinatura mas não pode ser lida como imagem |
| 422 | `VALIDACAO` | Erro de schema/parâmetro (traz `erros`); também valor que o banco recusa (inteiro além do `integer`, caractere NUL), com `campo: "requisicao"` (§1.4) |
| 422 | `DATA_PASSADA` | Início da reserva já passou |
| 422 | `AULAS_NAO_SEGUIDAS` | Aulas de turnos diferentes, com buraco na ordem, ou inativas |
| 422 | `AULA_INVALIDA_NO_DIA` | Aula não vale no dia da semana da data |
| 422 | `SALA_INATIVA` | Reserva em sala inativa, ou aprovação de solicitação em sala desativada depois do pedido (1.5); na série, só se sobra ocorrência a aprovar (1.6) |
| 422 | `PROFESSOR_INATIVO` | Admin reservando para conta inativa, ou aprovando solicitação de conta inativa (1.5); na série, só se sobra ocorrência a aprovar (1.6) |
| 422 | `SEM_SEMESTRE` | Recorrência sem semestre contendo `data_inicio` |
| 422 | `DATA_FORA_DA_SERIE` | Data enviada não pertence à série semanal |
| 422 | `RESERVA_FORA_DO_GRUPO` | `recusar_ids` com reserva que não é ocorrência do grupo (1.5) |
| 422 | `RESERVA_JA_INICIADA` | Professor cancelando reserva **aprovada** já iniciada |
| 422 | `INTERVALO_INVALIDO` | Período de `GET /reservas` ausente, ambíguo ou > 62 dias; `ate < de` na fila (§4.11) |
| 422 | `ORDEM_FOTOS_INVALIDA` | Lista de reordenação não bate com as fotos da sala |
| 422 | `SENHA_ATUAL_INCORRETA` | Troca de senha com senha atual errada |
| 422 | `OPERACAO_EM_SI_MESMO` | Admin desativando, rebaixando ou excluindo a si mesmo |
| 429 | `MUITAS_TENTATIVAS` | Limite de tentativas de login, ou de `senha_atual` errada na troca da própria senha (ADR-0007 e adendo 1) |
| 4xx | `ERRO_HTTP` | Outro erro HTTP gerado pelo framework, sem código próprio (reserva; não deve ocorrer no uso normal) |
| 500 | `ERRO_INTERNO` | Erro inesperado |

Respostas `503` só existem em `GET /saude` (corpo `{"status": "erro"}`, fora do envelope).

---

## 7. Histórico de mudanças

### 1.6 (2026-11-29): lacunas do §4.11 achadas na implementação (ticket 90)
Só esclarecimentos: o backend da rodada 6 já se comporta assim (Forge) e o Pixel não precisa mudar nada.
- `POST /reservas/grupos/{grupo_id}/aprovar`: `422 SALA_INATIVA` e `422 PROFESSOR_INATIVO` só quando sobra pelo menos
  uma ocorrência a aprovar. Com todas as pendentes em `recusar_ids`, a operação é uma recusa e responde `200`, como a
  recusa da série, que nunca exigiu sala/conta ativa (§4.11, §6).
- Fila (`GET /reservas/solicitacoes`): `de`/`ate` só escolhem os itens; o item continua com todas as ocorrências
  pendentes da série (`reservas`, `pendentes`, `primeira_data`, `ultima_data`, `expira_em`), porque o admin decide a
  série inteira (§3.14, §4.11).
- Textos de `detail`: `SOLICITACAO_JA_APROVADA` "Esta reserva já foi aprovada. Para desfazer a aprovação, cancele a
  reserva."; `SOLICITACAO_RECUSADA` "Esta solicitação já foi recusada pelo administrador." (§4.11).

### 1.5 (2026-11-29): reservas com aprovação do admin (ADR-0011) e registros do ticket 71
Mudanças que **exigem código** (Forge 80–84, Pixel 85–88, Sentinela 89):
- Status de reserva: `pendente`, `aprovada`, `recusada`, `expirada`, `cancelada` (sai `ativa`); status efetivo com
  expiração no início da aula, sem worker (§2.3, §2.4). Migration `0004_aprovacao_reservas`: `ativa` → `aprovada`,
  colunas `decidida_em`, `decidida_por_id`, `motivo_recusa`, restrições novas, índice `ix_reservas_pendentes` (§2).
- A restrição de exclusão passa a valer para `pendente` e `aprovada` (ADR-0003, adendo 2): a solicitação pendente
  segura o horário. `CONFLITO_RESERVA` vale também contra pendentes; `Conflito.status` novo (§3.12).
- `POST /reservas` e `POST /reservas/recorrentes`: continuam `201`; status inicial `pendente` (professor) ou
  `aprovada` (admin) (§4.10).
- `Reserva` ganha `criado_por`, `decidida_em`, `decidida_por`, `motivo_recusa` (só dono e admin), `pode_decidir`;
  `pode_cancelar` muda de significado (§3.11). `GrupoRecorrencia` ganha `ocorrencias_pendentes` e
  `ocorrencias_aprovadas` (§3.13).
- Filtro `status` de `GET /reservas` e `GET /reservas/minhas`: repetível, valores novos, padrões novos; `ativa`
  aceito como obsoleto (§4.10). Disponibilidade: `reserva.status`; filtro de salas livres considera pendentes (§4.3).
- Cancelamento: o professor cancela a própria solicitação pendente; tabela de status (§4.10).
- Rotas novas do admin: fila com filtros e ordenação, contador, aprovar/recusar avulsa ou ocorrência, aprovar/recusar
  série com `recusar_ids` (§4.11). Códigos novos: `409 SOLICITACAO_EXPIRADA`, `409 SOLICITACAO_JA_APROVADA`,
  `409 SOLICITACAO_RECUSADA`, `422 RESERVA_FORA_DO_GRUPO` (§6).

Esclarecimentos (o backend já se comporta assim desde a rodada 5; ticket 71):
- §1.4: valor que o Postgres recusa (inteiro além do `integer`, caractere NUL) → `422 VALIDACAO` com
  `campo: "requisicao"` (era `500`). Ids fora do intervalo ficam `422` (não `404`).
- §4.1: `GET /uploads/...` com NUL no nome → `404`.
- ADR-0003, adendo 1: trava por sala (`pg_advisory_xact_lock`) na criação.

### 1.4 (2026-11-19): publicação (Vercel + Render + Neon) e fotos no banco (ADR-0009, ADR-0010, ticket 53)
Mudanças que **exigem código**:
- Fotos guardadas no banco, reduzidas no upload (lado maior ≤ 1600 px, JPEG, sem metadados, ≤ 40 MP na entrada).
  Migration `0003_fotos_no_banco`, rota `GET /uploads/{arquivo}` lendo do banco, importação das fotos antigas
  (§2, §4.1, §4.4). Forge (tickets 60 e 61).
- `Foto.url` **mantém o formato** `/uploads/salas/{sala_id}/{uuid}.jpg`: nada muda no frontend para exibir.
  Fotos antigas ganham nome novo `.jpg` uma única vez, na importação. Pixel: substituto para imagem que dá `404` (ticket 67).
- `/uploads`: `Cache-Control: public, max-age=31536000, immutable`, `ETag` e `304` (§1.9, §4.1). Forge (ticket 60).
- `413 ARQUIVO_GRANDE` também por resolução (> 40 MP); `415 TIPO_ARQUIVO_INVALIDO` também para imagem ilegível (§4.4, §6).
- `CORS_ORIGENS`: barra final ignorada, `*` recusado, origens no log (§1.5). Forge (ticket 62).
- `LOGIN_MAX_FALHAS_IP` (padrão 20, `0` desliga; desligado no Render) (§4.2). Forge (ticket 62).
- API escuta em `PORT` (padrão 8000); pool de conexões para o Neon (ADR-0009). Forge (tickets 62 e 63).

Esclarecimentos (o backend já se comporta assim; só passou a estar escrito):
- `PUT /auth/me/senha`: `429 MUITAS_TENTATIVAS` após 5 `senha_atual` erradas da mesma conta em 5 min (§4.2, §6;
  ticket 50, registrado no ticket 53). O Pixel já mostra o `detail` de qualquer erro. As sessões não são revogadas.
- §1.1: na publicação a API pode demorar cerca de 1 minuto para acordar.

### 1.3 (2026-11-15): limite de corpo e cabeçalhos de segurança (tickets 40, 44 e 47)
O backend já se comporta assim (Forge, rodada 3); só passou a estar escrito. Nenhuma mudança de código pedida.
- Novo código **`413 CORPO_GRANDE`**: corpo acima de 1 MB em qualquer rota que não seja o upload de foto (§1.1, §6;
  ticket 40, registrado no ticket 47). O Pixel já mostra o `detail` de códigos que não conhece (§1.4).
- `413 ARQUIVO_GRANDE` também sem `Content-Length` (upload `chunked`), barrado sem ler o corpo todo (§4.4).
- §1.5: o `413` cortado no meio da leitura também leva CORS.
- §1.9 (novo): `nosniff`, `X-Frame-Options`, `Referrer-Policy` em toda resposta; CSP, `Content-Disposition` e
  `Cache-Control` nos arquivos de `/uploads` (ticket 44).

### 1.2 (2026-11-12): revogação de tokens (ticket 41, ADR-0008)
Mudanças que **exigem código**:
- Modelo: coluna `professores.token_versao integer NOT NULL DEFAULT 0`, migration `0002_token_versao` (§2). Forge (ticket 41).
- JWT ganha a claim `ver`; token sem `ver` ou com `ver` diferente de `token_versao` → inválido (§1.3, §4.2). Forge (ticket 41).
  Na implantação, todos os tokens antigos caem: cada usuário entra de novo uma vez.
- `token_versao` incrementa na troca/redefinição de senha, na mudança de `papel` e na desativação (§4.2, §4.7). Forge (ticket 41).
- **`PUT /auth/me/senha` passa de `204` para `200`** com o corpo do login (token novo para a sessão atual). Forge (ticket 41) e Pixel (ticket 46), juntos.
- `PUT /professores/{id}/senha` no próprio admin derruba a sessão dele. Pixel trata (ticket 46).

### 1.1 (2026-11-12): triagem do ticket 29 e revisão arquitetural
Mudanças que **exigem código** (ordens 30–37):
- `PUT /salas/{id}` e `PUT /horarios/{id}`: `ativo` passa a ser obrigatório (§1.6). Pixel já envia; Forge ajusta o schema (ticket 32).
- Login: limite por par (IP, RM) mais teto por IP (§4.2, ADR-0007). Forge (ticket 31).
- CORS em todas as respostas de erro (§1.5). Forge (ticket 30).
- Seed: semestres também só com a tabela vazia (ADR-0006). Forge (ticket 34).

Esclarecimentos (o backend já se comporta assim; só passou a estar escrito):
- §1.2 segundos descartados; §1.4 e §6 códigos genéricos `REQUISICAO_INVALIDA`, `METODO_NAO_PERMITIDO`, `ERRO_HTTP`.
- §1.6 semântica de `PUT`; §1.7 relógio do servidor como referência; §1.8 limites de RM/senha.
- §4.3 `passou` sempre presente; `software_ids` repetidos ignorados. §4.4 legenda vazia remove.
- §4.7 `PUT /professores` (obrigatórios) e vínculos que impedem excluir professor.
- §4.8 `HORARIO_EM_USO` só para aulas referenciadas por FK.
- §4.10 `DATA_PASSADA` sobre `data_inicio` na recorrência; `data_inicio` pode estar ocupada; dono do grupo;
  62 dias contando as duas pontas; formatos inválidos de `mes` vs. `data`/`de`/`ate`.
