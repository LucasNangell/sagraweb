# Plano — Otimização da sincronia MDB ↔ MySQL

**Data:** 2026-11-30 (rev. 4: abordagem escolhida — os clientes `.mdb` registram as alterações
numa tabela de eventos no MySQL, e triggers do MySQL cobrem o sentido inverso; ver seção 5.
Data Macros/`.accdb` descartadas)
**Status:** proposta para análise (nenhuma alteração de código ou de banco foi feita)

> **Rev. 5 (2026-11-30):** o detalhamento da sincronia orientada a eventos — consumidor de
> `sync_eventos`, triggers no MySQL, decisão em 3 vias, rede de segurança e implantação em etapas
> com modo sombra — está em [`PLANO_SYNC_ORIENTADO_A_EVENTOS.md`](PLANO_SYNC_ORIENTADO_A_EVENTOS.md).
> Ele substitui as seções 5.4–5.8 e a ordem recomendada da seção 7 deste documento.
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
  `SAGRA 2 64bits ... .accdb` no share). Mesmo assim, os clientes não podem ser convertidos para
  `.accdb` (o teste de conversão não funcionou corretamente), o que descarta as Data Macros.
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
- **Substituída** pela tabela `sync_eventos` no MySQL (seção 5): a fila fica fora do arquivo
  Access, então o sync não precisa abrir o MDB só para saber se algo mudou.

#### 2.5 Data Macros em back-end `.accdb` — **descartada** (decisão de 2026-11-30)

- Um `.accdb` auxiliar só com tabelas vinculadas não detecta nada: o Access não permite Data
  Macros em tabela vinculada, e as gravações dos usuários vão direto para o `.mdb`, sem passar
  pelo auxiliar. Data Macros também não chamam ODBC/VBA, então não enviariam nada ao MySQL.
- Para funcionar, seria preciso converter os back-ends (e, na prática, os clientes) para `.accdb`.
  Os clientes não podem ser convertidos: o teste de conversão de um cliente não funcionou
  corretamente.

#### 2.6 Fila de eventos gravada pelos clientes `.mdb` no MySQL — **escolhida**

Ver a seção 5, que detalha a abordagem escolhida.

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

## 5. Abordagem escolhida — clientes `.mdb` registram as alterações no MySQL (decisão de 2026-11-30)

### 5.1 Ideia

Os clientes continuam `.mdb`. Em cada ponto do cliente que salva nas tabelas sincronizadas, uma
**subrotina VBA** registra *o que mudou, em qual tabela, qual chave e quando* numa tabela do
MySQL. O sincronizador deixa de varrer os MDBs: ele olha essa tabela e, para cada evento, lê
**apenas a linha indicada** no MDB e replica no MySQL. No sentido contrário, **triggers do MySQL**
registram as alterações feitas pela web na mesma tabela, e o sincronizador replica no MDB.
Com o horário de cada evento, dá para decidir qual alteração foi a última quando os dois lados
mexerem na mesma linha.

```
 Cliente Access (.mdb)                               Sistema web
   │ salva no MDB (como hoje)                          │ grava no MySQL (como hoje)
   │ + Sub SagraRegistrarAlteracao                     │
   ▼                                                   ▼
 fila local no front-end ──envio──►  MySQL: sync_eventos  ◄── TRIGGERs em tabandamento /
 (se o envio falhar,                 (tabela, chave, operação,   tabprotocolos / tabdetalhesservico
  reenvia depois)                     campos, horário, origem)
                                             │
                                             ▼  consulta a cada 0,5–1 s (só MySQL, pela PK/índice)
                                      Sincronizador
                                        ├─ evento do cliente → lê a linha no MDB pela PK → grava no MySQL
                                        └─ evento do trigger → lê a linha no MySQL → grava no MDB
                                        (mesmas regras de hoje: tombstones, trava de exclusões,
                                         NULL guard, 3 confirmações para Protocolos/Detalhes)
```

Resultado: o MDB só é lido quando **de fato** houve alteração, e só a linha alterada (busca por
PK: ~0,003 s medido). A varredura periódica continua só como rede de segurança, em frequência
baixa.

### 5.2 Tabela de eventos no MySQL (`sync_eventos`)

| Coluna | Tipo | Uso |
|---|---|---|
| `id` | `BIGINT AUTO_INCREMENT` PK | ordem de chegada |
| `guid` | `CHAR(36)` **UNIQUE** | gerado pelo cliente; reenvio do mesmo evento não duplica |
| `origem` | `ENUM('cliente_mdb','mysql_trigger','web')` | quem gerou |
| `banco` | `ENUM('OS_Atual','Papelaria')` | qual MDB (o sync confere também por `Nro < 5000`) |
| `tabela` | `VARCHAR(40)` | `tabAndamento`, `tabProtocolos`, `tabDetalhesServico` |
| `operacao` | `CHAR(1)` | `I` inserção, `U` alteração, `D` exclusão, `O` "reler a OS inteira" |
| `chave` | `VARCHAR(40)` | `CodStatus` ou `Nro/Ano` |
| `chave_anterior` | `VARCHAR(40)` NULL | quando a chave muda ou na exclusão |
| `campos` | `TEXT` NULL | campos alterados (ex.: `SituacaoLink,Observaçao`) — opcional |
| `alterado_em_cliente` | `DATETIME(3)` NULL | relógio do PC (só informativo) |
| `recebido_em` | `DATETIME(6)` `DEFAULT CURRENT_TIMESTAMP(6)` | **relógio do servidor**: usado para ordenar e decidir conflitos |
| `rotina` | `VARCHAR(60)` NULL | rotina do client que gerou o evento |
| `maquina`, `usuario`, `versao_cliente` | `VARCHAR` | capturados no PC **no momento da alteração**: auditoria e controle de versão dos clientes |
| `ip_origem` | `VARCHAR(45)` NULL | IP que enviou o lote |
| `status` | `ENUM('pendente','processado','ignorado','erro')` | controle do consumo |
| `tentativas`, `processado_em`, `erro` | | retentativa e diagnóstico |

Índices: `(status, id)` para o consumo e `(tabela, chave, recebido_em)` para conflitos e auditoria.
Script SQL manual: `deploy/sql/create_sync_eventos.sql` (o projeto não tem migrador) — **criada
em DEV e PROD em 2026-11-30**; endpoint `POST /api/sync/eventos` na 0.138.0. Retenção sugerida: apagar
processados com mais de 90 dias, de madrugada — antes disso a tabela serve de **auditoria**
("quem alterou o quê e quando", inclusive no Access).

### 5.3 Subrotina nos clientes `.mdb`

Um módulo comum, igual nos front-ends OS e Papelaria, com três partes:

1. **Registrar**: grava o evento numa tabela **local do front-end** (`tabSyncPendenteLocal`,
   não vinculada) e tenta enviar na hora. Gravar local primeiro garante que nada se perde se a
   rede, a API ou o MySQL estiverem fora.
2. **Enviar pendentes**: envia o que está na fila local e apaga o que foi aceito (o `guid` evita
   duplicata). Chamado após cada registro, num `Form_Timer` do formulário principal (ex.: a cada
   60 s) e ao fechar o aplicativo.
3. **Campos alterados** (opcional): no `BeforeUpdate`, compara `OldValue` e `Value` dos controles
   vinculados e monta a lista de campos.

```vba
' Esboço — validar na POC. Usar parâmetros (QueryDef/ADODB.Command), nunca concatenar valores.
Public Sub SagraRegistrarAlteracao(ByVal banco As String, ByVal tabela As String, _
        ByVal operacao As String, ByVal chave As String, _
        Optional ByVal chaveAnterior As String = "", Optional ByVal campos As String = "")
    On Error GoTo Falha
    Dim qd As DAO.QueryDef
    Set qd = CurrentDb.CreateQueryDef("", _
        "PARAMETERS pG Text(36), pB Text(20), pT Text(40), pO Text(1), pC Text(40), pA Text(40), pF LongText, pD DateTime; " & _
        "INSERT INTO tabSyncPendenteLocal (Guid, Banco, Tabela, Operacao, Chave, ChaveAnterior, Campos, AlteradoEm) " & _
        "VALUES (pG, pB, pT, pO, pC, pA, pF, pD)")
    qd!pG = SagraNovoGuid(): qd!pB = banco: qd!pT = tabela: qd!pO = operacao
    qd!pC = chave: qd!pA = chaveAnterior: qd!pF = campos: qd!pD = Now()
    qd.Execute dbFailOnError
    SagraEnviarPendentes          ' timeout curto; nunca mostra erro ao usuário
    Exit Sub
Falha:
    ' Não interrompe o usuário: a varredura de segurança do sync cobre a falha.
End Sub
```

Pontos de chamada (a levantar nos ~34 formulários e ~17 módulos de cada front-end):

| Onde | Chamada |
|---|---|
| `Form_AfterInsert` | `"I"` com a chave do registro novo |
| `Form_BeforeUpdate` → `Form_AfterUpdate` | guardar os campos alterados; registrar `"U"` |
| `Form_Delete` → `Form_AfterDelConfirm` (`Status = acDeleteOK`) | guardar a chave antes; registrar `"D"` |
| `CurrentDb.Execute` / `DoCmd.RunSQL` / `rs.Update` / `rs.Delete` nos módulos | logo após a gravação, um evento por linha ou um `"O"` por OS (ex.: troca de `UltimoStatus`) |

#### Como o cliente envia ao MySQL — duas opções

| | **Opção 1 — via API do SAGRA (recomendada)** | Opção 2 — direto no MySQL |
|---|---|---|
| Como | `MSXML2.ServerXMLHTTP` (já existe no Windows) faz `POST` para um endpoint novo, que grava em `sync_eventos` | ADO + driver **MySQL Connector/ODBC** grava em `sync_eventos` |
| Instalação nos PCs | nada | driver MySQL ODBC em todos os PCs (~24) |
| Credenciais | token de cliente sem acesso ao banco; endpoint aceita só a rede interna (`security/api_auth.py`/nginx) | usuário e senha do MySQL dentro do VBA (legíveis por quem abrir o `.mdb`); mitigar com usuário que só tem `INSERT` em `sync_eventos` |
| Rede | usa a porta do nginx, que os PCs já acessam | porta 3306 do MySQL aberta para todos os PCs |
| Validação | a API valida tabela/operação/chave e limita a taxa | nenhuma além das permissões do usuário |
| Resultado no MySQL | idêntico (mesma tabela `sync_eventos`) | idêntico |

```vba
' Opção 1 (esboço): envio de um evento. 200/201 = aceito; 409 = guid já recebido (também ok).
Private Function SagraPostEvento(ByVal json As String) As Boolean
    On Error GoTo Falha
    Dim http As Object
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 1000, 1000, 2000, 2000
    http.Open "POST", SAGRA_URL_EVENTOS, False
    http.setRequestHeader "Content-Type", "application/json"
    http.setRequestHeader "X-Sagra-Cliente", SAGRA_TOKEN_CLIENTE
    http.send json
    SagraPostEvento = (http.Status = 200 Or http.Status = 201 Or http.Status = 409)
    Exit Function
Falha:
    SagraPostEvento = False
End Function
```

### 5.4 Triggers no MySQL (sentido web → MDB)

- `AFTER INSERT/UPDATE/DELETE` em `tabandamento`, `tabprotocolos` e `tabdetalhesservico`
  gravando em `sync_eventos` com `origem = 'mysql_trigger'`, a chave e, no `UPDATE`, a lista de
  colunas que mudaram (comparando `OLD` e `NEW`).
- **Sem eco**: a conexão do sincronizador faz `SET @sagra_origem = 'sync'` e o trigger não grava
  evento quando essa variável está definida. Assim, o que o sync copia do MDB para o MySQL não
  volta como evento.
- O trigger **não consegue chamar o sincronizador** (o MySQL não executa programas externos). Por
  isso o sync lê a tabela de eventos — é uma consulta indexada no MySQL a cada 0,5–1 s, de custo
  desprezível, e **não toca no MDB**. Não é preciso ficar consultando os bancos Access.
- Criar os triggers com o usuário administrador (com binlog ligado, o MySQL pode exigir
  privilégio extra ou `log_bin_trust_function_creators`).
- Hoje a web também grava no MDB pelo dual-write (`mdb_writer`). Com os triggers, o evento chega ao
  sync, que lê a linha no MDB, vê que já está igual e não faz nada. Mais adiante, o dual-write pode
  ser desligado e o sync passa a ser o **único processo que grava no MDB** (ganho de estabilidade
  da Fase 3).

### 5.5 Consumo pelo sincronizador

1. A cada 0,5–1 s: `SELECT ... FROM sync_eventos WHERE status = 'pendente' ORDER BY id LIMIT 500`
   (índice `(status, id)`). Consumir por `status`, e não por "último id lido", evita perder
   eventos que o MySQL confirma fora de ordem.
2. Agrupar por `(tabela, chave)`: vários eventos da mesma linha viram um só processamento.
3. Evento de `cliente_mdb` → ler a linha no MDB pela PK (ou a OS inteira para `O`) e aplicar as
   regras atuais de MDB → MySQL. Para `D`, confirmar pela PK que a linha sumiu do MDB e seguir o
   fluxo de tombstone e trava de segurança.
4. Evento de `mysql_trigger` → ler a linha no MySQL e aplicar as regras atuais de MySQL → MDB
   (substitui a comparação de conjuntos do "catch-up").
5. Marcar `processado`/`ignorado`; em erro, `tentativas + 1` com espera crescente; após N falhas,
   `erro` e alerta no monitor.
6. Protocolos/Detalhes mantêm a regra de 3 confirmações estáveis: o evento dispara a primeira
   leitura e o sync confirma mais duas vezes, com alguns segundos de intervalo.

### 5.6 Conflitos: qual alteração fica

| Situação para a mesma linha | Decisão |
|---|---|
| Só há evento de um lado | esse lado vence (igual à regra atual por baseline: "quem mudou vence") |
| Há evento dos dois lados ainda não processados | **vence o de `recebido_em` mais recente** (relógio do servidor); hoje o empate é sempre "MDB vence" |
| Eventos dos dois lados com campos diferentes (`campos` sem interseção) | opcional, futuro: aplicar os dois (mesclagem por campo) |
| Evento do cliente chegou atrasado (ficou na fila local, ex.: rede fora) | não usar o horário para vencer; volta à regra atual por baseline e registra conflito |

- O horário de referência é sempre o **do servidor** (`recebido_em`), porque os relógios dos ~24
  PCs não são confiáveis. `alterado_em_cliente` serve para identificar eventos atrasados
  (diferença grande entre os dois) e para auditoria.
- Essa é a única mudança de regra da abordagem, e só no caso de conflito real; fica atrás de uma
  política (`sync_policy`) para poder voltar ao "MDB vence".

### 5.7 Rede de segurança e cobertura

- Varredura da janela de 15 dias a cada 5–10 min e completa de madrugada (custos da seção 2.4),
  com as regras atuais.
- Toda diferença que a varredura encontrar **sem evento correspondente** é registrada com tabela,
  chave e campos: isso aponta exatamente qual formulário ou rotina do cliente ainda não chama a
  Sub. Com o tempo, a varredura passa a não encontrar nada.
- Clientes antigos (sem a Sub) continuam funcionando; suas alterações chegam pela varredura.
  `versao_cliente` mostra quem ainda não atualizou (usar o mecanismo de "Clients Version Update").

### 5.8 Implantação em etapas

1. **DEV (`C:\_SAGRA`)**: revincular os front-ends de teste às cópias locais (alerta do item 2.5 da seção 2);
   criar `sync_eventos` no MySQL de DEV, o endpoint e a Sub num cliente de teste, começando pelo
   formulário de lançamento de andamento. Testar inserção, alteração, exclusão, API desligada,
   dois clientes ao mesmo tempo e tempo de resposta do formulário.
2. **Inventário** dos pontos de gravação nos 3 front-ends (OS `.mdb`, OS `.accdb`, Papelaria
   `.mdb`) a partir das cópias: rodar `ExportarClienteSagra` (módulo
   `tools/access/ExportarClienteSagra.bas`) em cada cliente, que grava formulários, módulos,
   consultas e tabelas em `analise-clients-access/<cliente>/` (pasta fora do git). Na análise,
   procurar formulários vinculados às 3 tabelas, `Execute`/`RunSQL`, `.AddNew`/`.Edit`/`.Delete`
   e consultas de ação (acréscimo, atualização, exclusão).
   **Feito para o client OS `.mdb`:** 13 pontos, em `docs/INVENTARIO_PONTOS_SYNC_CLIENT_MDB.md`.
3. **Produção em modo sombra**: tabela, endpoint e consumidor só registram (não gravam); o sync
   atual continua igual; comparar por 1–2 semanas o que os eventos cobrem versus a varredura.
4. **Ativar o consumidor** e reduzir a varredura para rede de segurança (5–10 min / madrugada).
5. **Triggers MySQL → MDB** e, depois, desligar o dual-write da web (opcional, Fase 3).

### 5.9 O que continua valendo das outras fases

- Fase 1, itens 1 e 2 (`UltimoStatus` só quando diverge e conexões persistentes): continuam
  necessários e independem dos clientes.
- Índices em `Data` e `(NroProtocoloLink, AnoProtocoloLink)` e Compactar e Reparar (2.1/2.2):
  continuam úteis para a varredura de segurança e para os próprios formulários.
- A coluna `DataAlteracao` (2.3) deixa de ser necessária.

---

## 6. Regras que ficam intactas

- Tombstones (`deleted_andamentos`, `deleted_os`).
- Trava de segurança para mais de 5 exclusões de uma vez.
- Regra de conflito por baseline (vence quem mudou; em empate, o MDB — `SYNC_CONFLICT_WINNER`).
- 3 ciclos estáveis e guarda contra NULL nas tabelas relacionadas.
- Período de espera e alerta de queda de volume antes de excluir uma OS.
- Filtro de ano ≥ 2024 e divisão OS < 5000 / Papelaria.

A diferença é só a frequência por faixa de datas e a eliminação de gravações redundantes.

---

## 7. Decisões pendentes

1. ~~Diagnóstico da Fase 0~~ — concluído (seção 2).
2. ~~Quem grava a fila de eventos~~ — decidido: Sub VBA nos clientes `.mdb` gravando em
   `sync_eventos` no MySQL (seção 5). Data Macros/`.accdb` descartadas.
3. **Como o cliente envia:** via API do SAGRA (recomendado) ou direto no MySQL por ODBC (seção 5.3).
4. **Conflito real (os dois lados alteraram a mesma linha):** aceitar "vence o `recebido_em` mais
   recente" no lugar de "MDB sempre vence" (seção 5.6).
5. **Retenção** de `sync_eventos` (sugestão: 90 dias) e se ela serve também como auditoria.
6. **Consumidores dos arquivos**: levantar relatórios, planilhas ou Power BI que abrem os `.mdb`
   "Atual" diretamente.
7. **Janela de manutenção** sem usuários para compactar e criar os 2 índices.

**Ordem recomendada (rev. 4 — substituída pela rev. 5, ver `PLANO_SYNC_ORIENTADO_A_EVENTOS.md` seção 5):**

1. Fase 1 (itens 1 e 2 primeiro) — reduz carga e gravações já, sem tocar nos arquivos Access.
2. Compactação + índices da 2.1/2.2 na mesma janela de manutenção.
3. Inventário dos pontos de gravação dos clientes, exportando a estrutura com
   `tools/access/ExportarClienteSagra.bas` (seção 5.8, etapa 2).
4. POC em `C:\_SAGRA` (front-ends revinculados às cópias): `sync_eventos`, endpoint, Sub num
   formulário e consumidor.
5. Produção em modo sombra → consumidor ativo → varredura reduzida a rede de segurança.
6. Triggers MySQL → MDB e, depois, desligar o dual-write da web (Fase 3).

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
