# Spec: Reserva de salas e laboratórios (v1)

Status: ready-for-agent
Responsável: Atlas
Fonte da verdade: `decisoes.md` (se algo aqui contradiz, vale `decisoes.md`).
Contrato da API: `docs/api-contrato.md` (1.5). Termos: `GLOSSARY.md`. Decisões técnicas: `docs/adr/`.
Rodada 6: reservas com **aprovação do admin** (RN10, RN11; ADR-0011). Substitui o fluxo em que o professor reservava direto.

## 1. Problema

Na FATEC Indaiatuba, professores reservam salas e laboratórios de forma informal (planilha, recado,
secretaria). Isso gera reservas duplicadas, falta de visibilidade sobre o que cada ambiente oferece
(equipamentos, softwares instalados, capacidade) e retrabalho a cada semestre para repetir as mesmas
reservas semanais.

O sistema web resolve isso com: catálogo de ambientes com fotos, equipamentos e softwares; agenda
visível; reserva por aulas (slots da grade) com bloqueio de conflito garantido no banco; reserva
semanal recorrente até o fim do semestre com prévia de conflitos. Desde a rodada 6, o pedido do professor é uma
**solicitação** que a coordenação aprova ou recusa; o horário fica segurado enquanto ela decide.

## 2. Usuários

| Perfil | Quem é | O que faz |
|---|---|---|
| **Visitante** (sem login) | Qualquer pessoa na rede da escola | Consulta ambientes, fotos, equipamentos, softwares, grade de horários e agenda (sem ver RM). |
| **Professor** (`papel = professor`) | Docente com conta criada pelo admin | Tudo do visitante + **solicita** reservas (avulsa e recorrente), que ficam pendentes até o admin decidir; vê e cancela as próprias reservas e solicitações; vê o motivo de uma recusa; troca a própria senha. |
| **Admin** (`papel = admin`) | Coordenação/secretaria | Tudo do professor + CRUD de ambientes, fotos, equipamentos, softwares, professores, horários e semestres; **aprova ou recusa solicitações** (fila por urgência, contador no menu); cancela qualquer reserva; reserva (já aprovada) inclusive em nome de um professor. |

Não há autocadastro: só o admin cria contas. O primeiro admin vem de variáveis de ambiente no seed.

## 3. Histórias de usuário

### Consulta
- **H01** Como visitante, quero listar os ambientes filtrando por tipo, capacidade mínima, equipamento e software, para achar um lugar adequado à aula.
- **H02** Como visitante, quero filtrar ambientes livres numa data e num conjunto de aulas seguidas, para saber onde ainda posso reservar.
- **H03** Como visitante, quero abrir um ambiente e ver descrição, capacidade, galeria de fotos, equipamentos (quantidade + especificação) e softwares instalados.
- **H04** Como visitante, quero ver a agenda em visão mensal e em visão de semana/dia, filtrando por ambiente.

### Reserva
- **H05** Como professor, quero entrar com RM e senha.
- **H06** Como professor, quero solicitar um ambiente numa data escolhendo uma ou várias aulas seguidas do mesmo turno, e que o horário fique segurado para mim enquanto o admin não responde. (Rodada 6: antes reservava direto.)
- **H07** Como professor, quero solicitar um ambiente toda semana (mesmo dia da semana e mesmas aulas) até o fim do semestre, vendo antes quais datas estão em conflito (inclusive as seguradas por solicitações de outros, "aguardando aprovação"), e escolher pedir só as livres ou desistir.
- **H08** Como professor, quero ver "Minhas reservas" (futuras e passadas) com a situação de cada uma (aguardando aprovação, aprovada, recusada com o motivo, expirada, cancelada) e cancelar uma ocorrência ou todas as ocorrências futuras de uma recorrência, estejam pendentes ou aprovadas.
- **H09** Como professor, quero trocar minha senha.

### Administração
- **H10** Como admin, quero cadastrar, editar, desativar e excluir ambientes.
- **H11** Como admin, quero enviar várias fotos de um ambiente, com legenda, reordenar e remover.
- **H12** Como admin, quero manter o catálogo de equipamentos e dizer quantos/quais existem em cada ambiente.
- **H13** Como admin, quero manter o catálogo de softwares (nome, versão, categoria) e dizer em quais ambientes estão instalados.
- **H14** Como admin, quero criar e editar contas de professores (inclusive outros admins), redefinir senha e desativar contas.
- **H15** Como admin, quero editar a grade de aulas (turno, ordem, início, fim, dias da semana).
- **H16** Como admin, quero cadastrar semestres letivos (nome, início, fim).
- **H17** Como admin, quero cancelar qualquer reserva a qualquer momento e reservar em nome de um professor; minhas reservas já nascem aprovadas.

### Aprovação (rodada 6)
- **H18** Como admin, quero ver a fila de solicitações pendentes ordenada por urgência (a que começa antes primeiro), filtrando por ambiente, professor, tipo (avulsa/recorrente) e período, ou ordenada por chegada.
- **H19** Como admin, quero aprovar ou recusar uma solicitação avulsa com um clique; ao recusar, posso escrever um motivo que o professor verá.
- **H20** Como admin, quero aprovar ou recusar uma série recorrente inteira com um clique, ou recusar só algumas datas e aprovar o resto.
- **H21** Como admin, quero ver no menu quantas solicitações estão esperando resposta.
- **H22** Como professor, quero cancelar uma solicitação que ainda está pendente, liberando o horário.
- **H23** Como professor, quero que um pedido sem resposta até o início da aula expire sozinho, liberando o horário, e ver isso em "Minhas reservas".
- **H24** Como visitante ou professor, quero ver na agenda e na disponibilidade os horários "aguardando aprovação", com aparência diferente dos aprovados, sabendo que não posso pedi-los.

## 4. Regras de negócio

### RN01 Ambientes
- Um ambiente (`salas`) tem `tipo` de uma lista fechada: `sala`, `lab_informatica`, `lab_ciencias`, `lab_outro`, `auditorio`, `outro` (lista em `docs/api-contrato.md` §2.3).
- Ambiente inativo (`ativo = false`) não aparece para visitante/professor e não aceita reservas novas; reservas existentes continuam.
- Ambiente com reservas (qualquer status) não pode ser excluído: o admin desativa.

### RN02 Grade de horários (aulas)
- Reservas são feitas **por aula** (slot de `horarios_aula`), nunca por horário livre.
- Cada aula tem turno (`manha`, `tarde`, `noite`), ordem dentro do turno, início, fim e dias da semana em que vale (ISO: 1 = segunda … 7 = domingo). Há aulas aos sábados.
- Duas aulas ativas que valem num mesmo dia da semana não podem se sobrepor no tempo.
- A reserva guarda uma **cópia** de início e fim (snapshot). Editar a grade depois não altera reservas já feitas.

### RN03 Aulas seguidas
- Numa reserva avulsa o professor escolhe 1..N aulas. Elas devem ser:
  - do **mesmo turno**;
  - com `ordem` **consecutiva** (sem buracos);
  - todas ativas e válidas no dia da semana da data escolhida.
- A reserva ocupa o intervalo `[início da primeira aula, fim da última aula)`; intervalos entre aulas (ex.: 09:10–09:30) ficam dentro do bloco.
- Uma reserva = um bloco contínuo numa data (uma linha em `reservas`).

### RN04 Conflito
- Nunca duas reservas que **ocupam o horário** (status `pendente` ou `aprovada`, RN10) do mesmo ambiente com intervalos sobrepostos na mesma data. Intervalos que apenas se tocam (fim = início) não conflitam.
- Validação no service (mensagem amigável, lista de conflitos com o status de cada um) **e** no banco: constraint de exclusão `EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente','aprovada'))` (ADR-0003 adendo 2, ADR-0011). Se duas requisições concorrentes passarem pelo service, o banco rejeita a segunda e a API devolve o mesmo 409. A criação pega uma trava por sala antes de conferir (ADR-0003 adendo 1).
- A solicitação pendente segura o horário: quem pediu primeiro fica com ele até o admin decidir. Vale também para o admin, que recusa a pendente antes de reservar por cima.
- Reservas recusadas, expiradas e canceladas não ocupam o ambiente.

### RN05 Datas válidas
- Não se cria reserva cujo início (data + início da primeira aula) já passou. Vale para professor e admin.
- Datas e horas são locais (fuso `America/Sao_Paulo`, variável `TZ`). O banco guarda `date` + `time` sem fuso.
- Reserva avulsa pode ser em qualquer data futura (não precisa estar dentro de semestre).

### RN06 Recorrência semanal
- O professor informa ambiente, data inicial e aulas (mesmas regras de RN03). As ocorrências são a data inicial e todas as datas `+7, +14, …` dias até a `data_fim` do **semestre que contém a data inicial**. Sem semestre contendo a data inicial: erro 422 `SEM_SEMESTRE`.
- As regras de criação (aulas válidas, ambiente ativo, início no futuro) valem para a data inicial. A data inicial
  pode estar ocupada: aparece na prévia como conflito e o professor não a reserva.
- **Prévia** (não grava nada): lista cada data com `livre: true|false` e, se ocupada, quem ocupa.
- **Confirmação**: o cliente envia explicitamente as datas que quer reservar (normalmente só as livres). Pedida por professor, a série inteira nasce `pendente` (RN10); pelo admin, `aprovada`. O servidor valida que cada data pertence à série, e grava todas numa transação: se alguma ficou ocupada entre a prévia e a confirmação, nada é gravado e a API devolve 409 com os conflitos atuais (o cliente refaz a prévia).
- Todas as ocorrências gravadas compartilham um `grupo_recorrencia_id` (tabela `grupos_recorrencia`). O dono do grupo é o professor das
  reservas (não quem as criou): ele vê e cancela o grupo, mesmo quando o admin o criou em seu nome.

### RN07 Cancelamento
- Cancelar não apaga: `status = 'cancelada'`, grava `cancelada_em`, `cancelada_por_id` e `motivo_cancelamento` opcional.
- Cancela-se reserva `aprovada` **ou** solicitação `pendente` (o professor desiste do pedido; o horário é liberado na hora).
- Professor cancela **só as próprias**, e só enquanto `agora < data + início`. Depois disso: 422 `RESERVA_JA_INICIADA` (aprovada) ou 409 `SOLICITACAO_EXPIRADA` (a pendente já expirou).
- Admin cancela qualquer reserva aprovada a qualquer hora (inclusive já iniciada ou passada), e pode cancelar uma pendente; para a pendente de outro professor, o normal é **recusar** (RN10).
- Cancelar o grupo: cancela todas as ocorrências **pendentes ou aprovadas e ainda não iniciadas** do grupo (para professor e admin). Ocorrências passadas ficam como histórico. Resposta informa quantas foram canceladas.
- Cancelar uma reserva já cancelada: 409 `RESERVA_JA_CANCELADA`; recusada: 409 `SOLICITACAO_RECUSADA`.

### RN08 Permissões e autenticação
- Login com RM + senha → JWT Bearer (HS256, expira em `JWT_EXPIRA_MINUTOS`, padrão 480). Senhas com bcrypt.
- O professor dono da reserva vem **sempre do token**. Professor que envia `professor_id` no corpo recebe 403. Admin pode enviar `professor_id` para reservar em nome de outro.
- Conta inativa não loga (401) e tokens dela passam a ser rejeitados (401).
- Erros seguidos de senha bloqueiam temporariamente o login daquele RM naquele IP (e, acima de um teto, o IP): ADR-0007.
  Na publicação no Render o teto por IP fica desligado (todos chegam pelo mesmo balanceador): ADR-0009.
- Errar a senha atual 5 vezes em 5 minutos na troca da própria senha bloqueia a troca por 5 minutos (ADR-0007, adendo 1).
- Admin não pode desativar a si mesmo nem remover o próprio papel de admin (422 `OPERACAO_EM_SI_MESMO`).
- Rotas de leitura do catálogo e da agenda são públicas; a agenda pública mostra o **nome** do professor, nunca o RM.
- Só o admin aprova e recusa solicitações (RN10). O motivo de uma recusa só aparece para o dono da reserva e para admins.
- Matriz completa de permissões por rota: `docs/api-contrato.md`.

### RN09 Fotos
- Upload só por admin. Formatos JPEG, PNG, WebP; até `UPLOAD_MAX_MB` (padrão 5 MB). O servidor confere o conteúdo (assinatura do arquivo), não só a extensão.
- O servidor reduz a foto no upload (lado maior até 1600 px, JPEG, sem metadados como o GPS) e guarda só essa
  versão **no banco** (ADR-0010; antes ficava em volume Docker, ADR-0005). O nome público é gerado pelo servidor
  (UUID + `.jpg`); o nome original não é usado.
- A API serve as fotos em `/uploads/...` com cache longo (contrato §4.1). Fotos antigas em disco são importadas
  para o banco automaticamente ao subir o backend.
- Ordem da galeria editável; excluir foto apaga o registro (com a imagem).

### RN10 Aprovação de reservas (rodada 6, ADR-0011)
- O pedido de um professor (avulso ou recorrente) é uma **solicitação**: a reserva nasce com status `pendente`. Sem aprovação do admin não há reserva.
- Ciclo de status:
  ```
  pendente ──aprovar (admin)──────────────────────────▶ aprovada ──cancelar──▶ cancelada
  pendente ──recusar (admin, motivo opcional)─────────▶ recusada
  pendente ──início da aula sem resposta (RN11)───────▶ expirada
  pendente ──cancelar (dono ou admin)─────────────────▶ cancelada
  ```
  `recusada`, `expirada` e `cancelada` são finais. Até a rodada 5 existia `ativa`; as reservas existentes viram `aprovada` na migration.
- `pendente` e `aprovada` **ocupam o horário** (RN04). Recusar, expirar ou cancelar libera na hora.
- Reserva criada pelo admin, inclusive em nome de um professor, **já nasce aprovada**.
- **Série**: o admin aprova ou recusa a série inteira com um clique, ou recusa datas específicas (por ocorrência) e aprova as demais pendentes, numa operação só. Também pode decidir ocorrência por ocorrência.
- Aprovar exige que o ambiente e a conta do professor continuem ativos (senão 422 `SALA_INATIVA` / `PROFESSOR_INATIVO`); recusar sempre pode, enquanto pendente.
- Aprovar ou recusar o que não está mais pendente: 409 (`SOLICITACAO_EXPIRADA`, `SOLICITACAO_JA_APROVADA`, `SOLICITACAO_RECUSADA`, `RESERVA_JA_CANCELADA`). Para desfazer uma aprovação, o admin cancela.
- O motivo da recusa é opcional (≤ 200 caracteres) e o professor o vê em "Minhas reservas".
- Fila do admin: um item por solicitação avulsa e um por série com alguma ocorrência pendente; ordenada por **urgência** (início da ocorrência pendente mais próxima), com opção por chegada; filtros por ambiente, professor, tipo e período. Contador de itens pendentes no menu do admin.
- Agenda e disponibilidade mostram a pendente com aparência diferente da aprovada, com o nome do professor e nunca o RM; quem tenta o mesmo horário recebe o conflito "aguardando aprovação".
- Sem e-mail nem notificação (fora da v1): o professor acompanha em "Minhas reservas"; o admin, pelo contador.

### RN11 Expiração sem worker (ADR-0011)
- Uma solicitação pendente **expira no início da aula** (`data + início da primeira aula`), por ocorrência: numa série, cada data expira no seu dia; as outras continuam pendentes.
- Não há processo em segundo plano (o Render grátis dorme). A expiração é **calculada na leitura**: toda resposta e todo filtro usam o *status efetivo* (`pendente` com início já passado = `expirada`). O banco só grava `expirada` quando a linha atrapalha uma escrita (uma reserva nova que a sobrepõe, ou uma decisão/cancelamento dela). Leituras nunca escrevem.
- Aprovar, recusar ou cancelar uma solicitação expirada: 409 `SOLICITACAO_EXPIRADA`.

## 5. Fora de escopo (v1)

- Bloqueio de ambiente por manutenção.
- Notificações, e-mail, lembretes (inclusive avisar o professor da aprovação/recusa).
- Limite de solicitações pendentes por professor; aprovação automática; prazos de resposta diferentes do início da aula.
- Relatórios, exportação PDF/CSV.
- Autocadastro e recuperação de senha por e-mail (o admin redefine).
- Feriados/calendário acadêmico (recorrência não pula feriados; o professor desmarca na prévia).
- Recorrência diferente de semanal, ou que cruze semestres.
- Editar uma reserva existente (cancela e cria outra).
- Impedir que o mesmo professor reserve dois ambientes no mesmo horário.
- Aulas seguidas que atravessam turnos.
- Plugins pagos do FullCalendar (timeline/resource).
- Refresh token, SSO, LDAP.
