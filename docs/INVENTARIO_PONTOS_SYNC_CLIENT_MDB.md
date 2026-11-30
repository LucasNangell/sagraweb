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

### 2.1 Um módulo novo, `modSagraSync`, igual nos 3 clients

Só a constante do banco muda de um client para o outro.

```vba
Option Compare Database
Option Explicit

Public Const SAGRA_BANCO As String = "OS_Atual"      ' no client da Papelaria: "Papelaria"

' Registra "a OS mudou": o sync relê Protocolo, Detalhes e Andamentos dessa OS no MDB.
Public Sub SagraRegistrarOS(ByVal nro As Variant, ByVal ano As Variant, ByVal rotina As String)
    SagraRegistrar "tabProtocolos", "O", nro & "/" & ano, rotina
End Sub

' Registra uma exclusão (andamento ou OS).
Public Sub SagraRegistrarExclusao(ByVal tabela As String, ByVal chave As String, ByVal rotina As String)
    SagraRegistrar tabela, "D", chave, rotina
End Sub
```

`SagraRegistrar` é a Sub da seção 5.3 do plano. Ela grava o evento na tabela local
`tabSyncPendenteLocal` e **não envia na hora**: só liga um aviso para o formulário oculto do
item 2.2. Isso importa porque várias rotinas gravam dentro de laços (ex.: alterar o andamento de
um grupo de OS no `formPrincipalAuxiliar`), e uma chamada HTTP por OS deixaria a tela lenta.
`rotina` (ex.: `"AdicionarEditarAndamento"`) vai no campo `campos`/auditoria e ajuda a depurar.

### 2.2 Um formulário oculto, `frmSagraSync`, para o envio

- Aberto oculto no `formInicial`, ao lado da linha que já abre o `frmAppShutDown`
  (`DoCmd.OpenForm "frmAppShutDown", acNormal, , , , acHidden`).
- `Form_Timer` com `TimerInterval` curto (ex.: 500 ms): se houver eventos pendentes, envia todos
  de uma vez; a cada ~60 s tenta de novo o que falhou; no `Form_Unload`, faz uma última tentativa.
- **Não reaproveitar o `frmAppShutDown`:** o timer dele roda a cada 10 min (valor em
  `_tabChecagemInicial.CheckTimer`) e controla o desligamento por manutenção.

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

1. Criar `modSagraSync`, `tabSyncPendenteLocal` e `frmSagraSync` numa cópia do client OS
   revinculada a `C:\_SAGRA`.
2. Começar pelos pontos 3 (`AdicionarEditarAndamento`) e 6 (`Form_AfterUpdate`): juntos cobrem a
   maior parte das alterações do dia a dia.
3. Depois, os pontos 1, 2, 4 e 5 (demais andamentos), 7–10 (campos de protocolo/detalhes) e 13
   (exclusão).
4. Testar com o sync em modo sombra: cada ação no client deve gerar um evento, e a varredura de
   segurança não deve encontrar alteração sem evento.
5. Replicar o mesmo módulo nos clients OS `.accdb` e Papelaria `.mdb` (só muda `SAGRA_BANCO`) e
   conferir, numa exportação rápida de cada um, se os 13 pontos estão nos mesmos procedimentos.
