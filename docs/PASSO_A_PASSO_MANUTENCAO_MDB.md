# Passo a passo — Compactar e criar índices nos MDBs "Atual"

**Para quem:** administrador do SAGRA, executando manualmente.
**Quando:** numa janela **sem ninguém usando o Access nem a web**, por exemplo depois do expediente
ou no fim de semana.
**Duração estimada:** 20–30 min para os dois arquivos.
**Base:** `docs/PLANO_OTIMIZACAO_SYNC_MDB_MYSQL.md` (rev. 4, itens 2.1/2.2) e
`docs/PLANO_SYNC_ORIENTADO_A_EVENTOS.md` (seção 5, janela de manutenção).

Arquivos (no share `\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2`):

| Arquivo | Tamanho medido em 2026-11-30 |
|---|---:|
| `Sagra Base - OS Atual.mdb` | 103 MB (dados de ~70 MB) |
| `Sagra Base - Papelaria Atual.mdb` | 89 MB |

O que será feito em cada arquivo:

1. criar 2 índices em `tabAndamento`;
2. compactar e reparar.

Nenhum dado é alterado. Os índices não mudam formulários, consultas ou relações.

---

## 1. Antes da janela

1. Avise os usuários do horário (Access e web).
2. Separe uma pasta de backup com espaço livre para ~200 MB, por exemplo
   `D:\Backup_MDB\2026-12-xx\`, de preferência fora do share.

## 2. Parar quem acessa os MDBs (no servidor CGrafSysVM, PowerShell como administrador)

Pare primeiro o watchdog. Se ele continuar ativo, ele reinicia o sync assim que ele parar.

```powershell
Stop-Service SAGRA-SystemWatchdog
```

```powershell
Stop-Service SAGRA-MonitorSyncAndamentos
```

```powershell
Stop-Service SAGRA-SyncAndamentos
```

Confira que os três estão parados:

```powershell
Get-Service SAGRA-SystemWatchdog, SAGRA-MonitorSyncAndamentos, SAGRA-SyncAndamentos | Format-Table Name, Status
```

A API web continua no ar. **Durante a janela, ninguém deve gravar nada pela web**: com o MDB
aberto em modo exclusivo, a gravação no Access (dual-write) falha e fica só na fila em memória
da API.

## 3. Confirmar que ninguém está com o arquivo aberto

Na pasta do share, **não pode existir** o arquivo `.ldb` com o mesmo nome do banco:

- `Sagra Base - OS Atual.ldb`
- `Sagra Base - Papelaria Atual.ldb`

```powershell
Get-ChildItem "\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2\*.ldb"
```

Se aparecer algum `.ldb`:

- abra-o no Bloco de Notas: ele lista os nomes das máquinas conectadas;
- peça para fecharem o Access e espere o `.ldb` sumir;
- não apague o `.ldb` à mão enquanto houver alguém conectado.

## 4. Backup (obrigatório)

Copie os dois arquivos para a pasta de backup e confira se o tamanho da cópia é igual ao do
original:

```powershell
$origem = "\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2"; $destino = "D:\Backup_MDB\$(Get-Date -Format yyyy-MM-dd_HHmm)"; New-Item -ItemType Directory -Force $destino | Out-Null; Copy-Item "$origem\Sagra Base - OS Atual.mdb", "$origem\Sagra Base - Papelaria Atual.mdb" $destino; Get-ChildItem $origem\*.mdb, $destino\*.mdb | Format-Table FullName, Length
```

**Não continue se a cópia falhar ou se os tamanhos forem diferentes.**

## 5. Para cada arquivo (primeiro OS Atual, depois Papelaria Atual)

### 5.1 Abrir em modo exclusivo

1. Abra o Microsoft Access, **sem** abrir pelo cliente SAGRA.
2. **Arquivo → Abrir → Procurar** e selecione o `.mdb` no share.
3. Na seta ao lado do botão **Abrir**, escolha **Abrir Exclusivo**.
4. Se aparecer o aviso de segurança, clique em **Habilitar Conteúdo**.

### 5.2 Anotar as contagens (para conferir no fim)

1. **Criar → Design da Consulta**, feche a janela de tabelas e clique em **Modo SQL**.
2. Cole e execute (**Executar**, ícone `!`), uma consulta de cada vez, anotando o resultado:

```sql
SELECT COUNT(*) AS andamentos FROM tabAndamento;
```

```sql
SELECT COUNT(*) AS protocolos FROM tabProtocolos;
```

```sql
SELECT COUNT(*) AS detalhes FROM tabDetalhesServico;
```

Valores de referência em 2026-11-30:

| | OS Atual | Papelaria |
|---|---:|---:|
| andamentos | 86.027 | 55.706 |
| protocolos | 6.586 | 4.447 |
| detalhes | 6.586 | 4.414 |

Os seus números serão maiores (houve lançamentos depois). O importante é anotá-los agora.

### 5.3 Conferir que os índices ainda não existem

1. Abra `tabAndamento` em **Modo Design** e clique em **Índices** (faixa Design).
2. Hoje devem aparecer só a chave primária (`CodStatus`) e os índices de `SetorLink` e
   `SituacaoLink`.
3. Se `idxData` ou `idxOS` já existirem, pule a criação do que existir.
4. Feche o Modo Design **sem alterar nada** (se perguntar, responda **Não** para salvar).

### 5.4 Criar os 2 índices

No **Modo SQL** de uma consulta nova, execute **uma instrução por vez**:

```sql
CREATE INDEX idxData ON tabAndamento ([Data]);
```

```sql
CREATE INDEX idxOS ON tabAndamento (NroProtocoloLink, AnoProtocoloLink);
```

- Cada uma leva poucos segundos. O Access não mostra mensagem de sucesso, só de erro.
- Erro "o índice já existe": tudo bem, ele já estava criado.
- Qualquer outro erro: pare, feche o Access e veja a seção 7.
- Feche a consulta **sem salvar**.

Confira de novo em **tabAndamento → Modo Design → Índices**: devem aparecer `idxData` (campo
`Data`) e `idxOS` (campos `NroProtocoloLink` e `AnoProtocoloLink`), os dois com **Exclusivo =
Não**. Feche sem salvar alterações.

### 5.5 Compactar e reparar

1. **Ferramentas de Banco de Dados → Compactar e Reparar Banco de Dados**.
2. Aguarde: o Access fecha e reabre o arquivo. Não interrompa e não feche o Access nessa hora.

### 5.6 Conferir

1. Rode de novo as 3 contagens da 5.2: devem ser **idênticas** às anotadas.
2. Abra `tabAndamento` em Modo Design → Índices: `idxData` e `idxOS` continuam lá.
3. Feche o Access e confira que o `.ldb` sumiu da pasta.
4. Veja o novo tamanho. O OS Atual deve cair bem abaixo de 103 MB, perto de 70–80 MB.

```powershell
Get-ChildItem "\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2\Sagra Base - * Atual.mdb" | Format-Table Name, Length
```

Repita a seção 5 inteira com o outro arquivo.

## 6. Religar os serviços (no servidor)

```powershell
Start-Service SAGRA-SyncAndamentos
```

```powershell
Start-Service SAGRA-MonitorSyncAndamentos
```

```powershell
Start-Service SAGRA-SystemWatchdog
```

Depois de 1–2 minutos, confira:

- serviços `Running`;
- no log do sync, ciclos completos sem `[ABORT]`;
- um andamento de teste lançado no Access aparece na web.

```powershell
Get-Service SAGRA-SystemWatchdog, SAGRA-MonitorSyncAndamentos, SAGRA-SyncAndamentos | Format-Table Name, Status
```

Avise os usuários que o sistema está liberado.

## 7. Se algo der errado

1. Não tente consertar com o arquivo aberto por usuários: mantenha os serviços parados.
2. Feche o Access.
3. Renomeie o arquivo com problema (ex.: `Sagra Base - OS Atual.mdb.com-problema`) e copie de
   volta a cópia da seção 4 com o nome original.
4. Confira as contagens (5.2) na cópia restaurada e religue os serviços (seção 6).
5. Guarde o arquivo com problema para análise.

Erros comuns:

| Mensagem | O que fazer |
|---|---|
| "O arquivo já está em uso" / "Você não tem acesso exclusivo" | alguém ainda está conectado (veja o `.ldb`) ou um serviço não parou |
| "Não é possível bloquear o arquivo" | falta permissão de gravação na pasta: o Access precisa criar o `.ldb` e um arquivo temporário ao compactar |
| Compactação interrompida (rede caiu) | restaure a cópia de backup (passo 3 acima) |

## 8. Depois

- Repetir **Compactar e Reparar** periodicamente (sugestão: 1 vez por mês) seguindo as seções
  1–4, 5.1, 5.2, 5.5, 5.6 e 6. Os índices não precisam ser recriados.
- Os índices aceleram as telas do Access que listam os andamentos de uma OS, a gravação de
  `UltimoStatus` feita pelo sync e as varreduras de segurança do plano de eventos.
