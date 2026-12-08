# SAGRA — Letreiro na barra de tarefas

Faixa WPF colada na barra de tarefas do Windows. Mostra as OS de `/painel/setor` da direita para a esquerda. Cada OP aparece **uma vez**; o texto só desliza quando os cards não cabem.

O produto é o **app WPF** (`src/SagraLetreiro`), instalável por usuário, sem administrador. Os scripts Python nesta pasta (`overlay.py`, `board.py`, `letreiro.py` Tk) ficam só como **referência das regras** — o exe Tk/PyInstaller não é mais distribuído.

## Instalação (usuário, sem admin)

1. Na máquina de desenvolvimento:

```powershell
cd widget_letreiro
.\installer\build.ps1
```

Gera `artifacts\SAGRA-Letreiro-Setup-{versão}.exe` (self-contained win-x64 + Inno Setup).

2. Publique o setup na pasta compartilhada:

```bat
publicar-letreiro.bat
```

Destino: `G:\PC Reinstall\Lucas Santos - Modelo de Configs\Configs - Software\Custom Sys (na Unidade C)\SEFOC Tools\`

3. No PC de destino, rode o `SAGRA-Letreiro-Setup-{versão}.exe`. Instala em `%LOCALAPPDATA%\Programs\SAGRA Letreiro` e pode marcar “Iniciar com o Windows”.

O letreiro consulta essa pasta a cada **5 minutos**. Se houver um setup com SemVer maior que a `AssemblyVersion`, grava o config, lança `/VERYSILENT` e o instalador dá `taskkill` + reabre.

Se o G: estiver offline, o poll fica em silêncio e o letreiro continua aberto.

## Desenvolvimento

```powershell
cd widget_letreiro
dotnet test tests\SagraLetreiro.Tests\SagraLetreiro.Tests.csproj
dotnet run --project src\SagraLetreiro\SagraLetreiro.csproj
```

Ou `iniciar-letreiro.bat` (usa o exe instalado/`artifacts` se existir; senão `dotnet run`).

Config local: `%APPDATA%\SagraLetreiro\config.json`. Log: `%LOCALAPPDATA%\SagraLetreiro\letreiro.log`.

## Administração: ações do client

A administração requer uma sessão SAGRA da conta humana autorizada. Na estação
de administração, use o ponto dessa conta com o IP cadastrado para login de
intranet. A conta de serviço do widget continua disponível para a fila e a
consulta de OS. A configuração remota do widget não deve conter senhas.

Na aba Computadores, alterne entre as listas de computadores e de usuários. Cada computador aparece uma vez pelo nome da máquina, e cada usuário aparece uma vez pelo username do Windows (sem diferenciar maiúsculas ou o prefixo de domínio). Nome e setor acompanham o usuário. As sessões existentes continuam disponíveis para selecionar uma combinação específica.

Ao criar ou salvar um grupo, a lista escolhida determina seus membros: computadores acompanham as sessões online da máquina, e usuários acompanham as sessões online da conta em qualquer máquina. Grupos antigos continuam apontando para as combinações salvas até serem alterados. Na linha do terminal, quatro cliques rápidos no marcador `C:\>` (ou `PS>`) exibem as ações do client. A API do servidor deve ser atualizada antes do painel para permitir salvar esses grupos e dados de usuário.

Na aba Computadores, selecione uma única estação online. A coluna ao lado da lista consulta as janelas dessa sessão e permite maximizar, minimizar, alternar tela cheia sem bordas, trazer ao topo e solicitar fechamento. O fechamento usa a solicitação normal do aplicativo, que pode pedir para salvar documentos; não encerra o processo à força. HWND, PID, início do processo e sessão são conferidos antes de cada ação. O Windows pode impedir alterações em aplicativos com privilégio maior ou negar a mudança de foco.

Print de tela captura a área de trabalho no instante solicitado, com horário e ampliação no painel. O canal admite até 650 KB por imagem: é priorizado PNG sem perdas na resolução original; se não couber, usa JPEG na resolução original e reduz a resolução quando necessário para manter uma qualidade mínima. A captura é manual; trocar de estação limpa os dados exibidos. Os resultados seguem o histórico administrativo de jobs existente, inclusive sua persistência no servidor; não são gravados no armazenamento do navegador. A captura em maior qualidade exige a atualização da API e do aplicativo da estação capturada.

Na lista de janelas, o ID exibido é o identificador da janela no Windows. As janelas ficam agrupadas por monitor e podem ser arrastadas para outro grupo ou movidas pelo seletor. Para mover uma janela em tela cheia sem bordas, primeiro restaure seu tamanho original.

Adicionar botão da biblioteca fixa um comando existente. Os atalhos guardam somente IDs no navegador, até 20 por origem; nomes e scripts continuam vindo da biblioteca. Comandos com variáveis pedem seus valores antes do envio. O alvo é sempre a única estação selecionada, e o retorno do atalho aparece no terminal.

O painel reutiliza os jobs PS1 existentes e funciona com clients que já suportam esses jobs, sem migração de banco ou nova rota. As verificações de identidade e autorização do canal existente permanecem as mesmas. Execute `npm test` e `npm run build` em `admin-web` para validar protocolo, limites, scripts e frontend. O mock de desenvolvimento usa apenas dados simulados (`tests/fixtures/desktop-preview.jpg`); os testes de scripts compilam as declarações Win32 e analisam a sintaxe sem capturar ou controlar janelas reais.

## Comportamento

- **Arrastar** pelo corpo da faixa; **largura** pelas bordas. Sem alça, engrenagem ou botões laterais.
- Ponto à **direita**: verde conectado, vermelho sem conexão.
- Botão direito: Ajustes, Recarregar, Verificar atualização, Sair.
- Fundo transparente de verdade (ARGB). Pixel de hit com alfa 1 para o mouse não atravessar a faixa vazia.
- OSs alinhadas à direita quando cabem; no marquee entram pela direita e saem à esquerda.
- Uma instância por usuário (`Local\SagraLetreiro_{user}`).

## Testes

Regras de OS/SP, inbox, prioridade, dedupe e layout RTL estão em C# (`SagraLetreiro.Core`) e cobertas por xUnit:

```powershell
dotnet test tests\SagraLetreiro.Tests\SagraLetreiro.Tests.csproj
```

Os testes Python em `tests/test_board.py` permanecem como espelho das mesmas regras.
