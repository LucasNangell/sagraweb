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

O letreiro consulta essa pasta a cada **5 minutos**. Se houver um setup com SemVer maior que a `AssemblyVersion` **e assinatura válida** (`.exe.sig`, ver abaixo), grava o config, executa a cópia local verificada com `/VERYSILENT` e o instalador dá `taskkill` + reabre. `publicar-letreiro.bat` copia a assinatura antes do instalador e recusa publicar sem ela.

Se o G: estiver offline, o poll fica em silêncio e o letreiro continua aberto.

## Desenvolvimento

```powershell
cd widget_letreiro
dotnet test tests\SagraLetreiro.Tests\SagraLetreiro.Tests.csproj
dotnet run --project src\SagraLetreiro\SagraLetreiro.csproj
```

Ou `iniciar-letreiro.bat` (usa o exe instalado/`artifacts` se existir; senão `dotnet run`).

Config local: `%APPDATA%\SagraLetreiro\config.json`. Log: `%LOCALAPPDATA%\SagraLetreiro\letreiro.log`.

## Administração e segurança

O letreiro é só um widget de exibição. Não há comandos remotos, terminal, biblioteca de scripts, controle de janelas nem captura de tela: o cliente 3.x não tem esse código, a API não tem essas rotas e o painel local recusa esses caminhos. O administrador ajusta apenas filtros (setor, situações, origem, notificação) e aparência (barra, cards, animações e sons) de cada computador, usuário ou grupo.

- **Quem administra**: decidido pela sessão do SAGRA no servidor (pontos em `SAGRA_LETREIRO_ADMIN_PONTOS`, padrão `918713`), nunca pelo usuário do Windows informado pelo cliente. A sessão de serviço do widget não acessa rotas de administração.
- **Configuração remota**: o servidor aceita só uma lista fechada de campos de filtros e aparência. URL da API, ponto, nome, senha e posição da faixa ficam sempre locais.
- **Token do computador**: na primeira execução, cada letreiro 3.x registra um token aleatório (só pela rede interna). O token fica protegido por DPAPI em `%APPDATA%\SagraLetreiro\device.token` e o servidor guarda apenas seu SHA-256. Enquanto não for aprovado em **Ajustes › Conexão e acesso › Computadores autorizados**, o letreiro usa o login de serviço legado. O token aprovado só dá acesso às rotas do widget (fila, configuração, heartbeat, sons) e pode ser revogado a qualquer momento.
- **Variáveis da API**: `SAGRA_LETREIRO_DEVICE_APPROVAL=manual|auto` (padrão `manual`) e `SAGRA_LETREIRO_LEGACY_LOGIN=1|0`. Depois de aprovar todos os computadores, defina `SAGRA_LETREIRO_LEGACY_LOGIN=0` para desligar o login sem senha do ponto de serviço.
- **TLS**: a API precisa ser HTTPS (HTTP só em `localhost`) e o certificado é sempre verificado.
- **Atualização assinada**: `installer\build.ps1` assina o setup com a chave ECDSA P-256 `SAGRA-Letreiro-Update-Signing` (armazenamento CNG do usuário que compila; ver `installer\update-signing.ps1`) e gera `<setup>.exe.sig`. O letreiro copia o setup para `%LOCALAPPDATA%\SagraLetreiro\updates`, confere a assinatura da cópia local e só então a executa. Setups sem `.sig` válido são ignorados. Se a chave for perdida, uma chave nova exige reinstalar o letreiro manualmente em cada PC.
- **Limpeza do banco**: depois que a release do SAGRA estiver publicada, rode manualmente `deploy/sql/letreiro_remove_comandos_remotos.sql` (remove as tabelas de comandos/jobs e campos de conexão gravados na configuração remota).

Na aba Computadores, alterne entre as listas de computadores e de usuários. Cada computador aparece uma vez pelo nome da máquina, e cada usuário aparece uma vez pelo username do Windows. Nome e setor acompanham o usuário. Grupos reúnem computadores ou usuários para aplicar perfis de exibição.

Execute `npm test` e `npm run build` em `admin-web` para validar o painel; `npm run dev` serve um mock local (porta 17891, `LETREIRO_MOCK_ADMIN=1` para o modo administrador).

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
