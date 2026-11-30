# Plano — Otimização da sincronia MDB ↔ MySQL

**Data:** 2026-11-30 (rev. 2: resultado da Fase 0 incorporado)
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

### 2.5 O que isso muda na leitura do problema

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

- Os formulários gravam nela nos eventos `AfterInsert`, `AfterUpdate` e `AfterDelConfirm`.
- O sync lê `WHERE Id > último_id` (busca pela chave primária, ~0,003 s); o MySQL guarda o último
  Id processado; limpeza periódica.
- Vantagens: captura exclusões e não depende de relógio nem do campo `Data` digitado. É a melhor
  opção compatível com `.mdb`.

#### 2.5 Longo prazo — back-end em `.accdb` com Data Macros

- Macros After Insert/Update/Delete gravando na `tabSyncFila` capturam a mudança **no motor do
  banco**, independente de formulário ou consulta.
- Requisitos: Access 2010+ em todos os clientes; religar tabelas do front-end; atualizar caminhos
  no `config`; testar se o driver ACE dispara as macros também em gravações via pyodbc.
- Opção mais confiável, de maior esforço.

#### 2.6 Manutenção e boas práticas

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
2. **Front-end:** quem mantém o Access e se é possível alterar o VBA dos formulários (decide entre
   2.3/2.4 e 2.5).
3. **Versão do Access** nos PCs dos usuários.
4. **Latência aceitável** para exclusões e lançamentos retroativos (sugestão: exclusões até 60 s;
   retroativos até 15 min; andamentos recentes em 1–2 s).
5. **Janela de manutenção** sem usuários para compactar e criar os 2 índices.

**Ordem recomendada (revisada):** Fase 1 (itens 1 e 2 primeiro) → compactação + índices da 2.1/2.2
na mesma janela → 2.4 (fila). A Fase 1 sozinha já tira a maior parte da carga e das gravações no
MDB sem tocar nos arquivos Access.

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
