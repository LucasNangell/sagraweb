# SAGRA Análise Worker

A instalação é manual, sem elevação, para a conta do Windows que estiver conectada. O worker começa imediatamente e volta a iniciar a cada login dessa conta. O processamento depende de uma sessão aberta. O painel do SAGRA gerencia credenciais, reservas, limites e a autorização de atualização.

## Preparação do ambiente

1. Instale a release da API e SPA pelo fluxo de continuidade do repositório. Mantenha a opção distribuída desligada enquanto houver trabalhos locais em andamento. Preserve os originais, o catálogo e a pasta de derivados.
2. No servidor, reserve o volume fixo `S:\Archive\AnaliseLab` em produção ou `D:\Archive\AnaliseLab` em DEV. Compartilhe somente a subpasta `incoming` para entrada. Crie sob ela uma pasta por máquina com o mesmo nome do cadastro. Conceda alteração somente ao usuário responsável pela estação, e controle ao coordenador. Restrinja a leitura dos originais aos usuários autorizados. Mantenha o catálogo e as imagens publicadas fora do compartilhamento gravável.
3. Configure `SAGRA_LAB_SOURCE_ROOT` no coordenador com o diretório ancestral das pastas de OS tal como o backend as resolve. O caminho UNC em `source` na estação deve apontar para a mesma raiz. Prefira caminhos UNC para que as pastas estejam disponíveis logo após o login.
4. Configure `SAGRA_LAB_DISTRIBUTED=1` no coordenador e execute uma única instância supervisionada de `python app/backend/analise_lab_worker.py --descobrir` em produção. No piloto DEV use o comando de OS sintética do [guia do coordenador](../../deploy/docs/ANALISE_LAB_WORKER.md) com o mesmo indicador e a raiz das fixtures. A descoberta automática é exclusiva da produção. Para um piloto restrito use `--os ANO:NUMERO` em vez de descoberta. O coordenador respeita a lista também nas demandas da interface.
5. Na inicialização o coordenador cria as tabelas ausentes com `CREATE TABLE IF NOT EXISTS`. A migração acrescenta tabLabWorker, tabLabLote, tabLabDemanda e tabLabControle às tabelas de preparação e capacidade já existentes. Use uma base separada por ambiente. Confirme a migração antes de habilitar `SAGRA_LAB_DISTRIBUTED=1` também na API e reiniciá-la. Mantenha acesso ao endpoint de agentes restrito à rede autorizada no proxy. A API autentica cada máquina por uma chave própria.
6. Em Configurações → Análise → Workers de análise, cadastre uma máquina. Transfira sua chave de uso individual, exibida uma vez, ao arquivo protegido de configuração. A chave permite trabalhar na fila. Evite incluí-la no instalador ou na linha de comando. A revogação exige novo cadastro com nome distinto para reativar a estação.

## Montagem do pacote

Na máquina de build Windows use Python 3.14 e o compilador do .NET Framework 4. Confira a licença de distribuição das dependências. Execute em um ambiente virtual dedicado na raiz do repositório.

```powershell
python -m pip install -r worker/analise_worker/requirements-build.txt
powershell -NoProfile -File worker/analise_worker/build.ps1
```

O build testa a geração local de mestra, prévia e miniatura e cria o ZIP em dist. Distribua o ZIP por um canal confiável. Somente os responsáveis pela publicação devem ter acesso de escrita à pasta de atualizações, tanto no compartilhamento quanto nas permissões NTFS. O SHA-256 detecta divergências entre o executável e o manifesto. Quem conseguir substituir ambos poderá distribuir código com os privilégios do usuário.

## Instalação manual por estação

1. Extraia o ZIP em uma pasta privada do usuário. Se houver uma instalação antiga como serviço, providencie a desativação dela antes de usar o mesmo cadastro.
2. Copie [config.example.json](config.example.json) para config.json. Informe a chave individual do painel e o nome exato do cadastro. Ajuste api para a URL HTTPS com o prefixo da API, source para os originais, incoming para a raiz de entrada e updateFolder para a pasta de atualizações. Use barras invertidas duplicadas no JSON. O campo mbps limita MiB/s por processo. Para uma autoridade certificadora interna, inclua ca com o caminho do PEM confiável.
3. Abra Instalar.exe normalmente. Confira os dados na confirmação. Se o arquivo config.json estiver em outro local, selecione-o quando solicitado. O instalador confere o SHA-256 e a versão, copia os arquivos para %LOCALAPPDATA%\SagraAnaliseWorker e registra SagraAnaliseWorker em HKCU\Software\Microsoft\Windows\CurrentVersion\Run.
4. Confira a conexão no painel. Proteja ou descarte a cópia inicial de config.json. Os arquivos agent.log e launcher.log ficam na pasta instalada. Políticas corporativas de execução e inicialização do Windows continuam valendo.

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
