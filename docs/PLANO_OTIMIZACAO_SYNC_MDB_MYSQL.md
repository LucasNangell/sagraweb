# Plano — Otimização da sincronia MDB ↔ MySQL

**Data:** 2026-11-30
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

Volume de referência (relatório de auditoria de jun/2026): `tabAndamento` com ~74 mil linhas
(OS Atual) e ~51 mil (Papelaria); `tabProtocolos`/`tabDetalhesServico` com ~5,6 mil (OS) e
~4 mil (Papelaria). Arquivos de 70–90 MB num share DFS/SMB.

Resultado: o MDB recebe consultas completas várias vezes por segundo, 24 h por dia, mesmo quando
nada mudou.

---

## 2. Problemas encontrados (do maior impacto para o menor)

1. **Polling sem detecção de mudança.** O MDB não tem nenhuma marca de "alterado em"; a única
   forma de saber o que mudou é reler tudo e comparar.
2. **Provável falta de índices no MDB.** O relatório de auditoria mostra `CodStatus` anulável em
   `tabAndamento`, o que sugere ausência de chave primária. Se for o caso, cada
   `WHERE Data >= ?` e `WHERE CodStatus = ?` lê a tabela inteira pela rede. **Confirmar na Fase 0.**
3. **Gravações desnecessárias no MDB** (o ponto mais perigoso para a estabilidade):
   - cada OS tocada recalcula o `UltimoStatus` e faz `UPDATE` em **todos os andamentos da OS**
     no Access, mesmo quando já está correto;
   - isso ocorre **duas vezes por ciclo**: dentro do laço de inserção/alteração e de novo em
     `_heal_os_batch(touched_os)`;
   - cada gravação abre uma **conexão ODBC nova** (`push_os_ultimo_status_to_mdb` →
     `_execute_mdb_transaction`);
   - gravações e abertura/fechamento de conexão (com criação do `.ldb`) são o que costuma gerar
     os erros -1812/HY001 e risco de corrupção.
4. **Reconciliação pesada.** Conexão nova a cada 5 s e leitura de tabelas inteiras com
   `SELECT *`, quando só as colunas da allowlist interessam.
5. **CPU do Python.** As comparações usam buscas lineares dentro de laços
   (`next(a for a in mysql_data if ...)`, varredura de `mdb_os_data` por código), o que cresce
   ao quadrado com o volume, e recalculam SHA-256 de todas as linhas em todo ciclo.
6. **Consultas extras no MySQL em todo ciclo:** `cache_andamentos_mdb` inteiro, `deleted_os`,
   `sync_os_pending_delete`, `sync_policy`, `cache_os_mdb`, um `GROUP BY` de varredura de
   `UltimoStatus` e, a cada 10 ciclos, uma formatação que relê 30 dias de `tabandamento`.
7. **Brechas de integridade:**
   - andamento lançado no Access com **data anterior a 15 dias**, ou edição de andamento antigo,
     **nunca é sincronizado** (fica fora da janela);
   - não existe varredura completa periódica como rede de segurança.

---

## 3. Plano em fases

### Fase 0 — Diagnóstico (somente leitura, sem risco)

Rodar no servidor, com o Python do serviço, para listar índices existentes e duplicatas de
`CodStatus`:

```python
import pyodbc
base = r"\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2"
for nome in ("Sagra Base - OS Atual.mdb", "Sagra Base - Papelaria Atual.mdb"):
    c = pyodbc.connect(f"DRIVER={{Microsoft Access Driver (*.mdb, *.accdb)}};DBQ={base}\\{nome};ReadOnly=1")
    cur = c.cursor()
    print("=====", nome)
    for t in ("tabAndamento", "tabProtocolos", "tabDetalhesServico"):
        for s in cur.statistics(t):
            if s.index_name:
                print(t, s.index_name, s.column_name, "UNICO" if not s.non_unique else "")
    dup = cur.execute("SELECT CodStatus, COUNT(*) FROM tabAndamento GROUP BY CodStatus HAVING COUNT(*) > 1").fetchall()
    print("CodStatus duplicados:", len(dup), dup[:10])
    c.close()
```

Também anotar a duração real de um ciclo (estatísticas do heartbeat do serviço).

### Fase 1 — Só código, sem mexer nos MDBs (maior ganho, menor risco)

1. **Dicionários por `CodStatus`** no lugar das buscas lineares; hash calculado uma vez por
   linha. A lógica de decisão não muda.
2. **`UltimoStatus` no MDB só quando diverge.** O `read_mdb` já traz a coluna, então dá para
   comparar em memória antes de gravar. Uma vez por OS por ciclo, reaproveitando a conexão do
   sync. Elimina a maior parte das gravações no Access.
3. **Leitura em camadas** — inserção, alteração e exclusão continuam idênticas; só a frequência
   varia por faixa de datas:
   - **Quente** (últimos 1–2 dias): a cada 1–2 s. Cobre quase toda a atividade real.
   - **Morna** (15 dias, a janela atual): a cada 30–60 s, incluindo a detecção de exclusões.
   - **Completa** (≥ 2024): a cada hora ou de madrugada. Fecha a brecha do item 7.
4. **Reconciliação com conexão persistente** (reciclada periodicamente):
   - lê só as colunas da allowlist, a cada 15–30 s, e só das OS com atividade recente;
   - passada completa a cada hora;
   - a regra de "3 ciclos estáveis" continua igual.
5. **Menos consultas extras no MySQL:** políticas e tombstones em cache por 30 s; varredura de
   `UltimoStatus` a cada 60 s; formatação de Observação/Ponto só nas linhas gravadas pelo sync.
6. **Monitor** a cada 60 s, ou usando o heartbeat do sync em vez de consultar o MDB.
7. **Parâmetros configuráveis por variável de ambiente** (intervalo e janelas), com os padrões
   atuais preservados — rollback sem deploy.

Estimativa (a confirmar após a Fase 0): queda de mais de 90% nas leituras do MDB, gravações no
Access só quando há mudança real, latência igual ou menor que a atual para andamentos recentes.

### Fase 2 — Adaptações nos bancos MDB

#### 2.1 Índices (baixo risco, alto ganho, não afetam formulários)

- `tabAndamento`:
  - índice **único** em `CodStatus` (só depois de limpar as duplicatas da Fase 0);
  - índice em `Data`;
  - índice composto em `(NroProtocoloLink, AnoProtocoloLink)`.
- `tabProtocolos (NroProtocolo, AnoProtocolo)` e
  `tabDetalhesServico (NroProtocoloLinkDet, AnoProtocoloLinkDet)`: índice único, se ainda não
  forem chave primária.
- Como fazer: fora do horário, sem usuários e com backup antes; pelo modo Design do Access com o
  banco em modo exclusivo, ou por DDL (`CREATE UNIQUE INDEX ...`).
- Cuidado: com o índice único, uma duplicata que hoje passa em silêncio passa a dar erro no
  formulário. Confirmar antes como o Access e a web geram o `CodStatus`.

#### 2.2 Coluna `DataAlteracao` (Data/Hora, padrão `=Now()`, indexada) nas 3 tabelas

- A inserção fica marcada automaticamente pelo valor padrão.
- O `.mdb` (Jet 4) **não tem triggers**; a edição precisa ser marcada:
  - no front-end: `Me!DataAlteracao = Now()` no `BeforeUpdate` de cada formulário que edita
    essas tabelas (e nas consultas de atualização em VBA);
  - na API: o `mdb_writer` também grava a coluna.
- O sync passa a ler só `WHERE DataAlteracao >= último_visto - margem`: leituras mínimas, a cada
  1 s, cobrindo andamentos antigos e Protocolos/Detalhes.
- Limitações: `Now()` usa o relógio **do PC de cada usuário** (exige margem de sobreposição de
  alguns minutos); não captura exclusões; a varredura completa continua como rede de segurança.

#### 2.3 Tabela de fila `tabSyncFila` (Id AutoNumeração, Tabela, Chave, Operação, DataHora)

- Os formulários gravam nela nos eventos `AfterInsert`, `AfterUpdate` e `AfterDelConfirm`.
- O sync lê `WHERE Id > último_id`; o MySQL guarda o último Id processado; limpeza periódica.
- Vantagens: captura exclusões e não depende de relógio. É a melhor opção compatível com `.mdb`.

#### 2.4 Longo prazo — back-end em `.accdb` com Data Macros

- Macros After Insert/Update/Delete gravando na `tabSyncFila` capturam a mudança **no motor do
  banco**, independente de formulário ou consulta.
- Requisitos: Access 2010+ em todos os clientes; religar tabelas do front-end; atualizar caminhos
  no `config`; testar se o driver ACE dispara as macros também em gravações via pyodbc.
- Opção mais confiável, de maior esforço.

#### 2.5 Manutenção

- Compactar e Reparar semanal, com backup antes (`BackupMdb.py` já existe).
- Cada usuário com cópia **local** do front-end.
- Verificar com a infraestrutura a configuração de oplocks/leasing do SMB no share (causa
  conhecida de corrupção em Access).

### Fase 3 — Isolamento

Um único processo "gateway de MDB" concentrando todo acesso aos MDBs (sync, dual-write da API e
monitor), com uma conexão por arquivo e gravações serializadas. Reduz a disputa pelo `.ldb` e
impede que uma falha nativa do pyodbc derrube a API.

---

## 4. Regras que ficam intactas

- Tombstones (`deleted_andamentos`, `deleted_os`).
- Trava de segurança para mais de 5 exclusões de uma vez.
- Regra de conflito por baseline (vence quem mudou; em empate, o MDB — `SYNC_CONFLICT_WINNER`).
- 3 ciclos estáveis e guarda contra NULL nas tabelas relacionadas.
- Período de espera e alerta de queda de volume antes de excluir uma OS.
- Filtro de ano ≥ 2024 e divisão OS < 5000 / Papelaria.

A diferença é só a frequência por faixa de datas e a eliminação de gravações redundantes.

---

## 5. Decisões pendentes

1. **Diagnóstico:** rodar a Fase 0 e registrar a saída (define a necessidade dos índices da 2.1).
2. **Front-end:** quem mantém o Access e se é possível alterar o VBA dos formulários (decide entre
   2.2/2.3 e 2.4).
3. **Versão do Access** nos PCs dos usuários.
4. **Latência aceitável** para exclusões e edições antigas (sugestão: até 60 s; andamentos
   recentes em 1–2 s).
5. **Janela de manutenção** sem usuários para criar índices e compactar.

**Ordem recomendada:** Fase 0 → Fase 1 → índices da 2.1 → 2.3. A Fase 1 sozinha já tira a maior
parte da carga do MDB sem tocar nos arquivos Access.

## Referências no código

- `sync_andamentos_service.py` — `perform_sync`, `_reconcile_related_tables`,
  `_heal_os_batch`, `_heal_broken_ultimo_flags`, `update_cache`
- `sync_andamentos_v2_Old.py` — `Config.load` (intervalo 0,2 s e janela 15 dias fixos),
  `ensure_mysql_ultimo_status_from_mdb`, `insert_mysql`
- `sync_os_deletes.py` — `OsDeleteManager.run_phase`, `read_mdb_os_keys`
- `monitor_sync_andamentos_service.py` — `MONITOR_SYNC_POLL_SECONDS`
- `app/backend/routers/mdb_writer.py` — `push_os_ultimo_status_to_mdb`,
  `_execute_mdb_transaction`
- `docs/RUNBOOK_SYNC_ANDAMENTOS_SERVICO.md`, `RELATORIO_AUDITORIA_BANCOS_SAGRA_ATUAL.md`
