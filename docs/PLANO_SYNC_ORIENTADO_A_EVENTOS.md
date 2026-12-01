# Plano — Sincronia MDB ↔ MySQL orientada a eventos (rev. 5)

**Data:** 2026-11-30
**Status:** decisões tomadas em 2026-11-30 (seção 8). **E1 implementada na 0.139.0**, aguardando
deploy (seção 4). Triggers e consumidor ainda não foram feitos.
**Base:** `docs/PLANO_OTIMIZACAO_SYNC_MDB_MYSQL.md` (rev. 4: diagnóstico da Fase 0 e escolha da
abordagem). Este documento detalha **como** trocar o polling por eventos sem perder segurança
nem integridade.
**Já existe:** tabela `sync_eventos` (DEV e PROD), endpoint `POST /api/sync/eventos` (0.138.0),
módulo `tools/access/modSagraSync.bas` (0.137.0/0.138.1). O fluxo cliente → API → `sync_eventos`
foi testado de ponta a ponta em DEV.

---

## 1. O que muda com os clientes enviando eventos

Hoje o sync **não sabe o que mudou**. Por isso relê tudo, o tempo todo, nos dois lados, e
compara. Com os clientes Access avisando cada gravação, e com triggers avisando cada gravação
da web, o sync passa a saber **qual OS mudou, quando, onde e quem mudou**. Com isso, o trabalho
deixa de ser "varrer e comparar" e passa a ser "reconciliar só a OS avisada".

| | Hoje (polling) | Proposto (eventos) |
|---|---|---|
| Como descobre mudanças no MDB | relê 15 dias de andamentos + chaves de protocolos nos 2 MDBs a cada ciclo; `SELECT *` de Protocolos/Detalhes | evento enviado pelo cliente (`sync_eventos`) |
| Como descobre mudanças da web | compara conjuntos MySQL × MDB; Protocolos/Detalhes dependem só do dual-write | trigger no MySQL grava o evento **na mesma transação** da alteração |
| Leitura no MDB | contínua, tabelas inteiras | só a OS avisada, pela chave (~0,003–0,025 s) |
| Leitura no MySQL | janelas sem índice, baseline inteiro (31,6 MB), `COUNT`s do monitor | 1 consulta indexada por segundo em `sync_eventos` + leitura da OS avisada |
| Quem grava no MDB | sync **e** dual-write da API (fila em memória) | no fim, **só o consumidor do sync**, a partir de eventos persistidos |
| Rede de segurança | não há varredura completa (lançamento retroativo nunca sincroniza) | varreduras periódicas de baixa frequência, que também medem a cobertura dos eventos |

### 1.1 Custo medido hoje no MySQL de produção

Dados do `performance_schema` de produção, lidos em 2026-11-30 em modo somente leitura. Cobrem
**5,1 dias** desde o último reinício do MySQL (uptime 439.476 s).

| Consulta do sync/monitor | Execuções | Tempo total | Média | Ritmo |
|---|---:|---:|---:|---|
| Janela de 15 dias de `tabAndamento` (ciclo principal) | 70.783 | 27.530 s | 0,39 s | a cada ~6 s |
| `GROUP BY` de verificação do `UltimoStatus` | 70.211 | 11.963 s | 0,17 s | a cada ciclo |
| `COUNT`s do monitor (3 consultas) | 3 × 40.407 | 11.395 s | 0,09 s | a cada ~11 s |
| Leitura inteira de `sync_related_baseline` (31,6 MB) | 47.618 | 2.803 s | 0,06 s | reconciliação |
| `SELECT *` de `tabProtocolos` | 11.915 | 2.683 s | 0,23 s | a cada ~37 s |
| Formatação de Observação/Ponto (30 dias) | 7.009 | 2.614 s | 0,37 s | a cada 10 ciclos |
| **Total** | | **≈ 59.000 s** | | **≈ 3,2 h de consulta por dia** |

Volume real de mudanças: algumas centenas de andamentos por dia útil e poucas edições de
Protocolos/Detalhes pela web por semana. Ou seja, o sync gasta **horas por dia** para propagar
**algumas centenas de linhas**.

> Fora do escopo deste plano, mas é o maior custo do MySQL: a consulta da busca de OS da web
> (101.675 execuções, média de 4,1 s, ≈ 117 h no período). Ver a nota sobre o buffer pool de
> 128 MB. Corrigir isso pesa mais na CPU do servidor do que todo o sync.

### 1.2 Pré-condições verificadas para os triggers (produção, somente leitura)

- MySQL 9.7.0, `binlog` ligado com formato `ROW`, isolamento `REPEATABLE-READ`.
- Nenhum trigger existe hoje no banco.
- `usr_sagraweb` tem `TRIGGER`, `SUPER` e `SET_ANY_DEFINER`. A criação não exige
  `log_bin_trust_function_creators`, que só vale para funções.
- DEV usa MariaDB 10.4, que também suporta os triggers. As diferenças de versão exigem testar o
  script em MySQL 9.x antes de produção (etapa E3).

---

## 2. Princípios de integridade (valem para todas as etapas)

1. **O evento é um aviso, não o dado.** O evento diz "a OS 123/2026 mudou no MDB". O consumidor
   **sempre relê o estado atual** nos dois lados antes de decidir. Com isso:
   - eventos duplicados, fora de ordem ou atrasados não corrompem nada, porque reprocessar dá o
     mesmo resultado;
   - um evento com campos errados ou incompletos não importa, porque o estado lido é a verdade.
2. **Unidade de trabalho = a OS** (`Nro/Ano`). Todo evento, seja de andamento, protocolo,
   detalhes ou "reler a OS" (`O`), marca a OS como suja. O consumidor reconcilia a OS inteira:
   protocolo, detalhes e os andamentos dela, poucas dezenas de linhas. Isso cobre gravações que o
   cliente não detalhou e garante a ordem certa: protocolo, depois detalhes, depois andamentos.
3. **Nada se perde:**
   - o cliente grava na fila local antes de enviar;
   - o trigger grava o evento na **mesma transação** da alteração da web (outbox transacional);
   - o evento só é marcado `processado` na **mesma transação MySQL** que grava os dados e a
     baseline;
   - a varredura de segurança pega o resto.
4. **Nada se duplica:** `guid` único, a chave primária `CodStatus`, e escrita aplicada por estado
   (valores iguais = nenhuma gravação).
5. **Nenhuma alteração concorrente é sobrescrita:**
   - no MySQL, `SELECT ... FOR UPDATE` da OS dentro da transação;
   - no MDB, `UPDATE` condicional (`... WHERE CodStatus = ? AND campo = <valor lido>`). Com 0
     linhas afetadas, alguém gravou no meio: o consumidor relê e decide de novo.
6. **Nenhum laço de eco:**
   - as conexões do sync marcam `@sagra_origem = 'sync'` e os triggers ignoram essas gravações;
   - mesmo que um eco escapasse, ele morreria sozinho: o consumidor vê valores iguais, não grava
     e não gera evento novo.
7. **Um único escritor:** o consumidor obtém `GET_LOCK('sagra_sync_consumidor', 0)` no MySQL.
   Uma segunda instância (por exemplo, a máquina DEV apontando para produção por engano) fica só
   em modo leitura.
8. **As regras de proteção atuais continuam valendo:**
   - tombstones (`deleted_andamentos`, `deleted_os`);
   - trava de segurança acima de 5 exclusões;
   - NULL guard;
   - 3 confirmações para Protocolos/Detalhes;
   - espera e alerta de queda de volume antes de excluir uma OS;
   - filtro de ano ≥ 2024 e divisão OS < 5000 / Papelaria.
9. **Tudo reversível por configuração:** cada etapa tem uma variável de ambiente e um caminho de
   volta testado. O sync atual continua no código até o fim da implantação.

---

## 3. Arquitetura alvo

```
 Cliente Access (.mdb)                                   Sistema web (API)
   │ grava no MDB (como hoje)                              │ grava no MySQL (como hoje)
   │ modSagraSync → fila local → POST /api/sync/eventos    │
   ▼                                                       ▼
 ┌──────────────────────── MySQL: sync_eventos ─────────────────────────────┐
 │ origem=cliente_mdb (API)   origem=mysql_trigger (TRIGGER, mesma transação)│
 │ origem=varredura (rede de segurança)                                     │
 └──────────────────────────────────┬───────────────────────────────────────┘
                                    │ a cada 1 s: pendentes por (status, id)  — só MySQL
                                    ▼
                         Consumidor (SAGRA-SyncAndamentos, GET_LOCK)
                           1. agrupa eventos por OS
                           2. lê a OS no MySQL (FOR UPDATE) e no MDB (pela chave)
                           3. compara com a baseline, campo a campo (3 vias)
                           4. grava só o que mudou: MDB (condicional) e MySQL (@sagra_origem='sync')
                           5. atualiza baseline + marca eventos processados (1 transação MySQL)
                                    │
                 Varredura de segurança (baixa frequência) ──► cria eventos origem=varredura
```

### 3.1 Ajustes em `sync_eventos` (script manual em `deploy/sql/`)

| Mudança | Motivo |
|---|---|
| `origem` ganha o valor `'varredura'` | diferença encontrada pela rede de segurança entra pelo mesmo caminho de gravação |
| `nro INT NULL`, `ano SMALLINT NULL` preenchidos na gravação (trigger) ou pelo consumidor ao marcar o evento (cliente), índice `(nro, ano, id)` | agrupar por OS sem decompor a chave em SQL; a busca dos pendentes já usa `(status, id)` e o índice por OS serve à verificação e à cobertura |
| `proxima_tentativa DATETIME(6) NULL` | espera crescente em erros sem travar a fila |
| `status` ganha `'sombra'` | o modo sombra (E3) registra o que faria sem confundir com processado |

O `ALTER` em uma tabela pequena é instantâneo. A API atual continua funcionando, porque as
colunas novas são anuláveis e os valores novos de ENUM vêm ao final.

Tabelas novas:

- **`sync_conflitos`**: OS, tabela, chave, campo, valor no MDB, valor no MySQL, valor da
  baseline, regra aplicada, vencedor e horário. Serve para auditoria e para decidir política.
- **`sync_consumidor_estado`**: uma linha por instância, com:
  - heartbeat, modo (`desligado`, `sombra`, `ativo`) e versão;
  - último id processado;
  - pendentes, idade do pendente mais antigo e erros.

  O monitor lê só isso, em vez de fazer `COUNT` nos bancos.

### 3.2 Triggers no MySQL (web → MDB)

Nove triggers: `AFTER INSERT`, `AFTER UPDATE` e `AFTER DELETE` em `tabandamento`, `tabprotocolos`
e `tabdetalhesservico`. São gerados por script a partir do `information_schema`, para não errar
nas 44 colunas de `tabprotocolos`, nas 39 de `tabdetalhesservico` e no nome `Observaçao`.

```sql
-- Esboço (o script final é gerado e testado em MySQL 9.x e MariaDB 10.4)
CREATE TRIGGER trg_sync_andamento_au AFTER UPDATE ON tabandamento FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND (
       NOT (OLD.SituacaoLink <=> NEW.SituacaoLink) OR NOT (OLD.SetorLink <=> NEW.SetorLink)
    OR NOT (OLD.Data <=> NEW.Data) OR NOT (OLD.`Observaçao` <=> NEW.`Observaçao`)
    OR NOT (OLD.Ponto <=> NEW.Ponto) OR NOT (OLD.CodStatus <=> NEW.CodStatus)
    OR NOT (OLD.NroProtocoloLink <=> NEW.NroProtocoloLink) OR NOT (OLD.AnoProtocoloLink <=> NEW.AnoProtocoloLink)
  ) THEN
    INSERT INTO sync_eventos (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger',
            IF(NEW.NroProtocoloLink < 5000, 'OS_Atual', 'Papelaria'),
            'tabAndamento', 'U', NEW.CodStatus,
            IF(OLD.CodStatus <=> NEW.CodStatus, NULL, OLD.CodStatus),
            NEW.NroProtocoloLink, NEW.AnoProtocoloLink, LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END;
```

Regras dos triggers:

- **Mínimos e sem consultas:** só um `INSERT` simples. Um trigger que falha **faz falhar a
  gravação da web**, então ele não lê outras tabelas, não chama função e não tem lógica de negócio.
- **`UltimoStatus` sozinho não gera evento.** É um campo derivado: o consumidor recalcula o
  `UltimoStatus` de toda OS que reconcilia. Assim, uma troca de último andamento numa OS com 30
  linhas não vira 30 eventos.
- **Colunas que só existem na web** (ex.: `email_pt_data` em `tabprotocolos`) não geram evento.
  O trigger compara só as colunas da allowlist do sync (`PROTOCOL_MDB_SYNC_FIELDS`,
  `DETALHES_MDB_SYNC_FIELDS`).
- **Manutenção em massa** (scripts de correção, importações) usa `SET @sagra_origem =
  'manutencao'` e depois roda a varredura de segurança, para não encher a fila.
- **Anos < 2024 não geram evento** (mesmo filtro do sync).
- **Desligamento de emergência:** `deploy/sql/drop_sync_triggers.sql` remove os 9 triggers em
  segundos. A web continua gravando normalmente e o dual-write cobre o MDB enquanto ele existir.
- O pool de conexões da API **nunca** define `@sagra_origem`. Um teste automatizado garante isso.
  O sync define a variável em toda conexão nova e confere com `SELECT @sagra_origem` antes de
  cada lote de gravações.

### 3.3 Consumidor

Roda dentro do `SAGRA-SyncAndamentos` (mesmo serviço, mesmo watchdog), em
`sync_eventos_consumidor.py`. Reaproveita as funções atuais de decisão (`decide_related_column`,
tombstones, `ensure_mysql_ultimo_status_from_mdb`) para não reescrever regras.

1. **Busca** (a cada 1 s; a cada 0,2 s enquanto houver fila):

   ```sql
   SELECT ... FROM sync_eventos
   WHERE status = 'pendente'
     AND (proxima_tentativa IS NULL OR proxima_tentativa <= NOW(6))
   ORDER BY id
   LIMIT 200
   ```

   Usa o índice `(status, id)`. Com a fila vazia, custa frações de milissegundo.
2. **Agrupa por OS** e processa uma OS de cada vez, na ordem do primeiro evento.
3. **Lê o estado:**
   - no MySQL: `SELECT ... FOR UPDATE` do protocolo, dos detalhes e dos andamentos da OS (índices
     existentes);
   - no MDB: as mesmas três leituras, pela chave e por `(Nro, Ano)`, com conexão persistente
     (reciclada a cada 15 min, como hoje);
   - a baseline da OS, pela chave primária, em vez de carregar os 31,6 MB.
4. **Decide campo a campo, em 3 vias** (MDB × MySQL × baseline):

   | Situação | Decisão |
   |---|---|
   | Só o MDB difere da baseline | MDB → MySQL |
   | Só o MySQL difere da baseline | MySQL → MDB. Corrige o risco atual de "MDB vence" sobrescrever uma edição da web cujo dual-write falhou |
   | Os dois mudaram para o **mesmo** valor | nada a gravar; só atualiza a baseline |
   | Os dois mudaram para valores **diferentes** | conflito real, ver 3.4 |
   | Andamento existe no MySQL e não existe no MDB | com evento `D` do cliente: 1 confirmação pela PK. Sem evento: 3 leituras com alguns segundos de intervalo. Depois disso, o fluxo de tombstone e a trava de exclusões |
   | Andamento existe no MDB e não existe no MySQL | com tombstone, segue a regra atual de exclusão; sem tombstone, insere |
   | Protocolos/Detalhes | mantêm as 3 confirmações estáveis e o NULL guard (valor nulo nunca apaga valor preenchido sem confirmação) |

5. **Grava:**
   - **MDB:** uma transação Jet por OS, com `UPDATE` condicional por campo. Se o valor mudou desde
     a leitura (0 linhas), cancela, relê e decide de novo, com no máximo 3 tentativas antes de
     reagendar. Erros -1812/HY001 (arquivo travado) reagendam com espera crescente.
   - **Conferência depois de gravar:** depois do commit no MDB, o consumidor relê a linha pela
     chave e compara com o que pretendia gravar. Só com a releitura igual o evento pode ser
     marcado `processado`. Releitura diferente é tratada como erro e reagendada.
   - **`UltimoStatus` no MDB:** só nas linhas que divergem do valor canônico.
   - **MySQL:** uma transação com `@sagra_origem = 'sync'` que grava os dados, atualiza a baseline
     e marca os eventos da OS como `processado` (ou `ignorado`, quando nada mudou).
6. **Ordem das confirmações:** primeiro o MDB, depois a transação do MySQL. Se o processo cair
   entre as duas, os eventos continuam `pendente` e, na próxima tentativa, o MDB e o MySQL já
   estão iguais. O caso cai em "os dois mudaram para o mesmo valor": converge sem conflito.
7. **Erros:** `tentativas + 1` e `proxima_tentativa` com espera crescente (5 s, 30 s, 2 min,
   10 min). Depois de 8 tentativas, `status = 'erro'` com a mensagem e alerta no monitor. Um evento
   com erro nunca bloqueia os eventos das outras OS.

### 3.4 Conflito real (os dois lados mudaram o mesmo campo)

**Decisão (2026-11-30): o MDB vence.** A regra atual (`SYNC_CONFLICT_WINNER=mdb`) é mantida.

- Isso vale só quando **os dois lados** mudaram **o mesmo campo** para valores diferentes desde
  a última sincronização.
- Quando só a web mudou um campo, a web continua vencendo (decisão em 3 vias, tabela da 3.3). É
  isso que corrige o risco atual de uma edição da web ser desfeita.
- Todo conflito vai para `sync_conflitos` com os 3 valores (MDB, MySQL, baseline), o horário de
  cada lado e o vencedor. Assim dá para revisar o valor que perdeu.
- Os horários dos eventos (`recebido_em`) ficam só como informação. Se um dia a regra mudar para
  "o mais recente vence", a decisão já tem os dados necessários.

### 3.5 Dual-write da web e a fila em memória

- Hoje a web grava no MySQL e põe a gravação do MDB numa fila **em memória**
  (`Queue(maxsize=256)` no `mdb_writer`). Se a API reinicia ou a fila enche, a alteração não
  chega ao MDB, e no caso de Protocolos/Detalhes a reconciliação pode até desfazê-la.
- Com os triggers, toda alteração da web já tem um evento persistido na mesma transação. Enquanto
  o dual-write existir, o consumidor vê o MDB já igual e marca `ignorado`. Se o dual-write tiver
  falhado, o consumidor grava. **A brecha fecha já na etapa E4.**
- Depois (E6), o dual-write é desligado por variável de ambiente e o consumidor passa a ser o
  **único processo que grava no MDB**. Isso reduz a disputa pelo `.ldb` e os erros nativos do
  pyodbc dentro da API, que era o objetivo da Fase 3 do plano rev. 4.
- Custo para o usuário da web: a alteração chega ao MDB em ~1–3 s, em vez de ~imediato.

**Decisão (2026-11-30): o dual-write será desligado**, desde que esteja garantido que toda
alteração da web chegue ao MDB. Garantias exigidas antes da E6, todas verificáveis:

| Garantia | Como é assegurada | Como é verificada |
|---|---|---|
| Toda gravação da web gera evento | trigger `AFTER` na mesma transação: se o evento não grava, a alteração da web também não grava | teste automatizado por tabela e operação, e inventário de todo código que grava nas 3 tabelas (API, scripts) para confirmar que nenhum usa `@sagra_origem` |
| Nenhum evento é descartado | evento com falha nunca é apagado nem marcado `ignorado`: fica em `pendente`/`erro`, com retentativa e alerta, até ser aplicado | alerta do monitor para qualquer evento em `erro` ou pendente há mais de 60 s |
| O MDB ficou de fato com o valor | releitura depois de gravar (3.3, passo 5) antes de marcar `processado` | contador de releituras divergentes no heartbeat (meta: zero) |
| Nada escapa pelos lados | varredura diária MySQL × MDB nas 3 tabelas; toda diferença vira evento `varredura` e é registrada | relatório diário de "diferenças sem evento" (meta: zero por 2 semanas antes da E6) |
| MDB indisponível não perde nada | o evento continua pendente no MySQL (persistido), diferente da fila em memória atual | teste em DEV: MDB travado por 30 min, depois tudo aplicado na ordem |
| Volta rápida | variável de ambiente religa o dual-write sem deploy | testado em DEV antes da E6 |

**Critério para desligar o dual-write:** 2 semanas de E5 com todas as metas acima em zero e
nenhuma divergência na varredura diária.

### 3.6 Rede de segurança (varreduras)

Usam as mesmas conexões persistentes, leem **só as colunas da allowlist** e **não gravam nada**.
Cada diferença encontrada vira um evento `origem = 'varredura'` da OS, aplicado pelo consumidor
com as mesmas regras.

| Varredura | Frequência inicial | Frequência final | Custo medido |
|---|---|---|---|
| Andamentos "quentes" (2 dias), nos 2 MDBs | 60 s (enquanto houver clientes sem o módulo) | desligada ou 10 min | ~0,02–0,03 s por MDB |
| Janela de 15 dias de andamentos, incluindo exclusões | 5 min | 15 min | ~0,04–0,08 s por MDB |
| Protocolos/Detalhes (hash das colunas da allowlist) | 15 min | 1 h | ~0,1–0,3 s por MDB |
| Completa: `tabAndamento` inteira + chaves de `tabProtocolos` (exclusão de OS) | madrugada (diária) | madrugada (diária) | 0,2–3 s por MDB |

- A varredura completa da madrugada fecha a brecha de hoje: um **andamento retroativo** ou uma
  **edição de andamento antigo** passa a sincronizar em no máximo 1 dia, mesmo vindo de um cliente
  sem o módulo.
- **Medida de cobertura:** toda diferença encontrada pela varredura **sem evento** correspondente
  é registrada com tabela, campos e máquina (`.ldb`/`usuario` quando houver). Isso aponta
  exatamente qual formulário ou rotina ainda não chama o `modSagraSync`. A meta para reduzir as
  frequências é **zero diferenças sem evento por 2 semanas**.
- Exclusão de OS inteira (`OsDeleteManager`) continua com espera e alerta de queda de volume.
  Passa a rodar no evento `D` de `tabProtocolos` e na varredura diária, em vez de a cada ciclo.

### 3.7 Monitor

- O `monitor_sync_andamentos_service.py` deixa de fazer `COUNT` nos MDBs e no MySQL a cada 10 s.
  Ele lê `sync_consumidor_estado` e `sync_eventos`:
  - **atraso:** idade do pendente mais antigo, com alerta acima de 60 s;
  - **eventos em `erro`:** alerta acima de 0;
  - **heartbeat parado:** alerta acima de 30 s;
  - **silêncio dos clientes:** nenhum evento `cliente_mdb` em 1 h de horário de expediente indica
    módulo quebrado ou token errado;
  - **conflitos e diferenças sem evento** do dia.
- Uma contagem completa por banco, como hoje, roda **1 vez por hora**, só para o gráfico de
  divergência.

### 3.8 Retenção e auditoria

- Eventos `processado` e `ignorado` com mais de 90 dias são apagados de madrugada, em lotes de 5
  mil. Eventos com `erro` nunca são apagados automaticamente.
- Até lá, `sync_eventos` responde "quem alterou o quê, quando, de qual máquina", inclusive no
  Access, o que hoje não existe.
- Estimativa: ~1–2 mil eventos por dia, ou ~150 mil linhas em 90 dias. É uma tabela pequena.

---

## 4. Otimizações independentes (podem ir antes, sem esperar os eventos)

São seguras, mantêm as regras atuais e já reduzem a carga enquanto o resto é construído.
**Situação em 2026-11-30 (0.139.0):**

1. ✅ **`UltimoStatus` no MDB só quando diverge.**
   - O sync confere a OS na conexão persistente que já tem aberta. Se o MDB já está canônico,
     não grava nem abre conexão nova (`SYNC_ULTIMO_MDB_PRECHECK`, padrão ligado).
   - `_fix_ultimo_status_mdb`, usado também pela API, lê a OS uma vez e só grava as linhas
     erradas, pela chave primária. O resultado final é o mesmo de antes.
   - O heal do fim do ciclo não refaz as OS já alinhadas depois da última alteração. Antes, cada
     OS tocada era gravada 2 vezes por ciclo.
   - Pela Fase 0, 100% das OS já estão corretas, então isso elimina quase toda gravação do sync
     no Access.
2. ✅ **Conexões MDB persistentes** na reconciliação de Protocolos/Detalhes, recicladas junto
   com `SYNC_CONN_RECYCLE_SECONDS` e descartadas em qualquer erro (`SYNC_RELATED_PERSISTENT_MDB`,
   padrão ligado).
3. ✅ **Índice `idx_andamento_data (Data)` em `tabandamento`**:
   - criado em DEV;
   - em PROD, criado em 2026-11-30 com `deploy/scripts/apply_sync_tabandamento_indexes.py`
     (10 s), com o SyncAndamentos parado ~1,5 min. Antes disso o DDL não passava por causa da
     transação longa do sync (item 8).
4. ✅ **Remover o índice duplicado** `idx_andamento_os_ultimo_data`, idêntico a
   `idx_andamento_os_operacional`:
   - removido em DEV e tirado de `apply_os_search_indexes.py` e de `create_os_search_indexes.sql`;
   - em PROD, removido pelo mesmo script do item 3 (< 1 s), depois de conferir as colunas.
5. ➡️ **Baseline por OS** em vez de ler `sync_related_baseline` inteira: passa para a E5. A
   reconciliação atual compara todas as linhas e precisaria da baseline inteira de qualquer forma.
6. ✅ **Monitor a cada 30 s** (era 10 s; `MONITOR_SYNC_POLL_SECONDS`). Ficou em 30 s e não 60 s
   para manter ao menos uma amostra dentro de `MONITOR_SYNC_DIVERGE_SECONDS` (30 s).
7. ➡️ **Formatação de Observação/Ponto:** mantida como está. Ela já roda a cada ~60 s e, com o
   índice em `Data`, deixa de varrer a tabela. Restringir às linhas do sync mudaria a regra, porque
   ela também corrige linhas gravadas pela web.
8. ✅ **Novo, encontrado ao criar o índice: transação longa do sync.**
   - A conexão MySQL do ciclo (`autocommit=False`) deixava a transação de leitura aberta até a
     próxima gravação, ~30 s.
   - Isso segura o metadata lock de `tabandamento`: impede DDL e, enquanto um DDL espera, trava
     as consultas da web na mesma tabela.
   - Agora `read_mysql` encerra a transação logo após a leitura, e `perform_sync` encerra no fim
     de todo ciclo, inclusive nos que abortam. Medido em PROD com a 0.139.x: nenhuma transação
     segura mais `tabandamento`.
   - 0.139.3: a reconciliação de Protocolos/Detalhes tinha o mesmo problema (~30–40 s
     segurando `tabprotocolos`, `tabdetalhesservico`, `sync_related_baseline` etc. quando a
     passada não grava nada). Agora encerra a transação depois das leituras iniciais e depois
     das leituras de cada tabela, antes da leitura lenta do MDB.

Estimativa: estas otimizações cortam bem mais da metade das ≈ 3,2 h diárias de consulta do sync
no MySQL e quase todas as gravações no MDB, sem mudar nenhuma regra. Medir de novo no
`performance_schema` 1 semana após o deploy.

---

## 5. Implantação em etapas

Cada etapa só começa quando a anterior cumpriu o critério de saída. A variável principal é
`SYNC_EVENTOS_MODO` = `desligado` (padrão) | `sombra` | `ativo`.

| Etapa | O que entra | Critério de saída | Como voltar |
|---|---|---|---|
| **E1** Otimizações independentes | Seção 4 (código na 0.139.0; índices de PROD pelo script depois do deploy) | 1 semana sem divergências novas no monitor; tempo de consulta do sync no MySQL medido de novo | variáveis de ambiente e os índices (recriar ou remover) |
| **E2** Clientes | `modSagraSync` nos clientes OS `.mdb` (13 pontos do inventário) e Papelaria `.mdb` (mesma estrutura, já ajustado); URL e token de produção; distribuição pelo "Clients Version Update" | ≥ 95% das máquinas enviando (`versao_cliente`/`maquina` em `sync_eventos`); nenhum relato de lentidão ou erro no Access | `SAGRA_ATIVO = False` no módulo (o cliente segue como hoje) ou token vazio na API (endpoint desligado, a fila local guarda) |
| **E3** Consumidor em sombra + testes dos triggers | Colunas novas (3.1); consumidor lê eventos e o estado e grava em `sync_conflitos`/log o que **faria**, sem gravar dados; o sync atual continua igual. Triggers testados num schema de teste no próprio MySQL 9.7 de produção (`CREATE TABLE ... LIKE`, sem tocar nas tabelas reais) e em DEV | 2 semanas em que tudo o que o sync atual gravou tinha um evento e a decisão do consumidor teria sido a mesma; diferenças explicadas | `SYNC_EVENTOS_MODO=desligado` |
| **E4** Triggers em produção | Os 9 triggers nas tabelas reais; o consumidor segue em sombra também para os eventos da web | 1 semana sem aumento perceptível no tempo das gravações da web; `sync_eventos` crescendo no volume esperado; nenhum eco (evento `mysql_trigger` gerado por gravação do sync) | `drop_sync_triggers.sql` |
| **E5** Consumidor ativo | `SYNC_EVENTOS_MODO=ativo`; o ciclo antigo vira só a rede de segurança (3.6); monitor por eventos (3.7) | 2 semanas: atraso < 5 s no p95, zero eventos em `erro` não explicados, zero diferenças sem evento vindas de clientes atualizados | `SYNC_EVENTOS_MODO=desligado` + intervalos antigos por env. A baseline é a mesma nos dois modos, então a troca não exige ressincronizar |
| **E6** Consumidor como único escritor no MDB | Desligar o dual-write da API por variável de ambiente (`MDB_SYNC_ASYNC_ENABLED`/nova flag); a fila em memória deixa de ser usada | 2 semanas sem diferença de dados entre MDB e MySQL na varredura diária | religar a variável do dual-write |
| **E7** Limpeza | Retenção de `sync_eventos`; reduzir as varreduras às frequências finais; remover tabelas `sync_*` vazias e sem uso (`sync_v2_*`, `sync_hash_*`, `sync_meta_*`, `sync_outbox*` etc., conferindo antes que nenhum código as cita); remover o código do ciclo antigo só depois de 1 mês estável | — | backup das tabelas antes de remover |

**Estado da E3 (0.141.0).** Código pronto e testado; ligar com `SYNC_EVENTOS_MODO=sombra` no
`shared/config/.env` e reiniciar só o `SAGRA-SyncAndamentos`.

- `sync_eventos_consumidor.py` roda como thread do serviço, com conexão MySQL própria
  (`autocommit`, `READ COMMITTED`, `GET_LOCK('sagra_sync_consumidor')`) e conexões MDB próprias
  (abertas só quando há evento; fechadas após 5 min ociosas ou `SYNC_CONN_RECYCLE_SECONDS`).
- Na 1ª vez aplica `deploy/sql/sync_eventos_e3_sombra.sql` sozinho (espera de lock de 5 s; se
  não conseguir, tenta de novo em 5 min). A API atual não muda: o consumidor preenche
  `nro`/`ano` dos eventos do cliente ao marcá-los.
- Por OS: lê andamentos, protocolo e detalhes nos dois lados (sem `FOR UPDATE`), as baselines
  pela chave e os tombstones, e decide em 3 vias (3.3). Grava 1 linha em `sync_sombra` (decisões
  com o hash/valor esperado; para Protocolos/Detalhes também a decisão que o ciclo antigo tomaria,
  campo `o`), os conflitos em `sync_conflitos` e marca os eventos `sombra`. Medido em PROD (só
  leitura): ~0,06 s por OS.
- **Verificação:** depois de `SYNC_EVENTOS_VERIFICAR_APOS` (600 s; a reconciliação antiga só
  grava Protocolos/Detalhes depois de o valor ficar estável, o que numa OS sendo digitada leva
  minutos) relê a OS: `igual` (o sync antigo chegou ao mesmo estado), `diferente` (chegou a outro,
  sem evento novo: é o que precisa de explicação), `substituido` (houve evento ou decisão mais
  nova), `nao_convergiu` (os lados ainda diferem; ex.: andamento fora da janela de 15 dias,
  marcado `fj=1`), `sem_acao`.
- **Cobertura:** cada gravação do ciclo antigo (`ins_m2y`, `upd_m2y`, `del_y`, `ins_y2m`,
  `upd_y2m`, `del_m`, `rel_ins`, `rel_upd`) vai para `sync_cobertura` com o evento
  correspondente (`com_evento`/`sem_evento`; as gravações MySQL → MDB ficam como `web`, porque
  só terão evento com os triggers da E4) e se a sombra tinha decidido o mesmo (`concorda`).
- `sync_consumidor_estado`: heartbeat a cada 10 s com pendentes, idade do mais antigo, eventos
  em erro e contadores. O monitor ainda não lê essa tabela (E5).
- Relatório do critério de saída: `python deploy/scripts/relatorio_sync_sombra.py --horas 24`.
- Retenção: `sync_sombra` e `sync_cobertura` com mais de `SYNC_EVENTOS_RETENCAO_DIAS` (30) são
  apagadas em lotes de 5 mil, 1 vez por hora. `sync_eventos` segue para a E7.
- Teste manual só de leitura: `python sync_eventos_consumidor.py [--todos]` mostra o que seria
  decidido para os pendentes, sem gravar nada.
- Preparo da E4 (0.141.1): as conexões MySQL do sync atual (`get_mysql` e a reconciliação de
  Protocolos/Detalhes) e as do consumidor fazem `SET @sagra_origem = 'sync'`. Sem triggers isso não
  muda nada; com eles, evita o eco. O core `sync_andamentos_v2_Old.py` não foi alterado: antes da
  E4, confirmar no teste de eco que ele não grava por conexão própria.
- Triggers (0.143.0): `deploy/scripts/gerar_sync_triggers.py --gerar` lê as colunas reais
  (`information_schema`) e a allowlist do core (por AST, sem executar) e escreve
  `deploy/sql/create_sync_triggers.sql` e `deploy/sql/drop_sync_triggers.sql`. Os arquivos commitados
  foram gerados das colunas de PROD (MySQL 9.7): 8 colunas no andamento, 41 em Protocolos, 39 em
  Detalhes; `DataRecebimento` e `Funcionário` estão na allowlist, mas não existem no MySQL.
  - Quando um andamento ou uma OS muda de número/ano, o trigger grava 2 eventos (OS nova e OS antiga).
  - A chave e o banco nunca ficam NULL (o trigger não pode falhar: a gravação da web falharia junto).
- `gerar_sync_triggers.py --testar` cria cópias vazias `zz_trgteste_*` (`CREATE TABLE ... LIKE`),
  os triggers nelas apontando para `zz_trgteste_sync_eventos`, roda 29 cenários (I/U/D, só
  `UltimoStatus`, mesmo valor, `@sagra_origem` sync/manutencao/web, troca de CodStatus, troca de OS,
  ano < 2024, cada coluna da lista, colunas só da web), mede o tempo por UPDATE com e sem trigger e
  apaga tudo. DEV (MariaDB 10.4): 29/29, 1,01 ms × 1,02 ms por UPDATE.
- PROD (MySQL 9.7, 30/11/2026): 29/29, 3,90 ms × 3,81 ms por UPDATE; tabelas e triggers de teste
  removidos, nenhum evento na `sync_eventos` real. Parte de triggers da E3 concluída.

**Estado da E5 (0.145.0, código pronto, ligado por `SYNC_EVENTOS_MODO=ativo`):**

- **Protocolos/Detalhes (MDB → MySQL):** o consumidor grava com a mesma função de regra da
  reconciliação estável (`_related_patch_for_record`, extraída de `_reconcile_related_table`, que
  passou a usá-la também), então as duas não divergem:
  - seed/write/write_null/null_guard/defer de `decide_related_column`, com a baseline por coluna;
  - campos `Calc*` pela allowlist estendida; colunas só da web (`_MYSQL_ONLY_PROTECTED`) nunca;
  - edição da web nos últimos `OS_DELETE_AUDIT_GRACE_SECONDS` (`tab_os_audit_log`; auditoria
    indisponível conta como recente) adia a coluna; o evento volta em `SYNC_EVENTOS_ADIAR_WEB_S` (30 s);
  - `sync_policy` (enabled/mode `uni`), falha fechado; `deleted_os` e `OS_MIN_YEAR` bloqueiam;
  - ausência no MDB nunca apaga no MySQL; nada é gravado MySQL → MDB pelo consumidor;
  - portão próprio de 3 leituras iguais (`SYNC_RELATED_RECONCILE_STABLE_CYCLES`), uma a cada
    `SYNC_EVENTOS_CONFIRMAR_S` (1 s); gravação por `_apply_related_candidates` (`SELECT ... FOR
    UPDATE` + hash vivo + baseline na mesma transação). Se o MySQL mudou durante a confirmação,
    relê e decide de novo.
  - Evento adiado por mais de `SYNC_EVENTOS_ADIAR_MAX_S` (900 s) é encerrado e a reconciliação
    antiga assume.
- **Andamentos:** o consumidor só acorda o ciclo principal (`threading.Event`, no mínimo
  `SYNC_EVENTOS_CICLO_MIN_S` = 1 s entre ciclos), que segue o único escritor de `tabAndamento`
  com todas as regras atuais (exclusão verificada, tombstones, `UltimoStatus`, notificações).
- **Cache do driver Access:** uma conexão Jet aberta só enxerga a gravação de outro processo
  ~5 s depois (medido no DEV; `PageTimeout` na string de conexão é ignorado). Por isso o
  consumidor só lê eventos com `SYNC_EVENTOS_ATRASO_LEITURA_S` (6 s) de idade. Latência
  medida no DEV: ~8,7 s do evento à gravação (antes: ~1,5 min).
- Status dos eventos no ativo: `processado` (houve ação) ou `ignorado` (nada a fazer). O ciclo
  antigo e a reconciliação de 5 s continuam rodando como rede de segurança.
- Teste no DEV (30/11/2026, MySQL local + cópia do MDB da Papelaria): INSERT de OS ausente,
  UPDATE de `Cores` com baseline e adiamento por edição recente da web, os 3 ok.
- Pendente: o monitor ainda não lê `sync_consumidor_estado`; web → MDB depende dos triggers (E4)
  e do dual-write.

**E5.1 (1.152.0): andamentos fora da janela de dias.** Incidente de 01/12/2026 (OS 1015/2026):
o Access excluiu o andamento `-03` (linha de junho, fora da janela de 15 dias, então o ciclo não
via a exclusão) e reaproveitou o CodStatus num andamento novo. O `insert_mysql` do core devolve
`True` quando a chave já existe ("já existente no MySQL (ignorado insert)") sem gravar, e o ciclo
gravava a baseline com o hash do MDB: o MySQL ficou com a linha antiga, o monitor em
`DATA_STUCK` (cabeçalho vermelho) e a decisão em 3 vias passou a apontar "MySQL mudou".
Correção, sem tocar no core:

- **Ciclo (M2Y):** antes de inserir, confere as chaves novas no MySQL **sem janela**
  (`_mysql_andamentos_por_codigo`). Se a chave existe: igual → só baseline; diferente → o MDB
  vence (`update_mysql`), relê e só marca a baseline se o MySQL ficou igual
  (`m2y_chave_fora_janela`, `upd_m2y`); `UltimoStatus` das duas OS se o andamento mudou de OS.
  Falha na conferência adia os inserts do ciclo (nada é gravado às cegas).
- **OS alvo:** o consumidor (sombra **e** ativo), quando a decisão de andamentos não é "nada",
  chama `pedir_os_alvo(nro, ano, excluidos, apagaveis)` (thread-safe, acorda o ciclo). O ciclo
  lê a OS inteira nos dois lados (fase `os_alvo`, até `SYNC_OS_ALVO_MAX_POR_CICLO` = 30 OS) e,
  para os códigos fora da janela, só MDB → MySQL:
  - diferentes: MDB vence; o MySQL só "vence" (e nada é gravado aqui) se a baseline disser que só
    ele mudou — exceto chave excluída pelo cliente e reaproveitada, em que o MDB vence sempre;
  - só no MDB: `insert_mysql` do core (bloqueio de ressurreição mantido) + conferência;
  - só no MySQL: apaga só se o último evento da chave nas últimas 72 h é a exclusão por um
    cliente Access, sem evento da web/trigger depois (`exclusoes_do_cliente`), e o MDB confirma
    a ausência (`verify_mdb_existence`); backup + tombstone pelo `delete_mysql` do core; teto de 5
    exclusões por ciclo somando as do ciclo.
  - Pendências (Jet ainda mostrando a linha, leitura falhou) voltam por até
    `SYNC_OS_ALVO_TENTATIVAS` (10) ciclos. Erros ficam no log. Kill-switch: `SYNC_OS_ALVO=0`.
- Testes: `app/backend/tests/test_sync_os_alvo.py` (inclui o caso da OS 1015/2026 com a baseline
  envenenada).

**Janela de manutenção dos MDBs** (independente, feita manualmente pelo administrador quando for
oportuno): Compactar e Reparar o OS Atual (103 MB para dados de 70 MB) e criar os índices em
`Data` e `(NroProtocoloLink, AnoProtocoloLink)` no `tabAndamento` dos 2 MDBs. Isso acelera a
leitura por OS do consumidor e o `UPDATE` de `UltimoStatus`. Passo a passo exato:
[`PASSO_A_PASSO_MANUTENCAO_MDB.md`](PASSO_A_PASSO_MANUTENCAO_MDB.md).

**Clientes (E2):** o único cliente a instrumentar é o OS `.mdb`, que já tem o inventário dos 13
pontos. O OS `.accdb` foi só um teste e está descartado. O cliente da Papelaria tem a mesma
estrutura e já foi ajustado pelo administrador. Os dois serão distribuídos quando tudo estiver
pronto.

---

## 6. Testes obrigatórios antes de cada etapa

**Automatizados** (pytest, com MySQL e MDB falsos, no padrão de `test_sync_eventos.py`):

- decisão em 3 vias, campo a campo: só MDB, só MySQL, os dois iguais, conflito com cada política;
- evento duplicado, fora de ordem, atrasado e de OS inexistente;
- exclusão com evento `D`, sem evento (3 confirmações), com tombstone e acima de 5 (trava);
- NULL guard e 3 confirmações de Protocolos/Detalhes;
- queda do processo entre a gravação no MDB e a transação MySQL: converge sem conflito;
- `UPDATE` condicional no MDB com 0 linhas afetadas: relê e decide de novo;
- segunda instância sem `GET_LOCK` não grava;
- a conexão do pool da API nunca tem `@sagra_origem` definido;
- trigger: gravação com `@sagra_origem='sync'` não gera evento, só `UltimoStatus` não gera
  evento, e coluna fora da allowlist não gera evento.

**Em DEV com as cópias locais** (`C:\_SAGRA`, front-ends revinculados às cópias; ver o alerta da
seção 2.5 do plano rev. 4):

- dois clientes editando a mesma OS ao mesmo tempo;
- web e Access editando o mesmo campo com segundos de diferença;
- API fora por 1 h, com a fila local acumulando e depois esvaziando;
- MDB travado por outro usuário (-1812);
- MySQL fora;
- 500 eventos de uma vez;
- exclusão de OS inteira.

**Comparação contínua no modo sombra (E3/E4):** relatório diário de eventos recebidos, decisões
do consumidor × gravações do sync atual, diferenças sem evento e conflitos.

---

## 7. Resultado esperado

| | Hoje | Com E1 | Com E5 |
|---|---|---|---|
| Consultas ao MDB | contínuas (ciclo de ~6 s + reconciliação + monitor) | iguais em frequência, sem abrir conexão a cada passada | só nas OS alteradas (centenas de leituras curtas por dia) + varreduras de baixa frequência |
| Gravações do sync no MDB | `UltimoStatus` regravado 2× em toda OS tocada | só quando diverge | só quando diverge, condicional, uma transação por OS |
| Tempo de consulta do sync no MySQL | ≈ 3,2 h/dia | bem menos da metade | minutos por dia |
| Atraso de um andamento do Access até a web | ~6 s | ~6 s | ~1–3 s |
| Atraso de uma edição da web até o Access | imediato (dual-write) ou **perdido** se a fila em memória cair | idem | ~1–3 s, sem perda (evento persistido) |
| Lançamento retroativo / edição antiga no Access | **nunca** sincroniza | **nunca** | na hora (com o módulo) ou na varredura diária |
| Edição da web × "MDB vence" | pode ser desfeita | pode ser desfeita | não é desfeita (3 vias) |
| Auditoria de quem alterou no Access | não existe | não existe | `sync_eventos` (usuário, máquina, rotina) |

---

## 8. Decisões (2026-11-30)

1. **Conflito real:** **o MDB vence** (regra atual mantida; 3.4).
2. **Dual-write da web:** **será desligado na E6**, com as garantias e o critério da 3.5.
3. **Índice em `Data` e remoção do duplicado no MySQL:** **aprovado para já**. Feito em DEV. Em
   PROD, depende do deploy da 0.139.0 (seção 4, itens 3, 4 e 8).
4. **Manutenção dos MDBs:** **o administrador faz manualmente**, quando for oportuno, seguindo
   `PASSO_A_PASSO_MANUTENCAO_MDB.md`.
5. **Retenção de `sync_eventos`:** **90 dias** (3.8).
6. **Clientes:** **só o OS `.mdb`** (inventário pronto). O `.accdb` está descartado, e a Papelaria
   tem a mesma estrutura e já foi ajustada pelo administrador.

**Ordem:** E1 (código pronto na 0.139.0, falta o deploy e o script de índices) → E2 (distribuição
dos clientes quando tudo estiver pronto) → E3 → E4 → E5 → E6 → E7. A manutenção dos MDBs pode
acontecer a qualquer momento.

## Referências

- `docs/PLANO_OTIMIZACAO_SYNC_MDB_MYSQL.md` (rev. 4): diagnóstico da Fase 0, tempos do MDB e
  abordagem
- `docs/INVENTARIO_PONTOS_SYNC_CLIENT_MDB.md`: os 13 pontos de gravação do client OS `.mdb`
- `tools/access/modSagraSync.bas`, `app/backend/services/sync_eventos_service.py`,
  `app/backend/routers/sync_eventos_routes.py`, `deploy/sql/create_sync_eventos.sql`
- `sync_andamentos_service.py` (`perform_sync`, `_reconcile_related_tables`, `_heal_os_batch`),
  `sync_andamentos_v2_Old.py`, `sync_policy.py` (`decide_related_column`, baseline),
  `sync_os_deletes.py` (`OsDeleteManager`), `monitor_sync_andamentos_service.py`,
  `app/backend/routers/mdb_writer.py` (fila do dual-write, `_fix_ultimo_status_mdb`)
- `app/backend/os_search_indexes_schema.py`, `deploy/scripts/apply_os_search_indexes.py`
  (índices de `tabandamento`)
