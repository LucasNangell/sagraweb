# SAGRA Análise Worker

A instalação é manual, sem elevação, para a conta do Windows que estiver conectada. O worker começa imediatamente e volta a iniciar a cada login dessa conta. O processamento depende de uma sessão aberta. O painel do SAGRA gerencia credenciais, reservas, limites e a autorização de atualização.

## Preparação do ambiente

1. Instale a release da API e SPA pelo fluxo de continuidade do repositório. Mantenha a opção distribuída desligada enquanto houver trabalhos locais em andamento. Preserve os originais, o catálogo e a pasta de derivados.
2. Use \\cgrafsysvm\s\Archive\AnaliseLab\incoming como raiz central. Reserve _atualizacoes e _instalador para publicação, com leitura pelas estações e escrita somente pelos responsáveis. Permita só aos usuários autorizados criar suas próprias pastas de máquina na raiz. O coordenador precisa de controle sobre as entregas. Proteja os diretórios publicados fora de incoming contra gravação pelas estações.
3. Defina SAGRA_LAB_SOURCE_ROOT no coordenador como \\redecamara\DfsData\CGraf\Sefoc\Deputados, a raiz existente dos originais. Os usuários precisam de leitura nessa raiz. A API incorporada usa https://cgrafsysvm.redecamara.camara.gov.br/sagra/api.
4. Configure `SAGRA_LAB_DISTRIBUTED=1` no coordenador e execute uma única instância supervisionada de `python app/backend/analise_lab_worker.py --descobrir` em produção. No piloto DEV use o comando de OS sintética do [guia do coordenador](../../deploy/docs/ANALISE_LAB_WORKER.md) com o mesmo indicador e a raiz das fixtures. A descoberta automática é exclusiva da produção. Para um piloto restrito use `--os ANO:NUMERO` em vez de descoberta. O coordenador respeita a lista também nas demandas da interface.
5. Na inicialização o coordenador cria as tabelas ausentes com `CREATE TABLE IF NOT EXISTS`. A migração acrescenta tabLabWorker, tabLabLote, tabLabDemanda e tabLabControle às tabelas de preparação e capacidade já existentes. Use uma base separada por ambiente. Confirme a migração antes de habilitar `SAGRA_LAB_DISTRIBUTED=1` também na API e reiniciá-la. Mantenha acesso ao endpoint de agentes restrito à rede autorizada no proxy. A API autentica cada máquina por uma chave própria.
6. Após restringir a escrita em incoming, defina SAGRA_LAB_AUTO_ENROLL=1 no coordenador. Essa permissão de escrita habilita novos cadastros. Cada estação gera uma chave aleatória no perfil local e entrega apenas o SHA-256 em sua pasta. O coordenador cadastra nomes novos sem substituir chaves ou reativar máquinas revogadas. Para uma reinstalação preserve o perfil original. Acompanhe a conexão em Configurações → Análise → Workers de análise.

## Montagem do pacote

Na máquina de build Windows use Python 3.14 e o compilador do .NET Framework 4. Confira a licença de distribuição das dependências. Execute em um ambiente virtual dedicado na raiz do repositório.

```powershell
python -m pip install -r worker/analise_worker/requirements-build.txt
powershell -NoProfile -File worker/analise_worker/build.ps1
```

O build testa a geração local de mestra, prévia e miniatura e cria o ZIP em dist. Copie dist\usuario\Instalar.exe para _instalador. Copie AnaliseAgent.exe e depois release.json da mesma compilação para _atualizacoes. Somente os responsáveis pela publicação devem ter acesso de escrita à pasta de atualizações, tanto no compartilhamento quanto nas permissões NTFS. O SHA-256 detecta divergências entre o executável e o manifesto. Quem conseguir substituir ambos poderá distribuir código com os privilégios do usuário.

## Instalação manual por estação

Execute \\cgrafsysvm\s\Archive\AnaliseLab\incoming\_instalador\Instalar.exe e confirme a instalação. O programa inclui o agente, o supervisor e as configurações. Ele usa o nome do computador, mantém as credenciais já existentes, registra a inicialização no login e inicia imediatamente. A pasta %LOCALAPPDATA%\SagraAnaliseWorker guarda a configuração privada, o cache e os logs agent.log e launcher.log. As políticas de execução e inicialização do Windows continuam valendo.

Para desativar a inicialização, use Aplicativos de Inicialização do Windows. Para desinstalar, pause a máquina no painel, aguarde o fim dos lotes e remova a entrada do usuário com o comando abaixo. Saia da sessão e entre novamente antes de remover a pasta instalada. Revogue a chave no painel se for retirar a estação.

```powershell
Remove-ItemProperty -Path HKCU:\Software\Microsoft\Windows\CurrentVersion\Run -Name SagraAnaliseWorker
```

## Operação e recuperação

- O coordenador verifica a estabilidade em ciclos distintos. Na SEFOC o recebimento sem observação ou com indicação de arquivo/análise, a saída para o setor e a execução de análise iniciam a preparação. O agente abre uma cópia local e informa as dimensões e o hash. Os lotes seguintes geram imagens. A publicação central confere reserva, hash e formato. A prévia parcial apresenta as páginas contíguas já validadas.
- Os perfis econômico, equilibrado e dedicado admitem 1, 2 e 4 lotes por estação. CPU e RAM do sistema condicionam a admissão de novos lotes. As transferências interrompidas são repetidas por lote. O cache local é limitado a 8 GiB e 24 horas quando o agente está livre. O coordenador remove transferências órfãs após 24 horas. A limpeza de trabalhos encerrados continua separada pela opção `--limpeza`.
- A reserva vence em 120 segundos. Na terceira tentativa sem sucesso, consulte o erro no painel. Pause a fila para impedir novas reservas. A revogação invalida as reservas da estação. Remova também o acesso da conta do usuário nos compartilhamentos.
- Para atualizar, aumente VERSION em agent.py e execute o build. Na pasta de rede configurada em updateFolder, publique primeiro AnaliseAgent.exe e por último release.json da mesma compilação. Para piloto, suspenda a atualização das demais máquinas no painel. O agente consulta o manifesto ao conectar e a cada 15 minutos, após concluir os lotes. A transferência expira em 120 segundos. Se a rede falhar ou o hash divergir, a versão instalada permanece ativa. O supervisor valida novamente o SHA-256, o produto e a versão crescente. Se a nova versão não conseguir se autenticar em 100 segundos, restaura a anterior e ignora o pacote que falhou. Mudanças no supervisor exigem reinstalação manual.
- Homologue duas estações com um PDF de mais de 32 páginas. Teste pausa, interrupção, recuperação, nova revisão, corte, flipbook, novo login do usuário e atualização com retorno. Confira os POSTs autenticados pela intranet e pelo proxy autorizado. Meça tempo, CPU, tráfego e espaço antes de expandir.
- Para voltar ao modo anterior, pause a fila, aguarde a conclusão dos lotes, encerre os agentes e o coordenador, desative o indicador na API e no coordenador e reinicie os processos legados. Preserve tabelas e arquivos. Para voltar à frota reative primeiro o coordenador e depois a API e as estações.
