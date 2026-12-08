# Central de releases — somente DEV

Abra `C:\dev\SagraWeb\Abrir-Console-Deploy.vbs` com duplo clique. A página é servida apenas em `127.0.0.1`, em uma porta temporária, e o processo encerra após 90 segundos sem acesso quando não há operação em andamento. Mantenha a aba aberta para acompanhar o resultado; atualizá-la preserva a sessão.

**Preparar release** usa `deploy_release.ps1` com build completo e sem ativar `current`. A sincronização de `Modelos` do DEV é desativada. Os builds do worker e do Folder Opener são opcionais e começam desmarcados. Quando solicitados, requerem Python, PyInstaller e as dependências de build já instaladas no DEV. O worker validado é copiado para `I:\Transferencia\_Temp1`; o Folder Opener é copiado para `local_services\dist` e incluído na release. Mesmo sem recompilar, o Folder Opener já existente é incluído na release. Se não existir, o download não estará disponível e o console exibirá um aviso.

**Publicar** usa WinRM, a mesma conta e o mesmo mecanismo de tarefa agendada do publicador remoto existente. Na primeira vez, informe usuário e senha na própria página; o script salva a credencial criptografada com DPAPI no perfil Windows, como o fluxo anterior. A conta precisa ter acesso ao compartilhamento, WinRM e privilégios para criar a tarefa no servidor. O servidor exige todos os serviços na publicação de uma release nova. A seleção individual pode ser usada ao republicar a release já ativa. O publicador ensaia o pacote antes de trocar a versão ativa quando ainda não houver um ensaio válido para o mesmo pacote e a mesma base. Na troca da API, o Nginx passa o tráfego à ponte enquanto a nova instância sobe.

Confira as regras de preparação em [Continuidade das releases](../../deploy/docs/CONTINUIDADE_RELEASE.md).

Por segurança, só uma operação por sessão Windows pode rodar de cada vez. A publicação exige confirmação na tela. O deploy copia o publicador operacional, mas esta página, o servidor local e o atalho não fazem parte do pacote de produção. Não execute o console como um serviço nem o exponha na rede.
