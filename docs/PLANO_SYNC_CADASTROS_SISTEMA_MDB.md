# Plano — cadastros da aba Sistema (admin/configuracoes) gravados no MDB com segurança

Levantamento de 03/12/2026, versão 1.154.x.

Fontes medidas:
- Cópias das 4 bases de produção (OS Atual, OS AntigaCore, Papelaria Atual, Papelaria Antiga), lidas só para leitura. Os relacionamentos foram lidos via DAO (`DBEngine.120`, coleção `Relations`). O `MSysRelationships` não tem permissão de leitura.
- O export do cliente Access `analise-clients-access/Sagra Cliente - OS Atual/`, que traz as tabelas vinculadas, as consultas e o VBA.
- O MySQL de produção, só para leitura.

Nada foi gravado em nenhuma base durante o levantamento.

### Status

- **Fase 0 concluída em 03/12/2026.** Script `scripts/relatorio_cadastros_mdb.py`, só leitura.
- **Fase 1 concluída em 03/12/2026, às 17:00.** Script `scripts/harmonizar_cadastros_mdb.py`.
  - **Inclusões:** 21 em produção, nenhuma exclusão ou alteração:
    - OS Atual: 4;
    - Papelaria Atual: 7;
    - Papelaria Antiga: 9;
    - OS AntigaCore: 1 (`Livreto`).
  - **Ensaio antes, em cópias:** linhas existentes, relacionamentos e consultas do Access ficaram intactos. A integridade referencial aceitou os nomes novos e recusou nome inexistente. O resultado em produção foi idêntico ao do ensaio.
  - **Backup** das 4 MDBs em `backups/cadastros_mdb_20261203_170000/`. O registro das linhas incluídas está em `analise-clients-access/harmonizacao_producao_20261203_170000.json`.
- **Decisões aplicadas:**
  - **Conflitos de código:** não mexer.
  - **Renomeações em papel e formatos** (mesmo código, nomes que nunca coexistem, como `ap 75gr` → `ap 75gr AA`): não incluídas, para não ressuscitar itens renomeados nas caixas do Access.
  - **Itens só da web:** ficam na web e inativos. As situações `Grav. Concluída` e `Gravação Externa` foram inativadas em `tabSystemCatalog`.
  - **Valores históricos** `Gravação (NÃO USAR)` e `SEFOC/GRAV`: ficam como estão.
- **Fase 2 construída em 03/12/2026** (ainda não publicada; padrão `CATALOGO_MDB_MODO=desligado`, comportamento igual ao de antes):
  - **Só cadastros novos vão ao Access.** Ao subir, a coluna `tabSystemCatalog.EstadoAccess` nasce com `legado` em todos os itens existentes, e a fila nunca os envia.
  - **Itens atuais que só existem na web:** são inativados (não gravados no MDB) por `scripts/inativar_catalogo_fora_mdb.py`. Simula por padrão; `--aplicar` grava `Ativo = 0`. Lê as MDBs só de cópia.
  - **Política:** `services/catalog_mdb_policy.py` — limite por lista, caracteres proibidos, cp1252, código/sequência no fim, padrões do VBA. Categoria é só leitura.
  - **Executor:** `services/catalog_mdb_sync_service.py` — fila `tabCatalogoMdbOperacao` gravada na mesma transação do item; inclusão por base em transação, idempotente, na ordem OS Atual → Papelaria Atual → Papelaria Antiga → AntigaCore; retentativa com espera crescente; erro definitivo vira estado `falhou` + alerta ao administrador, nunca erro para o usuário. Nunca DELETE/UPDATE no MDB.
  - **Regras na web (só com o módulo ligado):** item `pendente`/`falhou` não aparece nas listas; renomear bloqueado; excluir bloqueado depois de enviado (só desativar); botão "Tentar de novo" para `falhou`.
  - **Testes:** `tests/test_catalog_mdb_sync.py` (inclui integração real numa MDB temporária criada via DAO).
- **Próximo passo:** publicar com `CATALOGO_MDB_MODO=simulacao`, conferir `tabCatalogoMdbOperacao`; depois rodar o script de inativação com `--aplicar` e só então `ativo` (Fase 3).

---

## 1. O que a aba Sistema configura hoje

Arquivos:
- Tela: `apps/web/src/features/configuracoes/components/SistemaSettingsSection.tsx`.
- API: `app/backend/routers/admin_system_routes.py` (`/api/admin/system/catalog/...`).
- Serviço: `app/backend/services/system_catalog_service.py`.

O catálogo é uma **camada só do MySQL**: as tabelas `tabSystemCatalog` e `tabSystemCatalogVariacao`. Cada lista é formada assim:
- os valores **em uso**, descobertos por `SELECT DISTINCT` nas tabelas de OS;
- mais os itens **cadastrados** na web;
- menos os itens **desativados** na web.

Nenhuma operação da aba grava no Access hoje.

| Lista na web | Onde o Access guarda | Chave / tamanho no Access | Campo que referencia (tamanho) | Integridade referencial no MDB |
|---|---|---|---|---|
| Setores | `tabSetor` (Setor, SetorSeq, ProxSetor) | `Setor` Texto(20) PK | `tabAndamento.SetorLink` (20) | **Sim**, nas 4 MDBs |
| Situações | `tabSituacao` (Situacao, Seq, ProxSit, Ocultar) | `Situacao` Texto(50) PK | `tabAndamento.SituacaoLink` (50) | **Sim**, nas 4 MDBs |
| Máquinas | `tabMaquinas` (Maquina, Seq) | `Maquina` Texto(20) PK | `tabDetalhesServico.MaquinaLink` (20) | **Sim** em OS Atual e Papelaria Antiga |
| Produtos | `tabTipoPubModelos` (TipoPublicacaoLink, Seq) | Texto(30) PK | `tabDetalhesServico.TipoPublicacaoLink` (30) | **Sim** em OS Atual e Papelaria Antiga |
| Categorias | `tabCategorias` (Categoria) | Texto(10) PK | `tabProtocolos.CategoriaLink` (10) | **Sim**, nas 4 MDBs |
| Papel | `tabPapel` (CodPapel PK, Papel, Seq, Formato, Espessura, Disponivel…) | `Papel` Texto(20); PK numérica sem autonumeração | `tabDetalhesServico.PapelLink` (20), texto livre | Não |
| Cores | `tabCores` (Cod PK, Cor) | `Cor` Texto(50); PK numérica | `tabDetalhesServico.Cores` (**16**), texto livre | Não |
| Formatos | `tabFormatos` (CodFormato PK, Formato, CabemNoA4, Seq) | `Formato` Texto(60); PK numérica | `tabDetalhesServico.FormatoLink` (60), texto livre | Não |
| Clientes | `tabDeputados` / `tabOrgaos` / `tabMesa` (AntigaCore) | — | `tabProtocolos.CodUsuarioLink` | Já tratado pelo painel Solicitantes, que grava primeiro no MDB |
| Acabamentos e variações | não existe (`DescAcabamento` é memorando livre) | — | — | Só web |
| Máquinas: grupos e configuração | não existe | — | — | Só web |
| Produtos: etapas | não existe | — | — | Só web |

Em todos os relacionamentos que impõem integridade, a **atualização é em cascata** e a **exclusão não é em cascata**.

---

## 2. Achados que definem o desenho

### A1. O Access lê as listas da AntigaCore, mas valida em cada MDB
- O cliente vincula `tabSetor`, `tabSituacao`, `tabMaquinas`, `tabTipoPubModelos`, `tabPapel`, `tabCores`, `tabFormatos` e `tabCategorias` à **OS AntigaCore**. É dali que saem as caixas de seleção.
- Já `tabAndamento`, `tabDetalhesServico` e `tabProtocolos` ficam em **OS Atual / Papelaria Atual**. Cada uma dessas MDBs tem a **sua própria cópia** das listas, e a integridade referencial é imposta contra essa cópia local.

Consequência: um setor que exista só na AntigaCore aparece na caixa do Access. Mas gravar um andamento com ele na OS Atual falha com o erro 3201, "é necessário um registro relacionado em tabSetor". Isso vale para o Access e para o gravador MDB da web. **Todo item novo precisa existir em todas as MDBs antes de aparecer em qualquer lista.**

### A2. As 4 cópias já estão divergentes hoje
- **Setor** `Correspondência`: falta na Papelaria Antiga.
- **Situação** `Gravação Ext. Concluída`: falta na Papelaria Antiga.
- **Máquinas** `Komori/PM52` e `Mont. de Arq.`: faltam nas duas Papelarias.
- **Produtos**:
  - `Banner` falta nas Papelarias;
  - `Ct Gab (Digital)` existe só na AntigaCore;
  - `Livreto` existe só nas Papelarias.
- **Papel, cores e formatos**: nomes diferentes para o mesmo código, por exemplo:
  - `ap 75gr` × `ap 75gr AA`;
  - `Ct Visita 50 x 90` × `Ct Visita1 50 x 90`.
- **Os códigos numéricos não são globais.**
  - `tabCores.Cod` 0 é "Azul" nas OS e "Sem Cor" nas Papelarias.
  - `tabSetor.SetorSeq` é deslocado entre as bases de OS e as de Papelaria.

  O que liga os registros é o **nome**, não o código.

### A3. O catálogo web já tem itens que não existem em nenhuma MDB
- Situação `Grav. Concluída` (ativa) e `Gravação Externa` (ativa).
- Setor `Gravação Externa` (inativo).
- No MySQL ainda há andamentos com os setores `Gravação (NÃO USAR)` (1 linha, 2016) e `SEFOC/GRAV` (1 linha, 2012). Nenhum deles existe nas MDBs.
- Variações só de maiúscula ou de espaço no fim (`SEDIR `, `Sielt`, `encam. De Docum.`) existem também dentro do Access, aos milhares. A integridade do Access aceita essas variações, porque compara sem diferenciar maiúsculas e ignora espaço no fim. Não são problema, mas a comparação da web precisa seguir a mesma regra.

Se uma OS nova usar uma dessas situações, a gravação no MDB já falha hoje.

### A4. O Access usa posições e códigos "mágicos"
- `formPrincipalDetalhesAndamento` seleciona o setor com `comboSetor.ListIndex = SetorSeq - 1`. A caixa é ordenada por `SetorSeq`.
  - **Inserir no meio da sequência desloca a seleção de todos os setores seguintes.**
  - Item novo só pode entrar **no fim** (`SetorSeq` = máximo da própria MDB + 1).
  - Os itens existentes nunca são renumerados.
- `tabSituacao.Seq` é o "código de status" usado no VBA: 1 = Entrada Inicial, 11 = Cancelado, 15 = Entregue, 2 = demais. `ProxSit` usa os valores especiais 100, 200 e 300.
  - Situação nova entra com `Seq = 2`, `ProxSit = 0`, `Ocultar = Não`.
- `tabMaquinas.Seq` e `tabTipoPubModelos.Seq` só agrupam (0, 1 ou 2). Item novo entra com `Seq = 2`.

### A5. "Ativo/inativo" da web não tem equivalente seguro no Access
- `tabSetor`, `tabMaquinas`, `tabTipoPubModelos`, `tabCategorias`, `tabCores` e `tabFormatos` **não têm campo de ativo**.
- `tabSituacao.Ocultar` tem outro sentido: `Entregue`, `Cancelado` e `Gravação` estão ocultas porque são lançadas por formulários próprios, não porque estão inativas.
- `tabPapel.Disponivel` só ordena a lista (`consPapel`), não filtra.

**Desativar na web nunca deve apagar nem alterar nada no MDB.**

### A6. Renomear no MDB reescreve o histórico em cascata
Mudar o nome de um setor em `tabSetor` dispara a atualização em cascata de `tabAndamento.SetorLink`:
- até 536 mil linhas na AntigaCore;
- 86 mil linhas na OS Atual.

Isso estoura `MaxLocksPerFile` (erro 3052), trava o Access dos usuários e gera alteração em massa para o sync. **Renomear fica proibido para listas com MDB.**

### A7. Outras restrições
- **Tamanho efetivo** é o menor entre a lista e o campo que a referencia. Cor: 16 (não 50), setor: 20, máquina: 20, produto: 30, papel: 20, categoria: 10, formato: 60. A web hoje aceita 255.
- **Texto em cp1252.** Caracteres fora dessa codificação viram `?`.
- **Comparação.** O Access compara sem diferenciar maiúsculas de minúsculas; espaço no fim cria valores "fantasmas" (`SEDIR `).
- **Aspas no VBA.** O VBA monta SQL e `FindFirst` concatenando texto, então `'`, `"`, `#`, `[` e `]` em nomes quebram o Access.
- **Categoria.** O Access mapeia categoria para tabela de cadastro (Deputado/Órgão/Mesa). Criar categoria nova não tem efeito útil e quebra o cadastro de usuários. **Categoria fica só leitura.**
- **Fila MDB atual.** A fila do gravador MDB (`routers/mdb_writer.py`) é **em memória**: um reinício perde as tarefas. Para cadastros, que são raros e precisam valer nas 4 bases, é preciso uma fila **durável**.

---

## 3. Regras de segurança (invariantes)

1. **Só inclusão vai para o MDB.** Desativar e ativar ficam só na web (A5). Renomear é bloqueado (A6). Excluir só passa nas condições da regra 6.
2. **Nada é selecionável antes de existir nas 4 MDBs.**
   - O item nasce com estado `pendente_access` e não aparece em listas, filtros nem formulários.
   - Ele vira `sincronizado` só depois de confirmado em todas as bases.
3. **Ordem da inclusão: primeiro as bases que validam, por último a que exibe.** A ordem é:
   1. OS Atual
   2. Papelaria Atual
   3. Papelaria Antiga
   4. OS AntigaCore

   Assim o Access nunca oferece um item que a base de OS ainda recusaria.
4. **Idempotência.** Cada passo é "inserir se não existir", com comparação sem diferenciar maiúsculas e com espaços normalizados. Repetir o passo é seguro.
5. **Não alterar linhas existentes.**
   - Nunca fazer `UPDATE` em `SetorSeq`, `Seq`, `ProxSetor`, `ProxSit`, `Ocultar` ou códigos de linhas que já existem.
   - Códigos de linhas novas são calculados **por MDB** (máximo + 1 da própria tabela), nunca reaproveitados.
6. **Exclusão** só é permitida quando todas estas condições valem:
   - o item foi criado pela web;
   - nunca foi usado em nenhuma das 4 MDBs nem no MySQL;
   - a checagem é refeita dentro da transação de cada MDB, logo antes do `DELETE`.

   A ordem é a inversa da inclusão: AntigaCore primeiro, para sumir da tela do Access. Se alguma base acusar uso (erro 3200 da integridade referencial), o processo para e o item volta a `sincronizado`.
7. **Uma MDB por vez, um escritor por arquivo.**
   - Reaproveitar o disjuntor de saturação do gravador atual (-1036, pausa de 90 s).
   - Usar uma trava por arquivo compartilhada com o `mdb-sync-worker`, para não concorrer com as gravações de OS.
8. **Respeitar `MYSQL_ONLY` / `is_mdb_write_enabled()`.** Com o MDB desligado, o comportamento é o de hoje, só web. A inclusão entra direto como `sincronizado`.
9. **Erros não travam e não aparecem como erro para o usuário.**
   - A tela mostra só um selo de estado: "Enviando ao Access…", "Disponível" ou "Aguardando o Access".
   - Detalhe técnico vai para o log e para o alerta de administrador que já existe (`handle_mdb_sync_failure`).
   - Falha numa MDB nunca derruba a API.
10. **Trilha de auditoria.** Cada operação registra quem fez (ponto), o que fez, o estado por MDB e a linha exata inserida ou excluída. Isso basta para desfazer à mão.

---

## 4. Arquitetura proposta

### 4.1 Política por lista — `app/backend/services/catalog_mdb_policy.py` (novo)
Um registro declarativo por categoria, com estes campos:
- tabela e coluna de nome;
- tamanho efetivo;
- MDBs de destino;
- função que monta a linha nova com os padrões da A4;
- consulta de "está em uso" por MDB;
- se permite incluir e se permite excluir.

| Categoria | MDB | Incluir | Excluir | Linha nova |
|---|---|---|---|---|
| setor | 4 bases | sim | só a regra 6 | `Setor`, `SetorSeq = max+1`, `ProxSetor = 0` |
| situacao | 4 bases | sim | só a regra 6 | `Situacao`, `Seq = 2`, `ProxSit = 0`, `Ocultar = Não` |
| maquina | 4 bases | sim | só a regra 6 | `Maquina`, `Seq = 2` |
| produto | 4 bases | sim | só a regra 6 | `TipoPublicacaoLink`, `Seq = 2` |
| papel | 4 bases | sim | só a regra 6 | `CodPapel = max+1`, `Papel`, `Disponivel = Sim`; demais campos nulos |
| cor | 4 bases | sim (até 16 caracteres) | só a regra 6 | `Cod = max+1`, `Cor` |
| formato | 4 bases | sim | só a regra 6 | `CodFormato = max+1`, `Formato`, `CabemNoA4 = 0`, `Seq = max+1` |
| categoria | — | **não** (só leitura) | não | — |
| cliente | — | painel Solicitantes (já grava no MDB) | — | — |
| acabamento, variações, grupos e config. de máquina, etapas | — | só web | só web | — |

### 4.2 Fila durável — tabela MySQL `tabCatalogoMdbOperacao` (script em `deploy/sql/`)
Colunas:
- `ID`
- `Categoria`, `Rotulo`
- `Acao` (`incluir` / `excluir`)
- `Estado` (`pendente`, `aplicando`, `concluido`, `bloqueado`, `falhou`)
- `EstadoPorMdb` (JSON: base → `ok` / `pendente` / `erro` + mensagem)
- `LinhasGravadas` (JSON com a linha exata por base)
- `Tentativas`, `ProximaTentativaEm`
- `CriadoPorPonto`, `CriadoEm`, `AtualizadoEm`

Também é preciso acrescentar a coluna `EstadoAccess` em `tabSystemCatalog`, com os valores `nao_aplica`, `pendente_access`, `sincronizado` e `removendo`.

### 4.3 Executor — `app/backend/services/catalog_mdb_sync_service.py` (novo)
1. **Validação de entrada** (síncrona, devolve 400 com mensagem clara):
   - tamanho efetivo;
   - cp1252;
   - caracteres proibidos (`' " # [ ] |`);
   - espaços normalizados;
   - duplicidade sem diferenciar maiúsculas, conferida no catálogo **e** nas 4 MDBs. Os nomes das MDBs ficam em cache de leitura de 5 minutos.
2. **Tentativa imediata.** Após gravar o catálogo como `pendente_access`, o executor tenta aplicar já, com limite de cerca de 20 s. Ele percorre as MDBs na ordem da regra 3. Cada base usa a própria transação pyodbc (`autocommit=False`) e faz:
   1. refaz a checagem "já existe?";
   2. calcula o código máximo + 1, se houver;
   3. `INSERT`;
   4. confere a linha relida;
   5. `commit`.
3. **Se não terminar a tempo**, a operação fica na fila. Um *loop* de retentativa a retoma em segundo plano, com espera crescente (15 s → 2 min → 10 min) e alerta ao administrador depois de N falhas. O *loop* fica no `SAGRA-Api`, com lock no MySQL (`GET_LOCK`) para não rodar duas vezes durante a ponte de publicação 8050/8051. Ele continua de onde parou porque o estado é por MDB.
4. **Conclusão.**
   - `tabSystemCatalog.EstadoAccess = sincronizado`, e o item passa a aparecer nas listas (`merge_catalog_labels` e `list_admin_items` filtram por estado).
   - As tabelas espelho do MySQL (`tabsetor`, `tabsituacao`, `tabmaquinas` e `tabtipopubmodelos`, hoje vazias) são preenchidas, como o `espelhar_mysql` do painel Solicitantes já faz.
5. **Falha definitiva** em uma base: erro de esquema, permissão ou validação que só a MDB acusou.
   - Estado `falhou`, alerta ao administrador.
   - As bases já gravadas **não** são desfeitas automaticamente. Inclusão é inofensiva enquanto ninguém usa o item, e o item continua invisível na web.
   - A tela de Sistema oferece "Tentar de novo" e "Descartar". "Descartar" remove só das bases onde o item nunca foi usado.

### 4.4 Modos (igual ao `SYNC_EVENTOS_MODO`)
`CATALOGO_MDB_MODO` no `.env`:
- `desligado`: comportamento de hoje.
- `simulacao`: valida e monta o plano por MDB e registra em `tabCatalogoMdbOperacao` com estado `simulado`, **sem abrir as MDBs para escrita**. O item é liberado na web como hoje. Serve para observar em produção o que seria gravado.
- `ativo`: grava conforme a seção 3.

### 4.5 Ajustes no que já existe
- `update_catalog_item`: rejeitar a troca de `label` para categorias com MDB.
- `delete_catalog_item`: passar pela regra 6 (com o executor) quando o MDB estiver ligado.
- Validação de entrada também no `create_variacao`? Não, é só web. Fica como está.
- Tela:
  - limite de caracteres por categoria (vem do `categories` da API);
  - selo de estado;
  - esconder "Incluir" em Categorias;
  - texto explicando que desativar não remove do Access.
- O gravador de OS (`mdb_writer`) passa a conferir, antes de gravar, se `SetorLink`, `SituacaoLink`, `MaquinaLink` e `TipoPublicacaoLink` existem na MDB de destino. Se não existirem, registra o motivo claro no log em vez do erro 3201 genérico. O `MaquinaLink` já faz isso (`_fetch_tab_maquinas`).

---

## 5. Fases

### Fase 0 — Reconciliação (só leitura, nenhum risco)
- Script `scripts/relatorio_cadastros_mdb.py`:
  - copia as 4 MDBs para uma pasta temporária;
  - lista as divergências da A2 e da A3, e os valores em uso no MySQL que não existem no MDB;
  - gera um relatório Markdown.
- **Entregável:** a lista de decisões para você (seção 7).

### Fase 1 — Harmonizar as 4 MDBs (uma vez, com sua aprovação item a item)
- Script com `--simular` (padrão) e `--aplicar`. Só **inclui** os nomes que faltam em cada base, com as regras das seções 3 e 4.1.
  - Exemplos: `Correspondência` na Papelaria Antiga; `Komori/PM52` nas Papelarias.
  - Nunca renomeia nem renumera.
- Ensaio completo em cópias das 4 MDBs. Depois, conferir que o cliente Access aberto numa cópia mostra e grava andamento com os itens novos.
- Produção: fora do horário, logo após o backup de 72 h, com o relatório antes/depois.
- O que é **divergência de nome com o mesmo código** (papel e formatos) **não** é corrigido automaticamente. Vai para a sua decisão.

### Fase 2 — Construir o módulo em `simulacao`
- Política, fila durável, executor, ajustes de API e tela, testes.
- Release, deploy e publicação em `simulacao`. Observar 1 a 2 semanas o que seria gravado.

### Fase 3 — Ativar a inclusão (`ativo`)
- Primeiro em setor, situação, máquina e produto, que são as listas com integridade referencial e onde o ganho é maior.
- Depois papel, cor e formato.
- Monitorar: tempo por MDB, tentativas, alertas.

### Fase 4 — Exclusão segura
- Só depois de a inclusão estar estável. Regra 6, ordem inversa, checagem de uso dentro da transação.

---

## 6. Testes

### Unitários (pytest, sem MDB real)
- política por categoria;
- validações (tamanho efetivo, cp1252, caracteres proibidos, duplicidade sem diferenciar maiúsculas);
- montagem da linha nova (`SetorSeq` no fim, `Seq = 2`, códigos por MDB);
- ordem de inclusão e de exclusão;
- idempotência (repetir um passo não duplica);
- estado por MDB e retomada após falha no meio;
- renomear bloqueado;
- exclusão negada se houver uso.

### Integração em cópias (marcador `@pytest.mark.mdb`, roda só no DEV)
- copia as 4 MDBs para uma pasta temporária e aplica inclusão e exclusão reais;
- confere a integridade referencial: depois da inclusão, um andamento com o setor novo grava nas 4 bases; antes da inclusão, falha com 3201;
- confere que a exclusão de um item usado falha com 3200 e nada muda;
- confere que nenhuma linha existente foi alterada (comparação antes/depois de todas as tabelas de listas).

### Manual
- Abrir o cliente Access apontando para as cópias e conferir:
  - caixas de setor e situação, inclusive a pré-seleção do setor atual;
  - tramitação;
  - gravação de OS com os itens novos.

### Regressão
- `pnpm test`, `pnpm typecheck`.

---

## 7. Decisões que dependem de você

1. **Divergências de nome com o mesmo código.** Qual nome vale em cada caso?
   - Papel: `ap 75gr` × `ap 75gr AA`, `Couché Fosco 115gr` × `Couché Fosco 115gr B`.
   - Formatos: `Ct Visita 50 x 90` × `Ct Visita1 50 x 90`, `Pasta c/ Bolso 320 x 440` × `470 x 440`, e outros.
   - Ou deixamos como está e só incluímos os que faltam?
2. **Itens da web que não existem no Access.**
   - `Grav. Concluída` e `Gravação Externa` (situações ativas): incluir no Access ou desativar na web?
   - `Gravação Externa` (setor inativo): descartar?
3. **Valores sujos já gravados em OS** (`SEDIR ` com espaço, `Gravação (NÃO USAR)`, `SEFOC/GRAV`): ficam como histórico, corrigimos no MySQL, ou incluímos no Access?
4. **Papelaria Antiga** recebe inclusões? Ela ainda recebe andamentos de OS antigas, então a recomendação é **sim**.
5. **Cliente Access de Papelaria.** O export analisado é o da OS Atual. Confirmar que o cliente de Papelaria também vincula as listas à AntigaCore (exportar como foi feito com o de OS).

---

## 8. Riscos e mitigação

| Risco | Mitigação |
|---|---|
| Item aparece no Access antes de existir na base de OS (erro 3201 para o usuário) | Ordem da regra 3: a AntigaCore é a última |
| Item usado na web antes de existir no MDB | Estado `pendente_access` esconde o item das listas |
| Seleção errada de setor no Access | `SetorSeq` sempre no fim; nunca renumerar |
| Renomear em cascata trava a base | Renomear bloqueado |
| Exclusão apaga item usado | Exclusão só pela regra 6; a integridade referencial sem cascata de exclusão é a última barreira |
| Access ocupado ou bloqueado (-1036, 3218, 3260) | Trava por arquivo, disjuntor existente, fila durável com retentativa |
| Reinício da API no meio da operação | Estado por MDB no MySQL; retoma de onde parou |
| Duas instâncias (ponte 8050/8051) aplicando ao mesmo tempo | `GET_LOCK` no MySQL e passos idempotentes |
| Caractere inválido ou nome que quebra o VBA | Validação cp1252 e de caracteres proibidos |
| Divergência entre bases piorar com o tempo | Fase 1 + relatório da Fase 0 reaproveitado como verificação semanal |

---

## 9. Arquivos

### Novos
- `app/backend/services/catalog_mdb_policy.py`
- `app/backend/services/catalog_mdb_sync_service.py`
- `deploy/sql/<data>_catalogo_mdb_operacao.sql`
- `scripts/relatorio_cadastros_mdb.py`
- `scripts/harmonizar_cadastros_mdb.py`
- `app/backend/tests/test_catalog_mdb_*.py`

### Alterados
- `app/backend/services/system_catalog_service.py`: estado, filtro por estado, bloqueio de renomear, exclusão.
- `app/backend/routers/admin_system_routes.py`: estado e limites em `categories`; "Tentar de novo" e "Descartar".
- `app/backend/routers/mdb_writer.py`: trava por arquivo compartilhada; checagem de lista antes de gravar OS.
- `apps/web/src/features/configuracoes/components/SistemaSettingsSection.tsx` e `apps/web/src/api/adminSystem.ts`: limite, selo de estado, textos.
- `config/.env.example`: `CATALOGO_MDB_MODO=desligado`.
