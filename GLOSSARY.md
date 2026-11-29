# Glossário: sala_web

Termos do domínio. Use exatamente estes nomes em código, rotas, tickets e telas.

| Termo | Definição | Evitar |
|---|---|---|
| **Ambiente** | Qualquer espaço reservável: sala de aula, laboratório, auditório. No código é `Sala` / tabela `salas`, diferenciado por `tipo`. | "room", "espaço" |
| **Sala** | Nome técnico (tabela/rota) de um ambiente. Na interface, "Sala de aula" é só um dos tipos. | |
| **Laboratório (lab)** | Ambiente com `tipo` começando por `lab_` (`lab_informatica`, `lab_ciencias`, `lab_outro`). | |
| **Tipo** | Categoria fixa do ambiente (lista em `docs/api-contrato.md` §2.3). | "categoria" (reservado para software) |
| **Ativo / inativo** | Ambiente, aula ou conta desativados pelo admin: somem do uso diário, mas o histórico permanece. | "excluído" |
| **Equipamento** | Item do catálogo (Computador, Projetor, Ar-condicionado...). Associado ao ambiente com **quantidade** e **especificação**. | |
| **Especificação** | Texto livre descrevendo o equipamento naquele ambiente (ex.: "i5, 16 GB RAM"). | |
| **Software** | Programa instalado (nome, versão, categoria), associado a ambientes. | "programa", "app" |
| **Foto / galeria** | Imagens de um ambiente, com legenda e ordem. A **capa** é a de menor ordem. | |
| **Professor** | Conta de usuário (tabela `professores`). Pode ter papel `professor` ou `admin`. | "usuário" no código, "user" |
| **Admin** | Professor com `papel = admin`: mantém cadastros, aprova ou recusa solicitações e cancela qualquer reserva. | "administrador" no código |
| **RM** | Registro de Matrícula do professor; login junto com a senha. Nunca exposto publicamente. | "matrícula", "login" |
| **Papel** | `professor` ou `admin`. | "role", "perfil" no código |
| **Aula (slot)** | Linha de `horarios_aula`: turno + ordem + início + fim + dias da semana. Unidade mínima de reserva. | "período", "slot" na interface |
| **Turno** | `manha`, `tarde`, `noite`. | |
| **Ordem** | Posição da aula dentro do turno (1ª, 2ª, ...). | |
| **Grade** | Conjunto de todas as aulas ativas. | "horário" (ambíguo) |
| **Aulas seguidas** | Aulas do mesmo turno com ordem consecutiva, reservadas como um bloco. | "aulas consecutivas" (aceitável na interface) |
| **Dia da semana** | Inteiro ISO: 1 = segunda … 6 = sábado, 7 = domingo. | 0 = domingo (só dentro do FullCalendar) |
| **Semestre** | Período letivo (nome, data início, data fim), ex.: "2026-2". Limita a recorrência. | "período letivo" no código |
| **Reserva** | Um bloco de aulas seguidas de um ambiente, numa data, para um professor. Status `pendente`, `aprovada`, `recusada`, `expirada` ou `cancelada` (até a rodada 5: `ativa` ou `cancelada`). | "agendamento", "booking" |
| **Solicitação** | Reserva com status `pendente`: o pedido de um professor que espera a decisão do admin. Já segura o horário. No código continua sendo `Reserva`; o item da fila do admin é `Solicitacao` (uma avulsa ou uma série inteira). | "pedido pendente" no código, "request" |
| **Pendente** | Status da solicitação ainda sem decisão. Na interface: "Aguardando aprovação". | "em análise" |
| **Aprovada** | Status da reserva confirmada pelo admin, ou criada por ele (já nasce aprovada). Substitui o antigo `ativa`. | "ativa", "confirmada" no código |
| **Recusada** | Status final da solicitação que o admin negou, com motivo opcional que o dono vê. | "rejeitada", "negada" |
| **Expirada** | Status final da solicitação sem resposta até o início da aula. Libera o horário. | "vencida" na interface |
| **Status efetivo** | O status que a API mostra: `pendente` cujo início já passou vale como `expirada`, mesmo que o banco ainda guarde `pendente` (ADR-0011). | |
| **Ocupa o horário** | Situação de uma reserva `pendente` (não expirada) ou `aprovada`: bloqueia outras reservas sobrepostas. É o que a agenda mostra por padrão. | "ativa" (não é mais status) |
| **Aprovar / recusar** | Decisão do admin sobre uma solicitação (avulsa, ocorrência ou série inteira). Recusar datas específicas de uma série = recusar essas ocorrências e aprovar o resto. | "deferir", "indeferir" |
| **Fila de aprovação** | Lista das solicitações pendentes para o admin, ordenada por urgência (início mais próximo primeiro). | "caixa de entrada" |
| **Urgência / `expira_em`** | Momento em que a ocorrência pendente mais próxima de um item da fila expira (= início da aula). | "prazo" |
| **Reserva avulsa** | Reserva de uma única data. | "simples", "pontual" |
| **Reserva recorrente** | Conjunto de reservas semanais (mesmo ambiente, dia da semana e aulas) até o fim do semestre. | |
| **Grupo de recorrência** | Registro (`grupos_recorrencia`) que une as ocorrências de uma reserva recorrente. | "série" no código |
| **Ocorrência** | Cada reserva (data) dentro de um grupo de recorrência. | |
| **Prévia** | Simulação da recorrência que lista datas livres e em conflito, sem gravar. | "preview"; não confundir com *implantação de prévia* |
| **Conflito** | Sobreposição de tempo entre duas reservas que ocupam o horário (pendente ou aprovada) do mesmo ambiente. | "choque" |
| **Disponibilidade** | Situação livre/ocupada de um ambiente por aula numa data. | |
| **Cancelamento** | Mudar a reserva aprovada ou a solicitação pendente para `cancelada` (nunca apagar). Dono até o início da aula; admin sempre. Diferente de **recusar** (decisão do admin sobre uma pendente). | "excluir reserva" |
| **Agenda** | Visão de calendário (mês, semana, dia) das reservas. | |
| **Sessão** | Um token JWT emitido no login (um por dispositivo/navegador). Todas as sessões de uma conta caem juntas ao trocar/redefinir a senha, mudar o papel ou desativar a conta (ADR-0008). | "login ativo" |

## Termos de publicação (ADR-0009)

Não são do domínio, mas aparecem em tickets e no guia `docs/publicacao.md`.

| Termo | Definição | Evitar |
|---|---|---|
| **Site oficial (produção)** | O frontend publicado no Vercel a partir do branch `main`, com a API do Render e o banco do Neon. | "prod" em textos para o usuário |
| **Implantação de prévia** | Cópia do frontend que o Vercel publica para cada branch que não é o `main`. Não acessa a API, salvo se a URL entrar em `CORS_ORIGENS`. | "prévia" sozinho (é a da recorrência) |
| **API dormindo** | Estado do web service grátis do Render após 15 min sem tráfego; a próxima requisição o acorda em cerca de 1 minuto. | "fora do ar" |
| **Foto reduzida** | A versão que o servidor guarda no banco: lado maior até 1600 px, JPEG, sem metadados (ADR-0010). | "miniatura" (não existe na v1) |
