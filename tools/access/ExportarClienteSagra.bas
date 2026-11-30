Attribute VB_Name = "modExportarClienteSagra"
Option Compare Database
Option Explicit

' ============================================================================
' ExportarClienteSagra
' Exporta a ESTRUTURA do cliente Access aberto (formularios, relatorios,
' modulos, macros, consultas, tabelas e referencias) para arquivos texto,
' para analisar onde incluir o registro de alteracoes (sync_eventos).
'
' - Nao le nem altera dados das tabelas. Nao abre formularios (eventos como
'   Form_Open nao disparam).
' - Rodar de preferencia na copia em C:\_SAGRA, aberta com SHIFT pressionado
'   (para nao executar AutoExec/formulario de inicializacao).
' - Cada cliente vai para PASTA_BASE\<nome do arquivo>\ ; rodar de novo
'   substitui a exportacao anterior daquele cliente.
' - Senhas em strings de conexao de tabelas vinculadas (PWD=) sao mascaradas.
'   O codigo dos modulos e exportado como esta.
'
' Uso: Alt+F11 > Arquivo > Importar arquivo... > este .bas
'      Depois, na Janela Imediata (Ctrl+G):  ExportarClienteSagra
' ============================================================================

Private Const PASTA_BASE As String = "C:\dev\SagraWeb\analise-clients-access"

Private mPasta As String
Private mLog As Integer
Private mTotal As Long
Private mErros As Long

Public Sub ExportarClienteSagra()
    Dim subpasta As Variant

    mPasta = PASTA_BASE & "\" & NomeSeguro(SemExtensao(CurrentProject.Name))
    CriarPasta mPasta
    For Each subpasta In Array("forms", "reports", "modules", "macros", "queries", "tables")
        CriarPasta mPasta & "\" & subpasta
        LimparPasta mPasta & "\" & subpasta
    Next
    mTotal = 0
    mErros = 0

    mLog = FreeFile
    Open mPasta & "\_erros.txt" For Output As #mLog

    DoCmd.Hourglass True
    SysCmd acSysCmdSetStatus, "Exportando formularios..."
    ExportarColecao CurrentProject.AllForms, acForm, "forms"
    SysCmd acSysCmdSetStatus, "Exportando relatorios..."
    ExportarColecao CurrentProject.AllReports, acReport, "reports"
    SysCmd acSysCmdSetStatus, "Exportando modulos..."
    ExportarColecao CurrentProject.AllModules, acModule, "modules"
    SysCmd acSysCmdSetStatus, "Exportando macros..."
    ExportarColecao CurrentProject.AllMacros, acMacro, "macros"
    SysCmd acSysCmdSetStatus, "Exportando consultas..."
    ExportarConsultas
    SysCmd acSysCmdSetStatus, "Exportando tabelas..."
    ExportarTabelas
    ExportarInfo

    Close #mLog
    SysCmd acSysCmdClearStatus
    DoCmd.Hourglass False

    MsgBox "Exportacao concluida." & vbCrLf & vbCrLf & _
           "Pasta: " & mPasta & vbCrLf & _
           "Objetos exportados: " & mTotal & vbCrLf & _
           "Erros: " & mErros & IIf(mErros > 0, " (ver _erros.txt)", ""), _
           vbInformation, "ExportarClienteSagra"
End Sub

' ---------------------------------------------------------------- objetos ---

Private Sub ExportarColecao(ByVal colecao As Object, ByVal tipo As AcObjectType, ByVal subpasta As String)
    Dim obj As Object
    For Each obj In colecao
        If obj.Name <> "modExportarClienteSagra" Then
            ExportarObjeto tipo, obj.Name, mPasta & "\" & subpasta & "\" & NomeSeguro(obj.Name) & ".txt"
        End If
    Next
End Sub

Private Sub ExportarObjeto(ByVal tipo As AcObjectType, ByVal nome As String, ByVal arquivo As String)
    On Error GoTo Falha
    Application.SaveAsText tipo, nome, arquivo
    mTotal = mTotal + 1
    Exit Sub
Falha:
    RegistrarErro NomeTipo(tipo), nome
End Sub

' -------------------------------------------------------------- consultas ---

Private Sub ExportarConsultas()
    Dim db As Object, qd As Object
    Dim f As Integer
    Set db = CurrentDb

    f = FreeFile
    Open mPasta & "\queries\_consultas.txt" For Output As #f
    Print #f, "Nome" & vbTab & "Tipo" & vbTab & "Grava?"
    For Each qd In db.QueryDefs
        If Left$(qd.Name, 1) <> "~" Then
            Print #f, qd.Name & vbTab & NomeTipoConsulta(qd.Type) & vbTab & IIf(ConsultaGrava(qd.Type), "SIM", "")
            GravarTexto mPasta & "\queries\" & NomeSeguro(qd.Name) & ".sql", _
                "-- Consulta: " & qd.Name & vbCrLf & _
                "-- Tipo: " & NomeTipoConsulta(qd.Type) & vbCrLf & vbCrLf & SqlDaConsulta(qd)
            mTotal = mTotal + 1
        End If
    Next
    Close #f
End Sub

Private Function SqlDaConsulta(ByVal qd As Object) As String
    On Error GoTo Falha
    SqlDaConsulta = qd.SQL
    Exit Function
Falha:
    SqlDaConsulta = "-- (nao foi possivel ler o SQL: " & Err.Description & ")"
    RegistrarErro "Consulta", qd.Name
End Function

Private Function ConsultaGrava(ByVal t As Long) As Boolean
    ' Exclusao, Atualizacao, Acrescimo, Criar tabela, DDL, Pass-through (pode gravar)
    ConsultaGrava = (t = 32 Or t = 48 Or t = 64 Or t = 80 Or t = 96 Or t = 112)
End Function

Private Function NomeTipoConsulta(ByVal t As Long) As String
    Select Case t
        Case 0: NomeTipoConsulta = "Selecao"
        Case 16: NomeTipoConsulta = "Referencia cruzada"
        Case 32: NomeTipoConsulta = "EXCLUSAO"
        Case 48: NomeTipoConsulta = "ATUALIZACAO"
        Case 64: NomeTipoConsulta = "ACRESCIMO"
        Case 80: NomeTipoConsulta = "CRIAR TABELA"
        Case 96: NomeTipoConsulta = "DDL"
        Case 112: NomeTipoConsulta = "Pass-through"
        Case 128: NomeTipoConsulta = "Uniao"
        Case Else: NomeTipoConsulta = "Tipo " & t
    End Select
End Function

' --------------------------------------------------------------- tabelas ---

Private Sub ExportarTabelas()
    Dim db As Object, td As Object, fld As Object, idx As Object
    Dim f As Integer, s As String, campos As String

    Set db = CurrentDb
    f = FreeFile
    Open mPasta & "\tables\_tabelas.txt" For Output As #f
    For Each td In db.TableDefs
        If Left$(td.Name, 4) <> "MSys" And Left$(td.Name, 1) <> "~" Then
            Print #f, String$(78, "=")
            Print #f, "Tabela: " & td.Name
            If Len(td.Connect) > 0 Then
                Print #f, "Vinculada: SIM"
                Print #f, "Origem: " & MascararSenha(td.Connect)
                Print #f, "Tabela de origem: " & td.SourceTableName
            Else
                Print #f, "Vinculada: nao (tabela local do cliente)"
            End If

            On Error Resume Next
            Print #f, "Campos:"
            For Each fld In td.Fields
                s = "  - " & fld.Name & " : " & NomeTipoCampo(fld.Type, fld.Attributes)
                If fld.Type = 10 Then s = s & "(" & fld.Size & ")"
                If fld.Required Then s = s & " obrigatorio"
                If Len(fld.DefaultValue & "") > 0 Then s = s & " padrao=" & fld.DefaultValue
                Print #f, s
            Next
            Print #f, "Indices:"
            For Each idx In td.Indexes
                campos = ""
                For Each fld In idx.Fields
                    campos = campos & IIf(Len(campos) > 0, ", ", "") & fld.Name
                Next
                Print #f, "  - " & idx.Name & " (" & campos & ")" & _
                    IIf(idx.Primary, " PRIMARIA", "") & IIf(idx.Unique, " UNICO", "")
            Next
            If Err.Number <> 0 Then
                Print #f, "  (estrutura incompleta: " & Err.Description & ")"
                RegistrarErro "Tabela", td.Name
                Err.Clear
            End If
            On Error GoTo 0
            mTotal = mTotal + 1
        End If
    Next
    Close #f
End Sub

Private Function NomeTipoCampo(ByVal t As Long, ByVal atributos As Long) As String
    If (atributos And 16) <> 0 Then
        NomeTipoCampo = "AutoNumeracao"
        Exit Function
    End If
    Select Case t
        Case 1: NomeTipoCampo = "Sim/Nao"
        Case 2: NomeTipoCampo = "Byte"
        Case 3: NomeTipoCampo = "Inteiro"
        Case 4: NomeTipoCampo = "Inteiro longo"
        Case 5: NomeTipoCampo = "Moeda"
        Case 6: NomeTipoCampo = "Simples"
        Case 7: NomeTipoCampo = "Duplo"
        Case 8: NomeTipoCampo = "Data/Hora"
        Case 10: NomeTipoCampo = "Texto"
        Case 11: NomeTipoCampo = "Objeto OLE"
        Case 12: NomeTipoCampo = "Memorando"
        Case 15: NomeTipoCampo = "GUID"
        Case 16: NomeTipoCampo = "BigInt"
        Case 20: NomeTipoCampo = "Decimal"
        Case Else: NomeTipoCampo = "Tipo " & t
    End Select
End Function

' ------------------------------------------------------------------ info ---

Private Sub ExportarInfo()
    Dim f As Integer, r As Object
    f = FreeFile
    Open mPasta & "\_info.txt" For Output As #f
    Print #f, "Arquivo: " & CurrentProject.FullName
    Print #f, "Exportado em: " & Format$(Now(), "yyyy-mm-dd hh:nn:ss")
    Print #f, "Maquina: " & Environ$("COMPUTERNAME") & "  Usuario: " & Environ$("USERNAME")
    Print #f, "Versao do Access: " & Application.Version
    Print #f, "Versao do formato (DAO): " & CurrentDb.Version
    Print #f, "Formulario de inicializacao: " & PropriedadeBanco("StartupForm")
    Print #f, "Titulo do aplicativo: " & PropriedadeBanco("AppTitle")
    Print #f, "Formularios: " & CurrentProject.AllForms.Count & _
              "  Relatorios: " & CurrentProject.AllReports.Count & _
              "  Modulos: " & CurrentProject.AllModules.Count & _
              "  Macros: " & CurrentProject.AllMacros.Count
    Print #f, ""
    Print #f, "Referencias VBA:"
    On Error Resume Next
    For Each r In Application.References
        Print #f, "  - " & r.Name & " | " & r.FullPath & IIf(r.IsBroken, " | QUEBRADA", "")
    Next
    On Error GoTo 0
    Close #f
End Sub

Private Function PropriedadeBanco(ByVal nome As String) As String
    On Error Resume Next
    PropriedadeBanco = CurrentDb.Properties(nome).Value & ""
    If Err.Number <> 0 Then PropriedadeBanco = "(nao definido)"
End Function

' ------------------------------------------------------------- auxiliares ---

Private Sub RegistrarErro(ByVal tipo As String, ByVal nome As String)
    mErros = mErros + 1
    Print #mLog, tipo & " | " & nome & " | " & Err.Number & " - " & Err.Description
End Sub

Private Function NomeTipo(ByVal tipo As AcObjectType) As String
    Select Case tipo
        Case acForm: NomeTipo = "Formulario"
        Case acReport: NomeTipo = "Relatorio"
        Case acModule: NomeTipo = "Modulo"
        Case acMacro: NomeTipo = "Macro"
        Case Else: NomeTipo = "Objeto"
    End Select
End Function

Private Sub GravarTexto(ByVal arquivo As String, ByVal texto As String)
    Dim f As Integer
    f = FreeFile
    Open arquivo For Output As #f
    Print #f, texto
    Close #f
End Sub

Private Function MascararSenha(ByVal s As String) As String
    Dim p As Long, q As Long
    p = InStr(1, s, "PWD=", vbTextCompare)
    Do While p > 0
        q = InStr(p, s, ";")
        If q = 0 Then q = Len(s) + 1
        s = Left$(s, p + 3) & "***" & Mid$(s, q)
        p = InStr(p + 7, s, "PWD=", vbTextCompare)
    Loop
    MascararSenha = s
End Function

Private Function NomeSeguro(ByVal s As String) As String
    Dim c As Variant
    For Each c In Array("\", "/", ":", "*", "?", """", "<", ">", "|")
        s = Replace(s, c, "_")
    Next
    NomeSeguro = Trim$(s)
End Function

Private Function SemExtensao(ByVal s As String) As String
    Dim p As Long
    p = InStrRev(s, ".")
    If p > 0 Then
        SemExtensao = Left$(s, p - 1)
    Else
        SemExtensao = s
    End If
End Function

Private Sub CriarPasta(ByVal caminho As String)
    Dim partes() As String, atual As String, i As Long
    partes = Split(caminho, "\")
    atual = partes(0)
    For i = 1 To UBound(partes)
        atual = atual & "\" & partes(i)
        If Len(Dir$(atual, vbDirectory)) = 0 Then MkDir atual
    Next
End Sub

Private Sub LimparPasta(ByVal pasta As String)
    On Error Resume Next
    Kill pasta & "\*.*"
End Sub
