Attribute VB_Name = "modSagraSync"
Option Compare Database
Option Explicit

' ============================================================================
' modSagraSync - registro de alteracoes do client Access para o sync SAGRA
'
' O client continua gravando no MDB como sempre. Depois de cada gravacao nas
' tabelas sincronizadas, o codigo chama SagraRegistrarOS (ou
' SagraRegistrarExclusao). O evento vai para a tabela LOCAL
' tabSyncPendenteLocal e o formulario oculto frmSagraSync envia os pendentes
' para a API do SAGRA, em lote e sem travar a tela. Se a rede ou a API
' estiverem fora, os eventos ficam na fila local e sao reenviados depois.
'
' Instalacao (uma vez, no client mestre, com Access completo):
'   1. Alt+F11 > Arquivo > Importar arquivo... > modSagraSync.bas
'   2. Ajustar SAGRA_BANCO e SAGRA_URL_EVENTOS abaixo.
'   3. Janela Imediata (Ctrl+G):  SagraSyncInstalar
'      (cria a tabela local e o formulario frmSagraSync)
'   4. No formInicial, logo apos a linha
'        DoCmd.OpenForm "frmAppShutDown", acNormal, , , , acHidden
'      incluir:
'        SagraSyncIniciar
'   5. Incluir as chamadas nos pontos de gravacao
'      (docs/INVENTARIO_PONTOS_SYNC_CLIENT_MDB.md, secao 3).
'
' Diagnostico: Janela Imediata  ->  SagraSyncStatus
' Tentar enviar ja (sem esperar):   SagraSyncTentarAgora
'
' Regra deste modulo: NADA aparece para o usuario. Nenhum MsgBox; todo erro e
' tratado aqui, guardado em mUltimoErro (ver SagraSyncStatus) e, se for de
' envio, na coluna UltimoErro da fila. Se algo falhar, o client segue normal e
' a varredura de seguranca do sync cobre o evento perdido.
'
' Nao depende das referencias DAO/MSXML: usa CreateObject e constantes
' numericas. Todos os erros sao tratados aqui dentro; nenhuma chamada deste
' modulo interrompe o usuario ou a rotina que chamou.
' ============================================================================

' ---------------------------------------------------------- configuracao ---

' Banco deste client: "OS_Atual" no client de OS, "Papelaria" no client da Papelaria.
Public Const SAGRA_BANCO As String = "OS_Atual"

' Endereco do endpoint que recebe os eventos. Vazio = MODO LOCAL: os eventos
' so ficam em tabSyncPendenteLocal (bom para testar a cobertura antes de o
' endpoint existir).
'   DEV:      "http://127.0.0.1:8001/api/sync/eventos"
'   Producao: "https://cgrafsysvm.redecamara.camara.gov.br/sagra/api/sync/eventos"
'   Use https e o NOME do servidor. http:// recebe 301 do nginx e o envio nao
'   chega; https://10.1.1.73 falha porque o certificado nao vale para o IP.
Public Const SAGRA_URL_EVENTOS As String = ""

' Identifica o client na API. Nao e senha de banco: so permite enviar eventos.
Public Const SAGRA_TOKEN_CLIENTE As String = ""

' Liga/desliga todo o registro sem tirar as chamadas do codigo.
Public Const SAGRA_ATIVO As Boolean = True

Public Const SAGRA_SYNC_VERSAO As String = "1.0.0"

' ------------------------------------------------------------- internos ---

Private Const TABELA_LOCAL As String = "tabSyncPendenteLocal"
Private Const FORM_SYNC As String = "frmSagraSync"
Private Const TICK_MS As Long = 500            ' intervalo do timer do frmSagraSync
Private Const LOTE_MAX As Long = 50            ' eventos por envio
Private Const TIMEOUT_SEG As Long = 10         ' envio sem resposta e abortado
Private Const VERIFICAR_SEG As Long = 60       ' confere a fila mesmo sem aviso
Private Const MANTER_ENVIADOS_DIAS As Long = 7 ' historico local para conferencia

' DAO (valores fixos, para nao depender da referencia)
Private Const DB_OPEN_DYNASET As Long = 2
Private Const DB_APPEND_ONLY As Long = 8
Private Const DB_FAIL_ON_ERROR As Long = 128
Private Const DB_LONG As Long = 4
Private Const DB_DATE As Long = 8
Private Const DB_TEXT As Long = 10
Private Const DB_AUTO_INCR As Long = 16

Private Type SAGRA_GUID
    D1 As Long
    D2 As Integer
    D3 As Integer
    D4(0 To 7) As Byte
End Type

#If VBA7 Then
    Private Declare PtrSafe Function CoCreateGuid Lib "ole32" (ByRef g As SAGRA_GUID) As Long
#Else
    Private Declare Function CoCreateGuid Lib "ole32" (ByRef g As SAGRA_GUID) As Long
#End If

Private mPendente As Boolean        ' ha evento novo para enviar
Private mHttp As Object             ' envio em andamento (Nothing = ocioso)
Private mLoteIds As String          ' Ids do lote em envio
Private mLoteQtd As Long
Private mEnvioInicio As Date
Private mProximaTentativa As Date   ' espera apos falha
Private mProximaVerificacao As Date
Private mFalhas As Long
Private mUltimoErro As String

' ============================================================ registrar ===

' "A OS mudou": o sync rele Protocolo, Detalhes e Andamentos dessa OS no MDB.
Public Sub SagraRegistrarOS(ByVal nro As Variant, ByVal ano As Variant, ByVal rotina As String)
    On Error GoTo Falha
    If IsNull(nro) Or IsNull(ano) Then Exit Sub
    If Len(Trim$(nro & "")) = 0 Or Len(Trim$(ano & "")) = 0 Then Exit Sub
    SagraRegistrar "tabProtocolos", "O", Trim$(nro & "") & "/" & Trim$(ano & ""), rotina
    Exit Sub
Falha:
    mUltimoErro = "RegistrarOS: " & Err.Number & " - " & Err.Description
    Err.Clear
End Sub

' Exclusao de um andamento (chave = CodStatus) ou de uma OS (tabela = "tabProtocolos", chave = "Nro/Ano").
Public Sub SagraRegistrarExclusao(ByVal tabela As String, ByVal chave As Variant, ByVal rotina As String)
    On Error GoTo Falha
    If IsNull(chave) Then Exit Sub
    If Len(Trim$(chave & "")) = 0 Then Exit Sub
    SagraRegistrar tabela, "D", Trim$(chave & ""), rotina
    Exit Sub
Falha:
    mUltimoErro = "RegistrarExclusao: " & Err.Number & " - " & Err.Description
    Err.Clear
End Sub

' Grava o evento na fila local. Rapido (tabela local) e nunca gera erro para quem chamou.
Public Sub SagraRegistrar(ByVal tabela As String, ByVal operacao As String, _
                          ByVal chave As String, ByVal rotina As String)
    On Error GoTo Falha
    If Not SAGRA_ATIVO Then Exit Sub

    Dim rs As Object
    Set rs = CurrentDb.OpenRecordset(TABELA_LOCAL, DB_OPEN_DYNASET, DB_APPEND_ONLY)
    rs.AddNew
    rs.Fields("Guid").Value = NovoGuid()
    rs.Fields("Banco").Value = SAGRA_BANCO
    rs.Fields("Tabela").Value = Left$(tabela, 40)
    rs.Fields("Operacao").Value = Left$(operacao, 1)
    rs.Fields("Chave").Value = Left$(chave, 40)
    rs.Fields("Rotina").Value = Left$(rotina, 60)
    rs.Fields("Usuario").Value = Left$(Environ$("USERNAME"), 64)      ' usuario logado no Windows
    rs.Fields("Maquina").Value = Left$(Environ$("COMPUTERNAME"), 64)  ' computador onde a alteracao foi feita
    rs.Fields("AlteradoEm").Value = Now()
    rs.Fields("Tentativas").Value = 0
    rs.Update
    rs.Close
    Set rs = Nothing

    mPendente = True
    Exit Sub
Falha:
    mUltimoErro = "Registrar: " & Err.Number & " - " & Err.Description
    Debug.Print "[SagraSync] " & mUltimoErro
    On Error Resume Next
    If Not rs Is Nothing Then rs.Close
    Err.Clear
End Sub

' ============================================================== iniciar ===

' Chamar uma vez na abertura do client (formInicial).
Public Sub SagraSyncIniciar()
    On Error GoTo Falha
    If Not SAGRA_ATIVO Then Exit Sub
    If Not ObjetoExiste(FORM_SYNC, True) Or Not ObjetoExiste(TABELA_LOCAL, False) Then
        mUltimoErro = "Iniciar: rode SagraSyncInstalar (tabela ou formulario ausente)"
        Debug.Print "[SagraSync] " & mUltimoErro
        Exit Sub
    End If

    CurrentDb.Execute "DELETE FROM " & TABELA_LOCAL & _
        " WHERE EnviadoEm Is Not Null AND EnviadoEm < Now() - " & MANTER_ENVIADOS_DIAS, DB_FAIL_ON_ERROR

    mPendente = True   ' pode haver eventos de sessoes anteriores
    If Not CurrentProject.AllForms(FORM_SYNC).IsLoaded Then
        DoCmd.OpenForm FORM_SYNC, acNormal, , , , acHidden
    End If
    Exit Sub
Falha:
    mUltimoErro = "Iniciar: " & Err.Number & " - " & Err.Description
    Debug.Print "[SagraSync] " & mUltimoErro
End Sub

' ================================================================ envio ===

' Chamado pelo Form_Timer do frmSagraSync. Nunca bloqueia: o envio e assincrono
' e a resposta e conferida nos proximos ticks.
Public Sub SagraSyncTick()
    On Error GoTo Falha
    If Not SAGRA_ATIVO Then Exit Sub

    If Not mHttp Is Nothing Then
        ConferirEnvio
        Exit Sub
    End If

    If Len(SAGRA_URL_EVENTOS) = 0 Then Exit Sub      ' modo local
    If Now() < mProximaTentativa Then Exit Sub       ' aguardando apos falha

    If Not mPendente Then
        If Now() < mProximaVerificacao Then Exit Sub
        mProximaVerificacao = DateAdd("s", VERIFICAR_SEG, Now())
        mPendente = (DCount("*", TABELA_LOCAL, "EnviadoEm Is Null") > 0)
        If Not mPendente Then Exit Sub
    End If

    IniciarEnvio
    Exit Sub
Falha:
    RegistrarFalha "Tick: " & Err.Number & " - " & Err.Description
End Sub

' Chamado no Form_Unload do frmSagraSync (fechamento do client): uma ultima
' tentativa, sincrona e curta. O que nao for enviado fica para a proxima abertura.
Public Sub SagraSyncAoFechar()
    On Error Resume Next
    If Not mHttp Is Nothing Then mHttp.abort
    Set mHttp = Nothing
    If Not SAGRA_ATIVO Or Len(SAGRA_URL_EVENTOS) = 0 Then Exit Sub
    If mFalhas > 0 Then Exit Sub   ' API falhando: nao atrasar o fechamento; envia na proxima abertura

    Dim json As String, ids As String, n As Long, http As Object, st As Long
    n = MontarLote(json, ids)
    If Err.Number <> 0 Or n = 0 Then Exit Sub
    Set http = CriarHttp()
    http.setTimeouts 1000, 1000, 2000, 2000
    http.Open "POST", SAGRA_URL_EVENTOS, False
    PrepararCabecalhos http
    http.send json
    If Err.Number <> 0 Then Exit Sub
    st = http.Status
    ' Nao testar http.Status direto no If: com Resume Next, erro na condicao entra no Then.
    If Err.Number <> 0 Then Exit Sub
    If st >= 200 And st < 300 Then MarcarEnviados ids
    Err.Clear
End Sub

Private Sub IniciarEnvio()
    Dim json As String
    mLoteQtd = MontarLote(json, mLoteIds)
    If mLoteQtd = 0 Then
        mPendente = False
        Exit Sub
    End If

    Set mHttp = CriarHttp()
    mHttp.Open "POST", SAGRA_URL_EVENTOS, True
    PrepararCabecalhos mHttp
    mEnvioInicio = Now()
    mHttp.send json
End Sub

Private Sub ConferirEnvio()
    Dim estado As Long, status As Long

    estado = mHttp.readyState
    If estado <> 4 Then
        If DateDiff("s", mEnvioInicio, Now()) > TIMEOUT_SEG Then
            On Error Resume Next
            mHttp.abort
            On Error GoTo 0
            Set mHttp = Nothing
            ConcluirFalha "sem resposta em " & TIMEOUT_SEG & " s", 0
        End If
        Exit Sub
    End If

    On Error Resume Next
    status = mHttp.Status          ' falha de rede gera erro aqui
    If Err.Number <> 0 Then
        status = 0
        mUltimoErro = Err.Description
        Err.Clear
    End If
    On Error GoTo 0

    If status >= 200 And status < 300 Then
        Set mHttp = Nothing
        MarcarEnviados mLoteIds
        mFalhas = 0
        mProximaTentativa = 0
        mUltimoErro = ""
        mPendente = (mLoteQtd >= LOTE_MAX)   ' pode haver mais na fila
    Else
        Dim detalhe As String
        If status > 0 Then detalhe = "HTTP " & status & " " & Left$(RespostaTexto(mHttp), 200) Else detalhe = "falha de rede: " & mUltimoErro
        Set mHttp = Nothing
        ConcluirFalha detalhe, status
    End If
End Sub

Private Sub ConcluirFalha(ByVal detalhe As String, ByVal status As Long)
    On Error Resume Next
    CurrentDb.Execute "UPDATE " & TABELA_LOCAL & " SET Tentativas = Tentativas + 1, UltimoErro = '" & _
        Replace(Left$(detalhe, 250), "'", "''") & "' WHERE Id IN (" & mLoteIds & ")", DB_FAIL_ON_ERROR
    On Error GoTo 0
    mFalhas = mFalhas + 1
    If status >= 400 And status < 500 Then
        ' configuracao/validacao (token, URL, formato): repetir logo nao resolve
        mProximaTentativa = DateAdd("s", 600, Now())
    Else
        mProximaTentativa = DateAdd("s", AtrasoSeg(mFalhas), Now())
    End If
    mUltimoErro = detalhe
    Debug.Print "[SagraSync] envio falhou (" & mFalhas & "): " & detalhe
End Sub

Private Sub RegistrarFalha(ByVal detalhe As String)
    On Error Resume Next
    If Not mHttp Is Nothing Then mHttp.abort
    Set mHttp = Nothing
    mFalhas = mFalhas + 1
    mProximaTentativa = DateAdd("s", AtrasoSeg(mFalhas), Now())
    mUltimoErro = detalhe
    Debug.Print "[SagraSync] " & detalhe
End Sub

Private Function AtrasoSeg(ByVal falhas As Long) As Long
    Select Case falhas
        Case 1: AtrasoSeg = 5
        Case 2: AtrasoSeg = 15
        Case 3: AtrasoSeg = 30
        Case 4: AtrasoSeg = 60
        Case Else: AtrasoSeg = 120
    End Select
End Function

' Monta o JSON do proximo lote e devolve a quantidade de eventos.
Private Function MontarLote(ByRef json As String, ByRef ids As String) As Long
    Dim rs As Object, n As Long, eventos As String
    ids = ""
    Set rs = CurrentDb.OpenRecordset("SELECT TOP " & LOTE_MAX & " * FROM " & TABELA_LOCAL & _
        " WHERE EnviadoEm Is Null ORDER BY Id", DB_OPEN_DYNASET)
    Do While Not rs.EOF
        If n > 0 Then eventos = eventos & ",": ids = ids & ","
        eventos = eventos & "{""guid"":" & J(rs.Fields("Guid").Value) & _
            ",""banco"":" & J(rs.Fields("Banco").Value) & _
            ",""tabela"":" & J(rs.Fields("Tabela").Value) & _
            ",""operacao"":" & J(rs.Fields("Operacao").Value) & _
            ",""chave"":" & J(rs.Fields("Chave").Value) & _
            ",""rotina"":" & J(rs.Fields("Rotina").Value) & _
            ",""usuario"":" & J(rs.Fields("Usuario").Value) & _
            ",""maquina"":" & J(rs.Fields("Maquina").Value) & _
            ",""alterado_em"":" & J(DataIso(rs.Fields("AlteradoEm").Value)) & _
            ",""tentativas"":" & Nz(rs.Fields("Tentativas").Value, 0) & "}"
        ids = ids & rs.Fields("Id").Value
        n = n + 1
        rs.MoveNext
    Loop
    rs.Close

    If n > 0 Then
        json = "{""cliente"":{""banco"":" & J(SAGRA_BANCO) & _
            ",""maquina"":" & J(Environ$("COMPUTERNAME")) & _
            ",""usuario"":" & J(Environ$("USERNAME")) & _
            ",""arquivo"":" & J(CurrentProject.Name) & _
            ",""versao_sync"":" & J(SAGRA_SYNC_VERSAO) & _
            ",""enviado_em"":" & J(DataIso(Now())) & "}" & _
            ",""eventos"":[" & eventos & "]}"
    End If
    MontarLote = n
End Function

Private Sub MarcarEnviados(ByVal ids As String)
    If Len(ids) = 0 Then Exit Sub
    CurrentDb.Execute "UPDATE " & TABELA_LOCAL & " SET EnviadoEm = Now(), UltimoErro = Null" & _
        " WHERE Id IN (" & ids & ")", DB_FAIL_ON_ERROR
End Sub

Private Function CriarHttp() As Object
    Dim http As Object
    Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
    http.setTimeouts 2000, 2000, 5000, 8000   ' resolver, conectar, enviar, receber (ms)
    Set CriarHttp = http
End Function

Private Sub PrepararCabecalhos(ByVal http As Object)
    http.setRequestHeader "Content-Type", "application/json; charset=utf-8"
    If Len(SAGRA_TOKEN_CLIENTE) > 0 Then http.setRequestHeader "X-Sagra-Cliente", SAGRA_TOKEN_CLIENTE
End Sub

Private Function RespostaTexto(ByVal http As Object) As String
    On Error Resume Next
    RespostaTexto = http.responseText
End Function

' ========================================================== diagnostico ===

' Na Janela Imediata: forca nova tentativa agora (zera a espera apos falha).
' Depois, confira com SagraSyncStatus em alguns segundos.
Public Sub SagraSyncTentarAgora()
    On Error GoTo Falha
    mFalhas = 0
    mProximaTentativa = 0
    mProximaVerificacao = 0
    mPendente = True
    If Not CurrentProject.AllForms(FORM_SYNC).IsLoaded Then SagraSyncIniciar
    SagraSyncTick
    Debug.Print "[SagraSync] nova tentativa iniciada" & _
        IIf(Len(SAGRA_URL_EVENTOS) = 0, " (modo local: SAGRA_URL_EVENTOS vazio, nada e enviado)", "")
    Exit Sub
Falha:
    mUltimoErro = "TentarAgora: " & Err.Number & " - " & Err.Description
    Debug.Print "[SagraSync] " & mUltimoErro
End Sub

' Janela Imediata: SagraSyncStatus
Public Sub SagraSyncStatus()
    On Error Resume Next
    Debug.Print String$(60, "-")
    Debug.Print "SagraSync " & SAGRA_SYNC_VERSAO & "  banco=" & SAGRA_BANCO & "  ativo=" & SAGRA_ATIVO
    Debug.Print "URL: " & IIf(Len(SAGRA_URL_EVENTOS) = 0, "(vazia - MODO LOCAL, nada e enviado)", SAGRA_URL_EVENTOS)
    Debug.Print "Tabela local: " & IIf(ObjetoExiste(TABELA_LOCAL, False), "ok", "AUSENTE")
    Debug.Print "Formulario:   " & IIf(ObjetoExiste(FORM_SYNC, True), _
        IIf(CurrentProject.AllForms(FORM_SYNC).IsLoaded, "ok (aberto)", "ok (FECHADO - SagraSyncIniciar)"), "AUSENTE")
    Debug.Print "Pendentes:    " & DCount("*", TABELA_LOCAL, "EnviadoEm Is Null")
    Debug.Print "Enviados:     " & DCount("*", TABELA_LOCAL, "EnviadoEm Is Not Null") & _
        " (ultimos " & MANTER_ENVIADOS_DIAS & " dias)"
    Debug.Print "Envio em andamento: " & IIf(mHttp Is Nothing, "nao", "sim")
    Debug.Print "Falhas seguidas: " & mFalhas & IIf(mProximaTentativa > Now(), _
        "  (proxima tentativa " & Format$(mProximaTentativa, "hh:nn:ss") & ")", "")
    Debug.Print "Ultimo erro: " & IIf(Len(mUltimoErro) = 0, "-", mUltimoErro)
End Sub

' ============================================================ instalacao ===

' Cria a tabela local e o formulario oculto. Pode rodar de novo: nao recria o que ja existe.
' O resultado aparece na Janela Imediata (nenhuma mensagem na tela).
Public Sub SagraSyncInstalar()
    On Error GoTo Falha
    Dim msg As String

    If ObjetoExiste(TABELA_LOCAL, False) Then
        msg = msg & "Tabela " & TABELA_LOCAL & " ja existia" & AtualizarTabelaLocal() & "." & vbCrLf
    Else
        CriarTabelaLocal
        msg = msg & "Tabela " & TABELA_LOCAL & " criada." & vbCrLf
    End If

    If ObjetoExiste(FORM_SYNC, True) Then
        msg = msg & "Formulario " & FORM_SYNC & " ja existia." & vbCrLf
    Else
        CriarFormSync
        msg = msg & "Formulario " & FORM_SYNC & " criado." & vbCrLf
    End If

    mUltimoErro = ""
    Debug.Print "[SagraSync] " & Replace(msg, vbCrLf, " ")
    Debug.Print "[SagraSync] Falta incluir SagraSyncIniciar no formInicial (logo apos abrir o frmAppShutDown) e as chamadas nos pontos de gravacao."
    Exit Sub
Falha:
    mUltimoErro = "Instalar: " & Err.Number & " - " & Err.Description
    Debug.Print "[SagraSync] " & mUltimoErro
End Sub

' Para testes automatizados: ultimo erro registrado.
Public Function SagraSyncUltimoErro() As String
    SagraSyncUltimoErro = mUltimoErro
End Function

Private Sub CriarTabelaLocal()
    Dim db As Object, td As Object, fld As Object, idx As Object
    Set db = CurrentDb
    Set td = db.CreateTableDef(TABELA_LOCAL)

    Set fld = td.CreateField("Id", DB_LONG)
    fld.Attributes = fld.Attributes Or DB_AUTO_INCR
    td.Fields.Append fld
    td.Fields.Append CampoTexto(td, "Guid", 36)
    td.Fields.Append CampoTexto(td, "Banco", 20)
    td.Fields.Append CampoTexto(td, "Tabela", 40)
    td.Fields.Append CampoTexto(td, "Operacao", 1)
    td.Fields.Append CampoTexto(td, "Chave", 40)
    td.Fields.Append CampoTexto(td, "Rotina", 60)
    td.Fields.Append CampoTexto(td, "Usuario", 64)
    td.Fields.Append CampoTexto(td, "Maquina", 64)
    td.Fields.Append td.CreateField("AlteradoEm", DB_DATE)
    Set fld = td.CreateField("Tentativas", DB_LONG)
    fld.DefaultValue = "0"
    td.Fields.Append fld
    td.Fields.Append CampoTexto(td, "UltimoErro", 255)
    td.Fields.Append td.CreateField("EnviadoEm", DB_DATE)

    Set idx = td.CreateIndex("PrimaryKey")
    idx.Primary = True
    idx.Fields.Append idx.CreateField("Id")
    td.Indexes.Append idx

    Set idx = td.CreateIndex("idxGuid")
    idx.Unique = True
    idx.Fields.Append idx.CreateField("Guid")
    td.Indexes.Append idx

    Set idx = td.CreateIndex("idxEnviadoEm")
    idx.Fields.Append idx.CreateField("EnviadoEm")
    td.Indexes.Append idx

    db.TableDefs.Append td
    db.TableDefs.Refresh
End Sub

' Inclui colunas que versoes anteriores da tabela local nao tinham.
Private Function AtualizarTabelaLocal() As String
    Dim db As Object, td As Object, nome As Variant, incluidas As String
    Set db = CurrentDb   ' guardar o Database: CurrentDb.TableDefs(...) direto invalida o objeto (erro 3420)
    Set td = db.TableDefs(TABELA_LOCAL)
    For Each nome In Array("Usuario", "Maquina")
        If Not CampoExiste(td, CStr(nome)) Then
            td.Fields.Append CampoTexto(td, CStr(nome), 64)
            incluidas = incluidas & IIf(Len(incluidas) > 0, ", ", "") & nome
        End If
    Next
    If Len(incluidas) > 0 Then AtualizarTabelaLocal = " (colunas incluidas: " & incluidas & ")"
End Function

Private Function CampoExiste(ByVal td As Object, ByVal nome As String) As Boolean
    On Error Resume Next
    Dim f As Object
    Set f = td.Fields(nome)
    CampoExiste = (Err.Number = 0)
    Err.Clear
End Function

Private Function CampoTexto(ByVal td As Object, ByVal nome As String, ByVal tamanho As Long) As Object
    Dim fld As Object
    Set fld = td.CreateField(nome, DB_TEXT, tamanho)
    fld.AllowZeroLength = True
    Set CampoTexto = fld
End Function

Private Sub CriarFormSync()
    Dim frm As Object, nomeTemp As String, codigo As String

    Set frm = CreateForm()
    nomeTemp = frm.Name
    frm.Caption = "SAGRA Sync"
    frm.RecordSource = ""
    frm.NavigationButtons = False
    frm.RecordSelectors = False
    frm.TimerInterval = TICK_MS
    frm.OnTimer = "[Event Procedure]"
    frm.OnUnload = "[Event Procedure]"
    frm.OnError = "[Event Procedure]"
    frm.HasModule = True

    codigo = "Private Sub Form_Timer()" & vbCrLf & _
             "    On Error Resume Next" & vbCrLf & _
             "    SagraSyncTick" & vbCrLf & _
             "End Sub" & vbCrLf & vbCrLf & _
             "Private Sub Form_Unload(Cancel As Integer)" & vbCrLf & _
             "    On Error Resume Next" & vbCrLf & _
             "    SagraSyncAoFechar" & vbCrLf & _
             "End Sub" & vbCrLf & vbCrLf & _
             "Private Sub Form_Error(DataErr As Integer, Response As Integer)" & vbCrLf & _
             "    Response = acDataErrContinue" & vbCrLf & _
             "End Sub" & vbCrLf
    frm.Module.InsertText codigo

    DoCmd.Close acForm, nomeTemp, acSaveYes
    DoCmd.Rename FORM_SYNC, acForm, nomeTemp
End Sub

' ============================================================ auxiliares ===

Private Function ObjetoExiste(ByVal nome As String, ByVal ehFormulario As Boolean) As Boolean
    On Error Resume Next
    Dim x As Object, db As Object
    If ehFormulario Then
        Set x = CurrentProject.AllForms(nome)
    Else
        Set db = CurrentDb
        Set x = db.TableDefs(nome)
    End If
    ObjetoExiste = (Err.Number = 0)
    Err.Clear
End Function

Private Function NovoGuid() As String
    Dim g As SAGRA_GUID, i As Long, s As String
    If CoCreateGuid(g) <> 0 Then
        ' muito improvavel; garante um valor unico o bastante
        Randomize
        NovoGuid = Format$(Now(), "yyyymmddhhnnss") & "-" & Environ$("COMPUTERNAME") & "-" & CLng(Rnd() * 1000000000)
        NovoGuid = Left$(NovoGuid, 36)
        Exit Function
    End If
    s = Right$("00000000" & Hex$(g.D1), 8) & "-" & _
        Right$("0000" & Hex$(g.D2), 4) & "-" & _
        Right$("0000" & Hex$(g.D3), 4) & "-"
    For i = 0 To 7
        s = s & Right$("00" & Hex$(g.D4(i)), 2)
        If i = 1 Then s = s & "-"
    Next
    NovoGuid = LCase$(s)
End Function

Private Function DataIso(ByVal d As Variant) As Variant
    If IsNull(d) Then
        DataIso = Null
    Else
        DataIso = Format$(d, "yyyy-mm-dd") & "T" & Format$(d, "hh:nn:ss")
    End If
End Function

' Valor JSON: texto entre aspas (com escape) ou null.
Private Function J(ByVal v As Variant) As String
    If IsNull(v) Then
        J = "null"
        Exit Function
    End If
    Dim s As String, i As Long, c As Long, saida As String
    s = CStr(v)
    For i = 1 To Len(s)
        c = AscW(Mid$(s, i, 1))
        If c < 0 Then c = c + 65536
        Select Case c
            Case 34: saida = saida & "\"""
            Case 92: saida = saida & "\\"
            Case 32 To 126: saida = saida & ChrW$(c)
            Case Else: saida = saida & "\u" & Right$("000" & Hex$(c), 4)
        End Select
    Next
    J = """" & saida & """"
End Function
