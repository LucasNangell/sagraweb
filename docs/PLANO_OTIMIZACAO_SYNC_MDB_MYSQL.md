# Plano — Otimização da sincronia MDB ↔ MySQL

**Data:** 2026-11-30 (rev. 3: Fase 0 incorporada; fila de eventos via Data Macros em `.accdb` e
via Sub VBA nos clientes; roteiro de teste nas cópias de `C:\_SAGRA`)
**Status:** proposta para análise (nenhuma alteração de código ou de banco foi feita)
**Escopo:** serviço `SAGRA-SyncAndamentos` e demais acessos aos MDBs (monitor, dual-write da API)

Objetivo: manter **as mesmas regras de sincronia**, mudando apenas *quando* e *quanto* se lê e
grava, para que alterações feitas no MDB cheguem mais rápido ao MySQL com menos carga sobre os
arquivos Access e mais segurança/integridade.

---

## 1. Como funciona hoje

O serviço `SAGRA-SyncAndamentos` roda `sync_andamentos_service.py`, que usa como núcleo
`sync_andamentos_v2_Old.py`, além de `sync_policy.py` e `sync_os_deletes.py`.

| Rotina | Frequência | O que faz no MDB |
|---|---|---|
| Ciclo de andamentos | Recomeça **0,2 s** após o fim do anterior. Valor fixo no código, sem variável de ambiente (`sync_andamentos_v2_Old.py`, `Config.load`) | Relê **todos** os andamentos dos últimos 15 dias nos 2 MDBs + todas as chaves de `tabProtocolos` ≥ 2024 nos 2 MDBs (fase de exclusão de OS) |
| Reconciliação Protocolos/Detalhes (thread `bg_sync`) | A cada **5 s** (`SYNC_RELATED_RECONCILE_INTERVAL`) | **Abre conexão ODBC nova** em cada MDB e faz `SELECT *` de `tabProtocolos` e `tabDetalhesServico` ≥ 2024 inteiras; o mesmo no MySQL, mais `sync_related_baseline` inteiro |
| Monitor de divergência (`monitor_sync_andamentos_service.py`) | A cada 10 s (`MONITOR_SYNC_POLL_SECONDS`) | `COUNT` e lista de `CodStatus` dos últimos 15 dias nos 2 MDBs |
| API (dual-write, `routers/mdb_writer.py`) e sonda de acesso | Sob demanda | Gravações próprias, cada uma com conexão ODBC nova |

Resultado: o MDB recebe consultas completas várias vezes por segundo, 24 h por dia, mesmo quando
nada mudou.

---

## 2. Resultado da Fase 0 (diagnóstico executado em 2026-11-30 11:36)

Executado da máquina DEV contra os arquivos de produção, **somente leitura** (ODBC `ReadOnly=1`
e DAO aberto em modo não exclusivo/somente leitura). Nenhum dado ou estrutura foi alterado.

### 2.1 Arquivos e uso

| | OS Atual | Papelaria Atual |
|---|---:|---:|
| Tamanho do arquivo | **103 MB** (era 70 MB em jun/2026) | 89 MB (era 89 MB em jun/2026) |
| Andamentos (total) | 86.027 (eram 73.963 em jun) | 55.706 (eram 50.697 em jun) |
| Andamentos na janela de 15 dias | 2.473 | 1.088 |
| Andamentos nos últimos 2 dias (sáb/dom) | 106 | 1 |
| Protocolos / Detalhes | 6.586 / 6.586 | 4.447 / 4.414 |
| Máquinas registradas no `.ldb` | até 24 | até 13 |

- Todos os registros dos MDBs "Atual" são ≥ 2024: o filtro `AnoProtocoloLink >= 2024` não
  reduz nada; a "varredura completa" é a tabela inteira.
- **OS Atual cresceu 47% em tamanho para 16% a mais de dados** → arquivo inchado, precisa de
  Compactar e Reparar.
- O `.ldb` registra até 24 máquinas (OS) e 13 (Papelaria); parte pode ser de slots antigos, mas
  indica muitos usuários concorrentes no mesmo arquivo pelo share.

### 2.2 Estrutura e índices

| Tabela | Chave primária | Outros índices | Falta |
|---|---|---|---|
| `tabAndamento` | **`CodStatus` (PK)** nos 2 MDBs | `SetorLink`, `SituacaoLink` (FK) | índice em `Data`; índice em `(NroProtocoloLink, AnoProtocoloLink)` |
| `tabProtocolos` | `(NroProtocolo, AnoProtocolo)` | FKs de lookup | — |
| `tabDetalhesServico` | `(NroProtocoloLinkDet, AnoProtocoloLinkDet)` | FK única para `tabProtocolos` | — |

- **Correção em relação à versão anterior do plano:** `CodStatus` **já é chave primária**
  (o relatório de auditoria de junho indicava "anulável" por limitação da leitura via ODBC).
  Não há índice único a criar nem duplicatas a limpar.
- Nenhuma das 3 tabelas tem coluna de "data de alteração". `Data` em `tabAndamento` é a data
  digitada do andamento, não a data de gravação.
- Na Papelaria existe a relação `tabProtocolos → tabAndamento`, mas sem índice correspondente
  (relação sem integridade imposta). No OS Atual essa relação não existe.

### 2.3 Integridade dos dados nos MDBs

| Verificação | OS Atual | Papelaria |
|---|---:|---:|
| `CodStatus` nulo | 0 | 0 |
| `CodStatus` duplicado | 0 | 0 |
| `CodStatus` presente nos 2 MDBs | 0 | 0 |
| Chave duplicada em Protocolos/Detalhes | 0 | 0 |
| OS sem nenhum `UltimoStatus = True` | 0 | 0 |
| OS com mais de um `UltimoStatus = True` | 0 | 0 |
| `Data` nula | 0 | 0 |
| `Data` no futuro (> amanhã) | **2** (máx. 29/12/2026) | 0 |
| Protocolos sem Detalhes | 0 | **33** |

- `UltimoStatus` está **100% consistente** nos 2 MDBs. Isso confirma que as regravações de
  `UltimoStatus` feitas pelo sync a cada OS tocada são, em geral, escritas redundantes.
- Os 2 andamentos com data futura e os 33 protocolos da Papelaria sem detalhes são pontos de
  dados a conferir manualmente; não afetam o plano.

### 2.4 Tempos medidos (da máquina DEV; o servidor deve ser semelhante ou melhor)

| Consulta | OS Atual | Papelaria |
|---|---:|---:|
| Abrir conexão ODBC | 0,15–0,34 s | 0,15–0,18 s |
| Janela de 15 dias de andamentos (consulta atual do sync) | 0,04–0,08 s | 0,02–0,04 s |
| Janela de 2 dias (proposta) | 0,02–0,03 s | 0,02 s |
| Chaves de `tabProtocolos` (fase de exclusão de OS) | 0,01–0,04 s | 0,01–0,05 s |
| `SELECT *` de `tabProtocolos` (reconciliação) | 0,12–0,21 s | 0,08 s |
| `SELECT *` de `tabDetalhesServico` (reconciliação) | 0,10–0,29 s | 0,07–0,20 s |
| Busca por `CodStatus` (usa a PK) | 0,003–0,007 s | 0,003–0,004 s |
| Andamentos de uma OS por `(Nro, Ano)` (sem índice) | 0,019–0,025 s | 0,013–0,014 s |
| Varredura completa de `tabAndamento` | 0,4–2,9 s | 0,2–0,9 s |

### 2.5 Front-ends e cópias de teste em `C:\_SAGRA`

Verificado em 2026-11-30 (DAO somente leitura):

| Arquivo | Formato | Vínculos |
|---|---|---|
| `Sagra Cliente - OS Atual.accdb` | ACCDB (12.0) | 11 tabelas → `\\redecamara\...\Sagra Base - OS Atual.mdb` (inclui as 3 tabelas do sync) + AntigaCore, Papelaria Atual/Antiga |
| `Sagra Cliente - OS Atual.mdb` | MDB (Jet 4.0) | idem |
| `Sagra Cliente - Papelaria Atual.mdb` | MDB (Jet 4.0) | 8 tabelas → `\\redecamara\...\Sagra Base - Papelaria Atual.mdb` (inclui as 3 tabelas) + AntigaCore |

- Cada front-end tem ~33–34 formulários e 16–17 módulos VBA.
- O front-end em `.accdb` mostra que o Access dos usuários já é 2010 ou superior (há também
  `SAGRA 2 64bits ... .accdb` no share), ou seja, **Data Macros são suportadas pelos clientes**.
- A API/sync em DEV já usam as cópias locais (`config/config.development.json` aponta para
  `c:\_sagra\Sagra Base - ... .mdb`).

> ⚠️ **Atenção antes de qualquer teste:** as cópias dos **front-ends** em `C:\_SAGRA` continuam
> vinculadas aos bancos **de produção** no share (`\\redecamara\dfsdata\...`). Abrir esses
> front-ends e gravar algo altera a produção. Antes de testar, revincular todas as tabelas para
> `C:\_SAGRA\Sagra Base - ... .mdb` (Gerenciador de Tabelas Vinculadas) e conferir que nenhum
> vínculo aponta para `\\redecamara` ou `I:\`.

### 2.6 O que isso muda na leitura do problema

1. **Cada consulta isolada é barata** (dezenas de ms). A carga vem da **frequência**: por ciclo
   são ~4 consultas aos MDBs (~0,1–0,2 s de MDB), repetidas a cada 0,2 s; e a reconciliação
   gasta ~0,3–0,7 s só **abrindo conexões** a cada 5 s, mais ~0,4–0,8 s de `SELECT *`.
   Ou seja, o MDB fica ocupado com o sync praticamente o tempo todo.
2. **O maior risco são as gravações, não as leituras.** O `UPDATE ... WHERE NroProtocoloLink = ?
   AND AnoProtocoloLink = ?` do `UltimoStatus` não tem índice (varre a tabela, 6–8× mais lento
   que a busca por PK), abre conexão nova e, pelo diagnóstico, quase sempre regrava o mesmo valor.
3. **A janela por `Data` não detecta tudo.** `Data` é digitada pelo usuário: lançamentos
   retroativos (> 15 dias) nunca são vistos, e lançamentos com data futura ficam em todas as
   janelas. Isso reforça a necessidade de uma varredura completa periódica — que custa só
   0,2–3 s — e, no médio prazo, de uma captura de mudanças real (2.2/2.3 da Fase 2).

---

## 3. Problemas encontrados (do maior impacto para o menor)

1. **Polling sem detecção de mudança.** O MDB não tem nenhuma marca de "alterado em"; a única
   forma de saber o que mudou é reler tudo e comparar, em frequência muito alta.
2. **Gravações desnecessárias no MDB** (o ponto mais perigoso para a estabilidade):
   - cada OS tocada recalcula o `UltimoStatus` e faz `UPDATE` em **todos os andamentos da OS**
     no Access, mesmo quando já está correto (Fase 0: 100% das OS já estão corretas);
   - isso ocorre **duas vezes por ciclo**: dentro do laço de inserção/alteração e de novo em
     `_heal_os_batch(touched_os)`;
   - cada gravação abre uma **conexão ODBC nova** (`push_os_ultimo_status_to_mdb` →
     `_execute_mdb_transaction`), e o `UPDATE` por `(Nro, Ano)` não tem índice;
   - gravações e abertura/fechamento de conexão (com atualização do `.ldb`) são o que costuma
     gerar os erros -1812/HY001 e risco de corrupção, ainda mais com ~24 máquinas no arquivo.
3. **Reconciliação pesada.** Conexão nova a cada 5 s e leitura de tabelas inteiras com
   `SELECT *`, quando só as colunas da allowlist interessam.
4. **CPU do Python.** As comparações usam buscas lineares dentro de laços
   (`next(a for a in mysql_data if ...)`, varredura de `mdb_os_data` por código), o que cresce
   ao quadrado com o volume (~3,5 mil linhas na janela), e recalculam SHA-256 de todas as linhas
   em todo ciclo.
5. **Consultas extras no MySQL em todo ciclo:** `cache_andamentos_mdb` inteiro, `deleted_os`,
   `sync_os_pending_delete`, `sync_policy`, `cache_os_mdb`, um `GROUP BY` de varredura de
   `UltimoStatus` e, a cada 10 ciclos, uma formatação que relê 30 dias de `tabandamento`.
6. **Brechas de integridade:**
   - andamento lançado no Access com **data anterior a 15 dias**, ou edição de andamento antigo,
     **nunca é sincronizado** (fica fora da janela);
   - não existe varredura completa periódica como rede de segurança.
7. **Arquivo OS Atual inchado** (103 MB para dados que ocupavam 70 MB em junho): mais páginas
   para ler pela rede e maior risco de corrupção.

---

## 4. Plano em fases

### Fase 0 — Diagnóstico ✅ concluída

Ver seção 2. Scripts usados (somente leitura) ficam fora do repositório; o essencial:

```python
import pyodbc
base = r"\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2"
for nome in ("Sagra Base - OS Atual.mdb", "Sagra Base - Papelaria Atual.mdb"):
    c = pyodbc.connect(f"DRIVER={{Microsoft Access Driver (*.mdb, *.accdb)}};DBQ={base}\\{nome};ReadOnly=1")
    cur = c.cursor()
    dup = cur.execute("SELECT CodStatus, COUNT(*) FROM tabAndamento GROUP BY CodStatus HAVING COUNT(*) > 1").fetchall()
    print(nome, "CodStatus duplicados:", len(dup))
    c.close()
```

Os índices foram lidos via DAO (`DAO.DBEngine.120`, `OpenDatabase(caminho, False, True)`),
porque o `cursor.statistics()` do ODBC não lê os metadados de `tabProtocolos`.

Pendente (opcional): ler o heartbeat do serviço no servidor para saber quantos ciclos por
segundo ele faz hoje e quanto dura cada ciclo.

### Fase 1 — Só código, sem mexer nos MDBs (maior ganho, menor risco)

Ordem revisada com base na Fase 0 (primeiro o que reduz **gravações**, depois **frequência**):

1. **`UltimoStatus` no MDB só quando diverge.** O `read_mdb` já traz a coluna, então dá para
   comparar em memória antes de gravar. Uma vez por OS por ciclo (sem a repetição em
   `_heal_os_batch`), reaproveitando a conexão do sync. Pelo diagnóstico, elimina quase todas
   as gravações que o sync faz hoje no Access.
2. **Conexões persistentes** para o MDB no sync e na reconciliação (recicladas a cada ~15 min,
   como já acontece com o ciclo principal). Elimina ~0,3–0,7 s de abertura de conexão a cada 5 s
   e a atualização constante do `.ldb`.
3. **Leitura em camadas** — inserção, alteração e exclusão continuam idênticas; só a frequência
   varia por faixa de datas:
   - **Quente** (últimos 1–2 dias): a cada 1–2 s. Cobre quase toda a atividade real
     (~100 linhas, ~0,02 s por MDB).
   - **Morna** (15 dias, a janela atual): a cada 30–60 s, incluindo a detecção de exclusões.
   - **Completa** (tabela inteira): a cada 15–60 min (custa 0,2–3 s). Fecha a brecha dos
     lançamentos retroativos e das edições antigas.
4. **Reconciliação mais leve:**
   - lê só as colunas da allowlist, a cada 15–30 s, e só das OS com atividade recente;
   - passada completa a cada hora;
   - a regra de "3 ciclos estáveis" continua igual.
5. **Dicionários por `CodStatus`** no lugar das buscas lineares; hash calculado uma vez por
   linha. A lógica de decisão não muda.
6. **Menos consultas extras no MySQL:** políticas e tombstones em cache por 30 s; varredura de
   `UltimoStatus` a cada 60 s; formatação de Observação/Ponto só nas linhas gravadas pelo sync.
7. **Monitor** a cada 60 s, ou usando o heartbeat do sync em vez de consultar o MDB.
8. **Parâmetros configuráveis por variável de ambiente** (intervalo e janelas), com os padrões
   atuais preservados — rollback sem deploy.

Estimativa: queda de mais de 90% no tempo em que o MDB fica ocupado com o sync, gravações no
Access só quando há mudança real, latência de 1–2 s para andamentos recentes e no máximo
15–60 min para lançamentos retroativos (hoje: nunca).

### Fase 2 — Adaptações nos bancos MDB

#### 2.1 Índices em `tabAndamento` (baixo risco, não afetam formulários)

- índice em `Data` (acelera as janelas quente e morna);
- índice composto em `(NroProtocoloLink, AnoProtocoloLink)` (acelera e reduz o tempo de bloqueio
  do `UPDATE` de `UltimoStatus` e das telas do Access que listam andamentos de uma OS).
- Não é necessário mexer em chaves: `CodStatus`, `tabProtocolos` e `tabDetalhesServico` já têm
  chave primária.
- Como fazer: fora do horário, sem usuários e com backup antes; pelo modo Design do Access ou por
  DDL, por exemplo:
  `CREATE INDEX idxData ON tabAndamento (Data)` e
  `CREATE INDEX idxOS ON tabAndamento (NroProtocoloLink, AnoProtocoloLink)`.
- Ganho esperado moderado nas leituras (já são rápidas); o ganho principal é nas gravações por OS.

#### 2.2 Compactar e Reparar (prioridade subiu)

- OS Atual cresceu de 70 MB para 103 MB com só 16% mais dados. Compactar agora, com backup antes
  (`BackupMdb.py` já existe), e depois agendar semanalmente numa janela sem usuários.
- Pode ser feito junto com a criação dos índices (mesma janela de manutenção).

#### 2.3 Coluna `DataAlteracao` (Data/Hora, padrão `=Now()`, indexada) nas 3 tabelas

- A inserção fica marcada automaticamente pelo valor padrão.
- O `.mdb` (Jet 4) **não tem triggers**; a edição precisa ser marcada:
  - no front-end: `Me!DataAlteracao = Now()` no `BeforeUpdate` de cada formulário que edita
    essas tabelas (e nas consultas de atualização em VBA);
  - na API: o `mdb_writer` também grava a coluna.
- O sync passa a ler só `WHERE DataAlteracao >= último_visto - margem`: leituras mínimas, a cada
  1 s, cobrindo andamentos antigos e Protocolos/Detalhes.
- Limitações: `Now()` usa o relógio **do PC de cada usuário** (exige margem de sobreposição de
  alguns minutos); não captura exclusões; a varredura completa continua como rede de segurança.

#### 2.4 Tabela de fila `tabSyncFila` (Id AutoNumeração, Tabela, Chave, Operação, DataHora)

- Tabela pequena que registra *o que mudou e onde*; o sync lê `WHERE Id > último_id` (busca pela
  chave primária, ~0,003 s), guarda no MySQL o último Id processado e lê só as linhas alteradas.
- Vantagens: captura exclusões e não depende de relógio nem do campo `Data` digitado.
- Quem grava na fila define a confiabilidade: o motor do Access via Data Macros (2.5) ou uma Sub
  VBA chamada pelos front-ends (2.6). As duas usam a mesma tabela e o mesmo relé no sync.

#### 2.5 Fila de eventos no motor do Access (back-end `.accdb` com Data Macros) — **recomendada**

Objetivo (proposta do usuário): o sync deixa de consultar as tabelas do MDB o tempo todo e passa
a olhar só uma **tabela de eventos** pequena; quando aparece um evento, ele lê **apenas a linha
alterada** no banco Access, pela chave primária.

##### Por que um `.accdb` auxiliar só com tabelas vinculadas **não funciona**

- Data Macros ficam gravadas **na definição da tabela, dentro do arquivo onde a tabela existe**.
  O Access não permite criar Data Macros em tabela vinculada.
- Quem grava é o front-end de cada usuário, direto no `.mdb` do share. Essas gravações **nunca
  passam** pelo `.accdb` auxiliar, então ele não teria como perceber a mudança — teria de
  consultar o `.mdb` periodicamente, o que só mudaria o polling de lugar.
- Data Macros também não gravam em tabelas vinculadas nem em outro arquivo, e não chamam VBA nem
  ODBC: elas **não conseguem enviar nada direto para o MySQL**.

Conclusão: a detecção precisa acontecer **no arquivo onde os dados estão gravados**. Daí a
proposta abaixo.

##### Arquitetura proposta

```
 Usuários (front-end Access)          Web (mdb_writer)
            │  grava                          │ grava
            ▼                                 ▼
 ┌────────────────────────────────────────────────────────────┐
 │  Sagra Base - OS Atual.accdb   (back-end convertido)        │
 │   tabAndamento / tabProtocolos / tabDetalhesServico          │
 │      └─ Data Macros After Insert / After Update / After Delete│
 │             └─ CreateRecord em tabSyncFila (mesmo arquivo,   │
 │                 mesma transação)                              │
 └────────────────────────────────────────────────────────────┘
            │  1 consulta/s:  SELECT ... FROM tabSyncFila WHERE Id > ?   (busca pela PK)
            ▼
 Sync (relé)  ──► MySQL: tabela sync_mdb_eventos (fila monitorada pelo sync)
            │
            └─ para cada evento: lê SÓ a linha alterada no Access pela PK
               e aplica as MESMAS regras de hoje (tombstones, baseline,
               trava de exclusões, 3 confirmações estáveis, NULL guard…)
```

1. **Converter o back-end inteiro** `Sagra Base - OS Atual.mdb` → `.accdb` (e o da Papelaria),
   em vez de separar só as 3 tabelas. Separar quebraria as relações com integridade imposta que
   essas tabelas têm com `tabSetor`, `tabSituacao`, `tabCategorias`, `tabMaquinas` etc.
   (relações não atravessam arquivos).
2. **Criar `tabSyncFila`** no mesmo `.accdb`:

   | Campo | Tipo | Observação |
   |---|---|---|
   | `Id` | AutoNumeração (PK) | ordem de chegada |
   | `Tabela` | Texto 30 | `tabAndamento`, `tabProtocolos`, `tabDetalhesServico` |
   | `Operacao` | Texto 1 | `I`, `U`, `D` |
   | `Chave` | Texto 30 | `CodStatus` ou `Nro/Ano` |
   | `ChaveAnterior` | Texto 30 | preenchido quando a chave muda (U) ou na exclusão (D) |
   | `DataHora` | Data/Hora, padrão `Now()` | só informativo (relógio do cliente) |

3. **Data Macros** em cada uma das 3 tabelas (Design da tabela → Criar Macros de Dados):
   - *Após Inserção*: `CriarRegistro em tabSyncFila` com `Tabela`, `Operacao="I"`,
     `Chave=[CodStatus]` (ou `[NroProtocolo] & "/" & [AnoProtocolo]`).
   - *Após Atualização*: idem com `"U"` e `ChaveAnterior=[Antigo].[CodStatus]`. Opcional: usar
     `Atualizado("Campo")` para não gerar evento quando só `UltimoStatus` mudou (o próprio sync
     grava esse campo).
   - *Após Exclusão*: `"D"`, `Chave=[Antigo].[CodStatus]`.
   - O evento é gravado pelo motor do banco na mesma operação: vale para formulário, consulta de
     atualização, VBA, edição direta na folha de dados e — a confirmar no teste — gravações via
     ODBC/pyodbc.
4. **Relé no sync** (mesmo processo do serviço, sem nada instalado nos PCs):
   - a cada ~1 s: `SELECT * FROM tabSyncFila WHERE Id > ? ORDER BY Id` (busca pela PK, custo
     medido de ~0,003 s);
   - copia os eventos para a tabela MySQL `sync_mdb_eventos` (chave única `arquivo + Id`, logo
     repetir uma cópia não duplica nada) e guarda o último `Id` lido em uma tabela de controle;
   - o processamento consome `sync_mdb_eventos`, lê a linha atual no Access pela chave e aplica as
     regras atuais. Para exclusões, confirma a ausência pela PK antes de seguir o fluxo de
     tombstone/trava de segurança.
   - Uma vez por noite, o sync apaga da `tabSyncFila` os eventos já processados há mais de 7 dias.
5. **Por que o envio ao MySQL não é feito pelos próprios PCs**: exigiria driver MySQL ODBC e
   credenciais do banco em cada cliente (~24 máquinas), deixaria o formulário lento ou com erro
   quando o MySQL estivesse fora, e a gravação no Access e no MySQL não ficaria na mesma
   transação. O relé no servidor mantém um único ponto de acesso, com retentativa.

##### Cuidados de integridade

- **Lacunas de AutoNumeração com usuários simultâneos**: o usuário A recebe `Id 101`, o B recebe
  `102` e confirma primeiro; se o relé ler 102 e avançar o cursor, o 101 confirmado depois seria
  pulado. Mitigação: reler sempre os últimos ~200 Ids / 2 minutos antes do cursor e descartar o
  que já existe em `sync_mdb_eventos` (chave única).
- **Eco das gravações do sync/web**: quando o sync ou o `mdb_writer` grava no Access, também nasce
  um evento. Ao processá-lo, a linha estará igual ao MySQL/baseline e será ignorada (regra atual
  de "iguais → nada a fazer"). Opcional: filtrar `UltimoStatus` com `Atualizado()`.
- **Rede de segurança**: a varredura completa (Fase 1, item 3) continua, em frequência baixa
  (a cada 1 h e de madrugada), para cobrir eventos perdidos (restauração de backup, fila apagada,
  macro desativada, falha no relé).
- **Compactar e Reparar** preserva as Data Macros, mas o teste deve confirmar.

##### Compatibilidade e impacto

- Clientes: Access 2010 ou superior (já é o caso, pelo front-end `.accdb`). Access 2007 abriria as
  tabelas com macros só para leitura.
- Front-ends: revincular as tabelas para o novo arquivo `.accdb`. O front-end `.mdb` (Jet 4.0)
  aberto no Access 2010+ também pode vincular a `.accdb`, mas isso deve ser confirmado no teste;
  o caminho mais seguro é distribuir o front-end `.accdb`.
- Sistema web: trocar os caminhos em `config/config.json` (e os padrões em
  `app/backend/config_manager.py`, linhas 52–55), além de `BackupMdb.py` (caminhos fixos). O driver
  ODBC já usado (`Microsoft Access Driver (*.mdb, *.accdb)`) abre `.accdb` sem mudança de código.
  O arquivo de bloqueio passa de `.ldb` para `.laccdb` (o monitor só cita `.ldb` em mensagem).
- Outros consumidores dos arquivos (relatórios, Power BI, planilhas) precisam ser levantados antes
  da troca.

##### Resultado esperado

| | Hoje | Com a fila de eventos |
|---|---|---|
| Consultas do sync ao MDB | 4 consultas completas por ciclo (~0,2 s) + `SELECT *` a cada 5 s | 1 consulta mínima por segundo + 1 leitura por PK por linha alterada |
| Latência MDB → MySQL | 1 ciclo para andamentos de até 15 dias; ≥15 s para Protocolos/Detalhes; **nunca** para retroativos | ~1–2 s para qualquer alteração (Protocolos/Detalhes ainda respeitam as 3 confirmações estáveis) |
| Exclusões | comparação de conjuntos a cada ciclo | evento explícito `D`, confirmado pela PK |

#### 2.6 Alternativa: Sub VBA nos clientes, chamada nos pontos que salvam (sem converter o `.mdb`)

Ideia: uma Sub pública nos front-ends, chamada em cada ponto que grava nas 3 tabelas, que
informa **o que mudou e onde** (tabela, operação, chave). Não envia os dados: o sync continua
lendo a linha verdadeira no Access pela chave e aplicando as mesmas regras.

##### Três formas de o cliente "avisar"

| Variante | Como funciona | Avaliação |
|---|---|---|
| **A. Cliente grava direto no MySQL** (ADO/ODBC) | Sub abre conexão MySQL e insere em `sync_mdb_eventos` | ❌ Exige driver MySQL ODBC e senha do banco em ~24 PCs; porta 3306 aberta para os clientes; formulário trava ou dá erro quando o MySQL está fora; evento perdido se falhar |
| **B. Cliente chama a API do SAGRA** (HTTP) | Sub faz `POST` com `MSXML2.ServerXMLHTTP` (já vem no Windows, nada a instalar) para um endpoint novo | ⚠️ Sem senha do banco nos PCs e com validação na API, mas se a API estiver fora o evento se perde |
| **C. Cliente grava na fila do próprio back-end + aviso HTTP opcional** | Sub insere em `tabSyncFila` (tabela vinculada no `.mdb`) e, opcionalmente, faz um `POST` "acorde" para a API | ✅ **Recomendada**: a fila no Access é durável (o sync lê pela PK, ~0,003 s); o aviso HTTP só faz o sync olhar a fila na hora; se o aviso falhar, o sync vê o evento no próximo segundo |

Na variante C o fluxo do sync é o mesmo da 2.5 (relé `tabSyncFila` → `sync_mdb_eventos` → leitura
pela PK → regras atuais). O endpoint de aviso não recebe dados, só "há novidade em OS Atual";
fica restrito à rede interna pelo `security/api_auth.py`/nginx.

##### Esboço da Sub (a validar na POC)

```vba
' Módulo comum, igual nos front-ends OS e Papelaria
Public Sub SagraRegistrarAlteracao(ByVal tabela As String, ByVal operacao As String, ByVal chave As String)
    On Error GoTo Falha
    CurrentDb.Execute "INSERT INTO tabSyncFila (Tabela, Operacao, Chave, Origem) VALUES ('" & _
        tabela & "','" & operacao & "','" & Replace(chave, "'", "''") & "','" & _
        Environ$("COMPUTERNAME") & "')", dbFailOnError
    SagraAvisarApi        ' opcional: timeout curto, nunca bloqueia o usuário
    Exit Sub
Falha:
    ' Nunca interrompe o usuário; a varredura periódica do sync cobre a falha
End Sub
```

Pontos de chamada:

- formulários: `Form_AfterInsert` (`"I"`), `Form_AfterUpdate` (`"U"`) e, para exclusões, guardar a
  chave em `Form_Delete` e registrar em `Form_AfterDelConfirm` quando `Status = acDeleteOK`
  (`"D"`);
- módulos: logo após cada `CurrentDb.Execute`/`DoCmd.RunSQL` de `INSERT`/`UPDATE`/`DELETE` nessas
  tabelas, e após `rs.Update`/`rs.Delete` em recordsets;
- lançamentos que alteram várias linhas (ex.: troca de `UltimoStatus` da OS): um evento por OS
  basta (`Tabela="tabAndamento"`, `Chave="Nro/Ano"`, `Operacao="O"`), e o sync relê a OS inteira.

##### Comparação com as Data Macros (2.5)

| | Data Macros (2.5) | Sub VBA nos clientes (2.6-C) |
|---|---|---|
| Precisa converter o back-end | Sim (`.accdb`) | **Não** (continua `.mdb`) |
| Cobertura | Toda gravação que passa pelo motor (formulário, consulta, folha de dados, VBA, possivelmente ODBC) | Só onde a Sub for chamada; edição direta na folha de dados ou ferramentas externas não geram evento |
| Mesma transação que o dado | Sim | Não (é uma gravação logo depois; se o Access cair entre as duas, o evento se perde) |
| Manutenção | Uma vez, no back-end | Em cada front-end (OS `.accdb`, OS `.mdb`, Papelaria `.mdb`), a cada nova versão dos clientes |
| Esforço inicial | Conversão + 9 macros | Revisar ~34 formulários e ~17 módulos por front-end |
| Rede de segurança necessária | Varredura completa a cada 1 h | Varredura completa a cada 5–15 min |

Os dois caminhos são compatíveis: dá para começar pela 2.6-C (sem mexer no formato dos bancos) e
migrar para a 2.5 depois, mantendo a mesma `tabSyncFila` e o mesmo relé no sync. Um evento
duplicado ou "falso" (gravado sem a linha ter mudado) é inofensivo: o sync lê a linha, vê que está
igual ao MySQL e não faz nada.

##### Teste da 2.6 em `C:\_SAGRA`

Mesmo isolamento da 2.5.1 (front-ends revinculados para as cópias locais). Criar `tabSyncFila` na
cópia do `.mdb`, colocar a Sub em um front-end de teste, cobrir primeiro o formulário de lançamento
de andamento e conferir: evento para cada inserção/alteração/exclusão, nenhum atraso perceptível no
formulário, comportamento com a API desligada (o usuário não pode ser afetado).

#### 2.5.1 Roteiro de teste (POC) nas cópias de `C:\_SAGRA`

1. **Isolar**: revincular as cópias dos front-ends para `C:\_SAGRA\...` e conferir que nenhum
   vínculo aponta para `\\redecamara` ou `I:\` (ver alerta na seção 2.5). Manter a API/sync de DEV
   apontando para `C:\_SAGRA`.
2. Fazer uma cópia de segurança de `Sagra Base - OS Atual.mdb` e convertê-la com
   *Arquivo → Salvar Como → Banco de Dados do Access (.accdb)*.
3. Criar `tabSyncFila` e as Data Macros nas 3 tabelas.
4. Revincular um front-end de teste ao novo `.accdb`.
5. Testar e anotar:
   - inserção, alteração e exclusão pelos formulários (andamento, OS, detalhes) → evento aparece;
   - consulta de atualização/VBA dos módulos → evento aparece;
   - gravação via pyodbc (simulando o `mdb_writer`) → **confirmar se gera evento**;
   - dois front-ends gravando ao mesmo tempo → Ids e ausência de perda;
   - tempo de resposta dos formulários com as macros;
   - Compactar e Reparar → macros continuam;
   - front-end `.mdb` vinculado ao `.accdb` → abre e grava?
6. Rodar o sync de DEV com um protótipo do relé (somente depois de aprovado o código da Fase 1).
7. Repetir para a Papelaria.

Critério para ir à produção: todos os itens do passo 5 aprovados, levantamento dos consumidores
dos arquivos concluído e janela de manutenção definida (a conversão exige todos os usuários fora).

#### 2.7 Manutenção e boas práticas

- Cada usuário com cópia **local** do front-end.
- Verificar com a infraestrutura a configuração de oplocks/leasing do SMB no share (causa
  conhecida de corrupção em Access).
- Conferir manualmente os 2 andamentos com data futura (OS Atual) e os 33 protocolos sem
  detalhes (Papelaria).

### Fase 3 — Isolamento

Um único processo "gateway de MDB" concentrando todo acesso aos MDBs (sync, dual-write da API e
monitor), com uma conexão por arquivo e gravações serializadas. Reduz a disputa pelo `.ldb` e
impede que uma falha nativa do pyodbc derrube a API.

---

## 5. Regras que ficam intactas

- Tombstones (`deleted_andamentos`, `deleted_os`).
- Trava de segurança para mais de 5 exclusões de uma vez.
- Regra de conflito por baseline (vence quem mudou; em empate, o MDB — `SYNC_CONFLICT_WINNER`).
- 3 ciclos estáveis e guarda contra NULL nas tabelas relacionadas.
- Período de espera e alerta de queda de volume antes de excluir uma OS.
- Filtro de ano ≥ 2024 e divisão OS < 5000 / Papelaria.

A diferença é só a frequência por faixa de datas e a eliminação de gravações redundantes.

---

## 6. Decisões pendentes

1. ~~Diagnóstico da Fase 0~~ — concluído (seção 2).
2. **Quem grava a fila de eventos:** converter os back-ends para `.accdb` e usar Data Macros (2.5)
   ou manter `.mdb` e chamar a Sub VBA nos front-ends (2.6-C) — decidir depois das POCs em
   `C:\_SAGRA`.
3. **Versão do Access** em todos os PCs: confirmar que nenhum usa Access 2007 ou anterior.
4. **Consumidores dos arquivos**: levantar relatórios, planilhas ou Power BI que abrem os `.mdb`
   "Atual" diretamente.
5. **Latência aceitável** para exclusões e lançamentos retroativos enquanto a fila não existir
   (sugestão: exclusões até 60 s; retroativos até 15 min; andamentos recentes em 1–2 s).
6. **Janela de manutenção** sem usuários para compactar, criar os 2 índices e, depois, converter.

**Ordem recomendada (revisada):**

1. Fase 1 (itens 1 e 2 primeiro) — reduz carga e gravações já, sem tocar nos arquivos Access.
2. Compactação + índices da 2.1/2.2 na mesma janela de manutenção.
3. POC em `C:\_SAGRA` da fila de eventos: Data Macros (2.5.1) e/ou Sub VBA nos clientes (2.6).
4. Em produção, um dos dois caminhos (ou a 2.6-C primeiro e a 2.5 depois), sempre com a mesma
   `tabSyncFila`, o mesmo relé no sync e a varredura completa como rede de segurança.
   Não recomendado: clientes gravando direto no MySQL (2.6-A).

## Referências no código

- `sync_andamentos_service.py` — `perform_sync`, `_reconcile_related_tables`,
  `_heal_os_batch`, `_heal_broken_ultimo_flags`, `update_cache`
- `sync_andamentos_v2_Old.py` — `Config.load` (intervalo 0,2 s e janela 15 dias fixos),
  `ensure_mysql_ultimo_status_from_mdb`, `insert_mysql`
- `sync_os_deletes.py` — `OsDeleteManager.run_phase`, `read_mdb_os_keys`
- `monitor_sync_andamentos_service.py` — `MONITOR_SYNC_POLL_SECONDS`
- `app/backend/routers/mdb_writer.py` — `push_os_ultimo_status_to_mdb`,
  `_execute_mdb_transaction`, `_fix_ultimo_status_mdb`
- `docs/RUNBOOK_SYNC_ANDAMENTOS_SERVICO.md`, `RELATORIO_AUDITORIA_BANCOS_SAGRA_ATUAL.md`
