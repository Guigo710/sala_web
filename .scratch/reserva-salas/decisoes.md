# Decisões do projeto (fonte da verdade)

Decisões tomadas com o dono do projeto. Todo agente lê este arquivo antes de trabalhar.
Se algo aqui contradiz o `README.md`, **vale este arquivo**.

## Contexto
- Trabalho de disciplina (FATEC Indaiatuba), equipe de 3 pessoas, sem prazo fixo.
- Web app para professores reservarem salas e laboratórios. Ao clicar num ambiente: descrição, equipamentos, galeria de fotos e softwares instalados.

## Stack
- Frontend: React + Vite, FullCalendar (somente plugins gratuitos: daygrid, timegrid, interaction).
- Backend: Python + FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic para migrations.
- Banco: PostgreSQL.
- Execução: Docker Compose (`db`, `backend`, `frontend`), custo zero rodando local/na escola. Na internet: Vercel + Render + Neon, planos grátis (seção "Publicação").
- Estrutura na raiz do repo: `backend/` e `frontend/`. A pasta antiga `Sala/` foi apagada.

## Publicação na internet (rodada 5, ADR-0009)
- **Frontend no Vercel** (plano Hobby, build estático do Vite, Root Directory `frontend`). O site oficial acompanha o
  branch `main`; os outros branches viram implantações de prévia (sem acesso à API, salvo se incluídas em `CORS_ORIGENS`).
- **API no Render**, web service grátis com o `backend/Dockerfile`. Dorme após 15 min sem tráfego (acorda em ~1 min);
  disco efêmero (nada pode depender de arquivo em disco).
- **Banco no Neon**, PostgreSQL grátis (~1 GB por projeto, conferir), conexão com SSL. O Postgres grátis do Render
  expira em 30 dias e foi descartado.
- O `docker compose` local continua funcionando para o grupo, também com as fotos no banco.
- Guia passo a passo para o dono: `docs/publicacao.md`.

## Idioma
- Código, tabelas, classes e rotas em **português** (`/salas`, `/reservas`, `Sala`, `Reserva`).
- Textos da interface em português.

## Domínio
- **Ambientes**: uma tabela `salas` com campo `tipo` (ex.: `sala`, `lab_informatica`, `lab_ciencias`, ...). Hoje: 14 salas e 13 laboratórios; existem outros, com dados ainda incompletos. **Tudo editável pelo admin** (nada de dados fixos no código; o seed é só ponto de partida com nomes genéricos).
- **Fotos**: galeria, várias fotos por ambiente (tabela própria, com ordem/legenda). Upload feito pelo admin. ~~Arquivos numa pasta do servidor (volume Docker), servidos como estáticos.~~ **Rodada 5:** reduzidas no upload (lado maior ~1600 px, JPEG, ~300 KB) e guardadas **no próprio banco**, servidas pela API com cache longo (ADR-0010).
- **Equipamentos**: catálogo de equipamentos + associação sala–equipamento com `quantidade` e `especificacao` (ex.: 30 PCs, i5, 16GB).
- **Softwares**: tabela própria (nome, versão, categoria) com associação N:N a ambientes. Permite filtro "quais labs têm X".
- **Horários**: aulas fixas (slots) em tabela `horarios_aula` editável pelo admin (turno, ordem, início, fim, dias da semana em que vale). Grade de referência FATEC Indaiatuba (ex.: manhã 07:30–08:20, 08:20–09:10, intervalo 09:10–09:30, ...). **Há aulas aos sábados** (poucas). O seed deve trazer uma grade plausível manhã/tarde/noite que o admin ajusta.
- Professor pode reservar **várias aulas seguidas** num mesmo dia.
- **Recorrência na v1**: reserva semanal até o fim do semestre letivo. Semestres: fevereiro–junho e agosto–dezembro → tabela `semestres` (nome, data início, data fim) editável pelo admin. Antes de confirmar, o sistema **lista as datas em conflito** e o professor escolhe reservar só as livres ou desistir. Ocorrências pertencem a um grupo de recorrência (cancelar uma ou todas).
- **Conflito**: nunca duas reservas ativas na mesma sala sobrepostas (**rodada 6:** "ativa" = `pendente` ou `aprovada`; ver "Aprovação de reservas"). Validar no service **e** garantir no banco (ex.: constraint de exclusão no Postgres, `btree_gist` + `tsrange`/slot único, ou unique parcial por sala+data+horário quando status ativo).
- **Bloqueio por manutenção**: fora da v1.

## Usuários e segurança
- Login com **RM + senha**, token JWT (Bearer). Senhas com hash (bcrypt/argon2).
- Papéis: `professor` e `admin`. **Só o admin cria contas** (sem autocadastro).
- Cancelamento: o dono cancela até o início da aula; admin cancela qualquer uma a qualquer hora. Reserva cancelada não é apagada (status `cancelada`, histórico). Rodada 6: o professor também cancela a própria solicitação pendente.
- O RM do professor vem do token, nunca do corpo da requisição.

## Aprovação de reservas (rodada 6, ADR-0011)
Regra nova do dono, substitui o fluxo em que o professor reservava direto: **o pedido do professor é uma solicitação
que o admin precisa aprovar. Sem aprovação não há reserva.**
- **A solicitação pendente bloqueia o horário.** Quem pediu primeiro segura a sala e a aula; os outros veem
  "aguardando aprovação" e não conseguem pedir o mesmo horário. Recusada, o horário volta a ficar livre. A restrição de
  exclusão (ADR-0003) vale para os status `pendente` e `aprovada`.
- **Ciclo de status:** `pendente` → `aprovada` | `recusada` | `expirada` | `cancelada`; `aprovada` → `cancelada`.
- **Recorrência:** o admin aprova ou recusa a **série inteira** com um clique, ou recusa **datas específicas** e
  aprova o resto.
- **Reservas feitas pelo admin**, inclusive em nome de um professor, **já entram aprovadas**.
- **Expiração:** sem resposta até o início da aula, o pedido expira sozinho e o horário é liberado. Sem worker em
  segundo plano (o Render grátis dorme): o status é calculado na leitura e gravado de forma preguiçosa só quando
  atrapalha uma escrita (ADR-0011). A fila do admin vem ordenada por urgência.
- Padrões assumidos e informados ao dono: motivo da recusa **opcional** e visível ao professor; o professor pode
  **cancelar a própria solicitação pendente**; **contador de pendentes** no menu do admin; **sem e-mail** (continua
  fora da v1); a agenda mostra a pendente com **aparência diferente** e sem RM; as reservas que já existem viram
  **aprovadas** na migration.

## Escopo v1
- Agenda (mês + dia/semana), consulta de disponibilidade, reserva avulsa e recorrente, bloqueio de conflito.
- Detalhe do ambiente: galeria de fotos, equipamentos (qtd + spec), softwares.
- Painel admin: CRUD de ambientes, fotos, equipamentos, softwares, professores, horários e semestres.
- "Minhas reservas" (ver e cancelar, com a situação de cada pedido).
- Aprovação de reservas pelo admin (rodada 6): fila por urgência, aprovar/recusar avulsa e série, contador no menu.
- Filtros: capacidade, tipo, equipamento, software.

## Futuro (não fazer agora)
Manutenção/bloqueio de salas, notificações, e-mail, relatórios, PDF, autocadastro.
