# Inventário — onde o client Access grava nas tabelas sincronizadas

**Data:** 2026-11-30
**Base:** exportação de `C:\_SAGRA\Sagra Cliente - OS Atual.mdb` com
`tools/access/ExportarClienteSagra.bas` (34 formulários, 17 módulos, 119 consultas). Os clients
OS `.accdb` e Papelaria `.mdb` seguem a mesma estrutura e a mesma lógica.
**Relacionado:** `docs/PLANO_OTIMIZACAO_SYNC_MDB_MYSQL.md`, seção 5 (abordagem escolhida).
**Status:** análise; nada foi alterado nos clients.

Objetivo: listar **todos** os pontos em que o client grava em `tabAndamento`, `tabProtocolos` ou
`tabDetalhesServico`, e dizer onde chamar a Sub que registra o evento para o sync.

---

## 1. Resumo

- **Nenhuma consulta salva grava nessas tabelas.** As 8 consultas de ação do client mexem em
  deputados, órgãos, mesa, mídia e usuários.
- Toda gravação passa por **código VBA** (DAO `OpenRecordset` + `AddNew`/`Edit`/`Delete`) ou pelo
  **formulário vinculado** `formPrincipalDetalhesSub`. Não há `INSERT`/`UPDATE`/`DELETE` em SQL nem
  `DoCmd.RunSQL`.
- São **13 pontos**, concentrados em poucos lugares:
  - **andamentos:** 4 funções do módulo `funcoesTramitaçao` + 1 evento de `formPrincipalDetalhesSub`;
  - **protocolos/detalhes:** o formulário `formPrincipalDetalhesSub` (todos os caminhos de
    "Salvar") + 4 funções de módulo + 2 botões;
  - **exclusão de OS:** um único ponto (`funcoesDesenv.ComandoSelecionado`, caso `"Excluir"`).
- Como quase toda gravação de andamento também mexe no `UltimoStatus` de outro andamento da mesma
  OS, o evento mais simples e seguro é **"reler a OS inteira"** (`operacao = 'O'`), com a chave
  `Nro/Ano`. Só as exclusões usam evento próprio (`'D'`), para o sync saber com certeza que foi uma
  exclusão e aplicar tombstone e trava de segurança.

## 2. O que adicionar nos clients

O módulo pronto está em **`tools/access/modSagraSync.bas`**, igual nos 3 clients. Só muda a
constante `SAGRA_BANCO` (`"OS_Atual"` ou `"Papelaria"`).

### 2.1 Regra principal: nada aparece para o usuário

- Nenhum `MsgBox` e nenhuma janela. Todo erro é tratado dentro do módulo, guardado para
  diagnóstico (`SagraSyncStatus`, na Janela Imediata) e, se for de envio, na coluna `UltimoErro`
  da fila local.
- As chamadas públicas (`SagraRegistrarOS`, `SagraRegistrarExclusao`) têm tratamento próprio e
  nunca devolvem erro para a rotina do client que as chamou.
- Registrar um evento só grava numa tabela **local** do front-end (medido: menos de 0,01 s). O
  envio ao servidor é **assíncrono**, feito pelo formulário oculto, e não trava a tela mesmo com a
  API fora do ar.
- Se algo falhar (API fora, rede, erro inesperado), o client segue normalmente; o evento fica na
  fila e é reenviado, e a varredura de segurança do sync cobre qualquer perda.
- Para desligar tudo sem tirar as chamadas do código: `SAGRA_ATIVO = False`.

### 2.2 O que o módulo cria e como funciona

| Peça | Função |
|---|---|
| `tabSyncPendenteLocal` (tabela local, não vinculada) | fila: `Id`, `Guid`, `Banco`, `Tabela`, `Operacao`, `Chave`, `Rotina`, **`Usuario`** (usuário logado no Windows), **`Maquina`** (nome do computador), `AlteradoEm`, `Tentativas`, `UltimoErro`, `EnviadoEm` |
| `frmSagraSync` (formulário oculto) | `Form_Timer` a cada 500 ms: envia os pendentes em lotes de até 50; confere a fila a cada 60 s; após falha espera 5 s, 15 s, 30 s, 60 s e depois 2 min (10 min para erro 4xx, que indica configuração); no fechamento do client, uma última tentativa curta, só se a API estava respondendo |
| `SagraRegistrarOS nro, ano, rotina` | evento `'O'` ("reler a OS") |
| `SagraRegistrarExclusao tabela, chave, rotina` | evento `'D'` |
| `SagraSyncStatus` | diagnóstico na Janela Imediata |
| `SagraSyncTentarAgora` | na Janela Imediata: envia a fila já, sem esperar o intervalo após falha (até 10 min depois de um 4xx) |

Usuário e computador são gravados **no momento da alteração**, em cada evento. Assim, mesmo um
evento que fique na fila e seja enviado depois continua apontando quem fez a alteração e onde.

Os enviados ficam 7 dias na tabela local, para conferência, e depois são apagados na abertura do
client. A rotina `AttachAgain` do client (revincular tabelas) só mexe em tabelas vinculadas e não
afeta a tabela local.

### 2.3 Instalação (no client mestre, com Access completo)

1. `Alt+F11` › Arquivo › Importar arquivo… › `tools/access/modSagraSync.bas`.
2. Ajustar `SAGRA_BANCO`, `SAGRA_URL_EVENTOS` e `SAGRA_TOKEN_CLIENTE`. Com `SAGRA_URL_EVENTOS`
   vazio, o módulo funciona em **modo local**: os eventos só ficam em `tabSyncPendenteLocal`, o que
   serve para testar a cobertura dos pontos antes de o endpoint existir.
3. Na Janela Imediata (`Ctrl+G`): `SagraSyncInstalar` (cria a tabela e o formulário; pode rodar
   de novo sem recriar nada).
4. No `formInicial`, logo depois de `DoCmd.OpenForm "frmAppShutDown", acNormal, , , , acHidden`,
   incluir a linha `SagraSyncIniciar`.
5. Incluir as chamadas da seção 3.
6. Depurar › Compilar (o módulo não depende de referências DAO/MSXML: usa `CreateObject`).

### 2.4 Formato do envio (contrato do endpoint `POST /api/sync/eventos`)

`POST {SAGRA_URL_EVENTOS}` (ex.: `/api/sync/eventos`), cabeçalho `X-Sagra-Cliente: <token>`:

```json
{
  "cliente": {"banco": "OS_Atual", "maquina": "DC-425740", "usuario": "p_918713",
              "arquivo": "Sagra Cliente - OS Atual.mdb", "versao_sync": "1.0.0",
              "enviado_em": "2026-11-30T14:05:03"},
  "eventos": [
    {"guid": "3f796466-e881-4f2a-9314-776d1d4e8368", "banco": "OS_Atual",
     "tabela": "tabProtocolos", "operacao": "O", "chave": "123/2026",
     "rotina": "AdicionarEditarAndamento", "usuario": "p_918713", "maquina": "DC-425740",
     "alterado_em": "2026-11-30T14:05:01", "tentativas": 0}
  ]
}
```

- Resposta `2xx` = lote aceito; o client marca todos como enviados. O endpoint deve ser
  **idempotente pelo `guid`** (reenvio do mesmo evento não duplica) e responder `2xx` mesmo que
  algum evento seja descartado por validação, registrando o descarte no servidor.
- Qualquer outra resposta ou falha de rede: o lote continua pendente e é reenviado depois.
- `usuario`/`maquina` de cada evento vão para as colunas `usuario`/`maquina` de `sync_eventos`
  (plano, seção 5.2). Os do bloco `cliente` são de quem enviou o lote.
- O endpoint deve aceitar só a rede interna (`security/api_auth.py`/nginx) e validar `banco`,
  `tabela`, `operacao` e o formato da `chave`.

**Implementado (0.138.0):** `app/backend/routers/sync_eventos_routes.py`,
`services/sync_eventos_service.py` e `security/sync_eventos_auth.py`; testes em
`tests/test_sync_eventos.py`. Tabela criada em DEV e PROD por `deploy/sql/create_sync_eventos.sql`.

- **Token:** `SAGRA_SYNC_CLIENTE_TOKEN` no `.env` do servidor, com o mesmo valor de
  `SAGRA_TOKEN_CLIENTE` no módulo. Sem o token configurado o endpoint responde `401` (desligado).
- **Rede:** só IP privado/loopback (resolvido como no resto da API, atrás do nginx).
- A liberação fica no `APIAccessMiddleware`, **antes** das regras de `/api/sync/*` (MASTER_IP e
  `503` com `SYNC_ANDAMENTOS_ENABLED=false`); as demais rotas `/api/sync/*` continuam iguais.
- **Respostas:** `200 {"ok":true,"recebidos","gravados","duplicados","descartados"}`;
  `401` token/rede; `422` corpo inválido ou mais de 500 eventos; `503` erro no MySQL (o client
  reenvia). Eventos inválidos (guid, banco, tabela, operação ou chave) são descartados e vão
  para o log da API.
- **Validação da chave:** `Nro/Ano` (`^\d{1,6}/\d{4}$`) para `O` e para `tabProtocolos`/
  `tabDetalhesServico`; `CodStatus` (`^\d{5,12}-\d{1,4}$`) para `tabAndamento` em `I`/`U`/`D`.
- Gravação: `INSERT ... ON DUPLICATE KEY UPDATE id = id` (guid único), `origem='cliente_mdb'`,
  `status='pendente'`. Ainda **não há consumidor**: os eventos se acumulam como auditoria até o
  sincronizador da seção 5.5 do plano.
- URL para o módulo (exata): `https://cgrafsysvm.redecamara.camara.gov.br/sagra/api/sync/eventos`.
  - `http://...` não serve: o nginx responde 301 para https e o `ServerXMLHTTP` não completa
    o POST (no access.log aparece só o 301).
  - `https://10.1.1.73/...` não serve: o certificado não vale para o IP ("O nome do host deste
    certificado não é válido").
  - Teste em 2026-11-30, com o mesmo objeto do módulo: só a URL acima respondeu 200.

### 2.5 Teste feito

O módulo foi testado num `.mdb` vazio de rascunho, com o Access aberto oculto por automação e um
servidor HTTP local no lugar da API. Nenhum client e nenhum banco do SAGRA foram usados. O teste
verificou:

- compilação, instalação e reinstalação;
- fila local (incluindo valor nulo ignorado);
- envio em lote pelo timer, com token, usuário e computador em cada evento, acentos, aspas e barra
  no JSON, e GUIDs únicos;
- resposta 500: o evento continua pendente, conta a tentativa e é reenviado;
- API fora do ar: registrar continua instantâneo e a falha fica registrada;
- envio de um evento registrado logo antes de fechar o client.

## 3. Pontos de chamada

Os números de linha são do **arquivo exportado** (`analise-clients-access/...`), não do editor
VBA. Para achar o ponto no VBA, use o nome do procedimento e o trecho de código citado.

### 3.1 Andamentos (`tabAndamento`)

| # | Onde | O que grava | Chamada | Onde colocar |
|---|---|---|---|---|
| 1 | `funcoesTramitaçao.CriarTramitInicial` | 1º andamento de uma OS nova (`-01`) | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "CriarTramitInicial"` | depois de `rst.Close` (l. 113) |
| 2 | `funcoesTramitaçao.CriarTramitaçao` | "Entregue"/"Cancelado": desmarca `UltimoStatus` do anterior e cria o novo | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "CriarTramitacao"` | depois de `rst.Close` (l. 212) |
| 3 | `funcoesTramitaçao.AdicionarEditarAndamento` | adicionar ou editar andamento, **em laço** para várias OS | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "AdicionarEditarAndamento"` | **dentro** do `For intItem`, depois de `rst.Close` (l. 383) |
| 4 | `funcoesTramitaçao.RemoverAndamento` | exclui o último andamento e marca o anterior como `UltimoStatus` | `SagraRegistrarExclusao "tabAndamento", aApagaCodStatus, "RemoverAndamento"` e `SagraRegistrarOS ...` | depois do bloco `If a > 0 Then ... rst.Update ... End If` (l. 702–706) |
| 5 | `formPrincipalDetalhesSub.cxTramitaçaoObs_Exit` | edita a `Observaçao` do andamento selecionado | `SagraRegistrarOS Me.txtDetNroProtocolo, Me.txtDetAnoProtocolo, "cxTramitacaoObs_Exit"` | depois de `rst.Update` (l. 17018) |

No ponto 5, a rotina regrava a observação **toda vez que o cursor sai da caixa**, mesmo sem
mudança. Vale comparar antes e só gravar e registrar quando o texto mudou:
`If Nz(rst!Observaçao, "") <> Nz(Me.cxTramitaçaoObs, "") Then ... rst.Edit ... rst.Update ... SagraRegistrarOS ... End If`.
Isso também evita gravações desnecessárias no MDB.

### 3.2 Protocolos e detalhes (`tabProtocolos`, `tabDetalhesServico`)

| # | Onde | O que grava | Chamada | Onde colocar |
|---|---|---|---|---|
| 6 | `formPrincipalDetalhesSub` — **criar** `Form_AfterUpdate` | qualquer gravação do registro do formulário (vinculado a `consProtocolosComDetalhes`, que junta Protocolos e Detalhes) | `SagraRegistrarOS Me.txtDetNroProtocolo, Me.txtDetAnoProtocolo, "formPrincipalDetalhesSub"` | procedimento novo |
| 7 | `funcoesGerais.StatusDeProduçao` | `tabProtocolos.ReqLançada`, em laço | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "StatusDeProducao"` | depois de `rst.Update` (l. 45), dentro do laço |
| 8 | `funcoesGerais.ReimprimirOS` | `tabProtocolos.ReimprimirOS`, em laço | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "ReimprimirOS"` | depois de `rst.Update` (l. 130), dentro do laço |
| 9 | `funcoesTramitaçao.alteraCotasGraf` | `tabProtocolos.reqEntregue` | `SagraRegistrarOS nroProt, anoProt, "alteraCotasGraf"` | depois de `rs.Update` (l. 839) |
| 10 | `formPrincipalDetalhesMaquina.botOk_Click` | `tabDetalhesServico.MaquinaLink`, em laço | `SagraRegistrarOS aNroProtocoloLink, aAnoProtocoloLink, "DetalhesMaquina"` | depois de `rst.Update` (l. 464), dentro do laço |
| 11 | `formPrincipalDetalhesAndInicial.botOk_Click` (duplicar/desmembrar) | `AddNew` em `consProtocolosComDetalhes` (cria Protocolo + Detalhes) | já coberto pelo ponto 1: logo depois chama `CriarTramitInicial` com a mesma OS | nenhuma chamada extra |
| 12 | `formCancelamento`, `formConclusao`, `formEntregaDeTrab` | gravam campos de entrega/cancelamento via `SalvaReg` | já cobertos pelo ponto 2: o `botOk_Click` chama `SalvaReg` e logo depois `CriarTramitaçao` | opcional: `Form_AfterUpdate` como no ponto 6 |

Por que o ponto 6 usa `Form_AfterUpdate`:

- O formulário é salvo por vários caminhos: `botSalvarEdiçao_Click`, `SalvarProtocolo`,
  `SalvaReg` (todos com `DoCmd.DoMenuItem ... acSaveRecord`), criação de OS nova, troca de
  registro e fechamento do formulário.
- O `Form_AfterUpdate` dispara **uma vez, depois que o registro foi gravado**, em qualquer desses
  caminhos (inclusive inserção), e **não** dispara quando o `Form_BeforeUpdate` cancela (ex.:
  `bolNaoSalvarPub`, roda do mouse).
- Colocar a chamada em cada caminho de salvar seria mais trabalhoso e mais fácil de esquecer.

### 3.3 Exclusão de OS

| # | Onde | O que grava | Chamada | Onde colocar |
|---|---|---|---|---|
| 13 | `funcoesDesenv.ComandoSelecionado`, `Case "Excluir"` | exclui a OS pela consulta `consProtocolosComDetalhes` | `SagraRegistrarExclusao "tabProtocolos", b & "/" & c, "ExcluirOS"` | depois de `rst.Delete` (l. 300) |

A exclusão é feita sobre a consulta que junta Protocolos, Detalhes e Selecionados. O que de fato
some (só o Protocolo, os dois, e os andamentos por exclusão em cascata) depende das relações
definidas no back-end. O sync deve tratar o evento conferindo cada tabela pela chave e seguir as
regras atuais de exclusão de OS (tombstone, espera, trava de segurança).

## 4. O que não precisa de chamada

- **Tabelas que não são sincronizadas:** `tabProtocolosBloqueados` (trava de edição),
  `tabMidiaDigital`, `tabSelecionados`, `tabDeputados`, `tabOrgaos`, `tabIndicadores`,
  `_tabChecagemInicial`, contatos/tipos de pendência.
- **Leituras:** `NovoProtocolo` (só calcula o próximo número), `VerificarAndamentosDeProtocolo`,
  `ContaRegistros`, `cxListagemAndamento_AfterUpdate`, `Form_Current`, relatórios e
  `modInicializar` (verificação de vínculos).
- **Exportação para Power BI/Excel** (`formPrincipal`, `ExcelExport`): só lê. As tabelas
  `PowerBI ... - tab*` vinculadas (incluindo as de Papelaria Atual/Antiga) não são gravadas por
  nenhum código.
- **`formProtocolosComAndamento` e `formSubProtocolosComAndamento`:** vinculados direto a
  `tabProtocolos`/`tabAndamento` e editáveis, mas **nenhum código ou macro os abre**. Se não são
  usados, remover ou bloquear edição (`AllowEdits/Additions/Deletions = Não`). Se alguém os abre
  pelo painel de navegação, as alterações só chegam pela varredura de segurança.

## 5. Observações que afetam o sync

- **Chave dos andamentos:** o client monta `CodStatus` como `NNNNNAAAA-SS` (ex.: `012342026-03`)
  a partir do último andamento da OS. Duas pessoas criando andamento na mesma OS ao mesmo tempo
  geram o mesmo código; o client já trata isso (erro 3022 → mensagem `EdicaoDuplaPub`). Ou seja, o
  próprio Access impede duplicidade, e o sync pode confiar no `CodStatus` como chave.
- **Data sem hora:** `tabAndamento.Data` recebe só a data (`Format(Date, "dd/mm/yyyy")`); a hora vai
  como texto no começo da `Observaçao` (`"14h05"`). Por isso o sync não consegue ordenar andamentos
  do mesmo dia pela coluna `Data`, e o horário confiável de cada alteração passa a ser o
  `recebido_em` do evento.
- **Índice em `(NroProtocoloLink, AnoProtocoloLink)`:** com eventos `'O'`, o sync lê os andamentos
  de uma OS por `(Nro, Ano)`. Esse índice (item 2.1 do plano) passa a ser o que mais importa para a
  velocidade de leitura.
- **Vínculos:** este client também está vinculado à produção (`\\redecamara\...`). Para a POC,
  revincular as tabelas em `C:\_SAGRA` antes de testar (alerta do plano, item 2.5 da seção 2).

## 6. Ordem sugerida para a POC

1. Instalar `modSagraSync` (seção 2.3) numa cópia do client OS revinculada a `C:\_SAGRA`,
   primeiro em modo local (`SAGRA_URL_EVENTOS` vazio).
2. Começar pelos pontos 3 (`AdicionarEditarAndamento`) e 6 (`Form_AfterUpdate`): juntos cobrem a
   maior parte das alterações do dia a dia.
3. Depois, os pontos 1, 2, 4 e 5 (demais andamentos), 7–10 (campos de protocolo/detalhes) e 13
   (exclusão).
4. Testar com o sync em modo sombra: cada ação no client deve gerar um evento, e a varredura de
   segurança não deve encontrar alteração sem evento.
5. Replicar o mesmo módulo nos clients OS `.accdb` e Papelaria `.mdb` (só muda `SAGRA_BANCO`) e
   conferir, numa exportação rápida de cada um, se os 13 pontos estão nos mesmos procedimentos.
