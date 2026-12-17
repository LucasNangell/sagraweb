# SAGRA Análise Worker

Cada estação é instalada manualmente. Depois disso o Windows inicia o serviço mesmo sem login. O SAGRA gerencia credenciais, reservas, limites e a autorização de atualizar cada agente.

## Preparação do ambiente

1. Instale a release da API e SPA pelo fluxo de continuidade do repositório. Mantenha a opção distribuída desligada enquanto houver trabalhos locais em andamento. Preserve os originais, o catálogo e a pasta de derivados.
2. No servidor, reserve o volume fixo `S:\Archive\AnaliseLab` em produção ou `D:\Archive\AnaliseLab` em DEV. Compartilhe somente a subpasta `incoming` para entrada. Crie sob ela uma pasta por máquina com o mesmo nome do cadastro. Conceda alteração somente à conta de computador correspondente, por exemplo `DOMINIO\SEFOC-01$`, e controle ao coordenador. Restrinja a leitura dos originais às estações autorizadas. Mantenha o catálogo e as imagens publicadas fora do compartilhamento gravável.
3. Configure `SAGRA_LAB_SOURCE_ROOT` no coordenador com o diretório ancestral das pastas de OS tal como o backend as resolve. O caminho UNC em `source` na estação deve apontar para a mesma raiz. Use compartilhamentos UNC, pois o serviço não herda as unidades mapeadas do usuário. A conta NetworkService usa a identidade do computador no domínio.
4. Configure `SAGRA_LAB_DISTRIBUTED=1` no coordenador e execute uma única instância supervisionada de `python app/backend/analise_lab_worker.py --descobrir` em produção. No piloto DEV use o comando de OS sintética do [guia do coordenador](../../deploy/docs/ANALISE_LAB_WORKER.md) com o mesmo indicador e a raiz das fixtures. A descoberta automática é exclusiva da produção. Para um piloto restrito use `--os ANO:NUMERO` em vez de descoberta. O coordenador respeita a lista também nas demandas da interface.
5. Na inicialização o coordenador cria as tabelas ausentes com `CREATE TABLE IF NOT EXISTS`. A migração acrescenta tabLabWorker, tabLabLote, tabLabDemanda e tabLabControle às tabelas de preparação e capacidade já existentes. Use uma base separada por ambiente. Confirme a migração antes de habilitar `SAGRA_LAB_DISTRIBUTED=1` também na API e reiniciá-la. Mantenha acesso ao endpoint de agentes restrito à rede autorizada no proxy. A API autentica cada máquina por uma chave própria.
6. Em Configurações → Análise → Workers de análise, cadastre uma máquina. Transfira sua chave de uso individual, exibida uma vez, ao arquivo protegido de configuração. A chave permite trabalhar na fila. Evite incluí-la no instalador ou na linha de comando. A revogação exige novo cadastro com nome distinto para reativar a estação.

## Montagem do pacote

Na máquina de build Windows use Python 3.14, compilador do .NET Framework 4 e o certificado de assinatura de código da organização em CurrentUser/My. Confira a licença de distribuição das dependências. A partir da raiz do repositório execute em um ambiente virtual dedicado:

```powershell
python -m pip install -r worker/analise_worker/requirements-build.txt
powershell -NoProfile -File worker/analise_worker/build.ps1 -Certificate <impressao-digital>
```

O build testa a geração local de mestra, prévia e miniatura. Sem certificado gera arquivos para ensaio local com `AnaliseAgent.exe --self-test`. O instalador valida as assinaturas. Distribua o conteúdo assinado de `dist` e o modelo de configuração, sem compartilhar chaves. Valide o certificado do instalador por canal confiável antes de executá-lo.

## Instalação manual por estação

Copie o modelo [config.example.json](config.example.json) como `config.json` em uma pasta acessível somente ao administrador. Ajuste nome, chave, endereço HTTPS da API incluindo o prefixo, originais e entrada. O campo `mbps` é o teto em MiB/s por processo. Para uma autoridade certificadora interna inclua `ca` com o caminho de um arquivo PEM confiável legível pelo serviço.

Na pasta do pacote assinado, abra PowerShell como administrador e execute com os valores da rede:

```powershell
.\install.ps1 -Config C:\Restrito\config.json -Thumbprint <impressao-digital> -UpdateFolder \\servidor\AnaliseUpdates
Get-Service SagraAnaliseWorker
```

O instalador cria o serviço com início automático atrasado, configura recuperação, inicia e aguarda comunicação autenticada. Confirme a máquina conectada no painel. Proteja ou descarte a cópia de configuração usada para instalar. O log local fica em `%ProgramData%\SagraAnaliseWorker\agent.log`. O instalador recusa diretórios existentes. Em caso de falha, confira o serviço e o log antes de repetir.

## Operação e recuperação

- O coordenador verifica a estabilidade em ciclos distintos. Na SEFOC o recebimento sem observação ou com indicação de arquivo/análise, a saída para o setor e a execução de análise iniciam a preparação. O agente abre uma cópia local e informa as dimensões e o hash. Os lotes seguintes geram imagens. A publicação central confere reserva, hash e formato. A prévia parcial apresenta as páginas contíguas já validadas.
- Os perfis econômico, equilibrado e dedicado admitem 1, 2 e 4 lotes por estação. CPU e RAM do sistema condicionam a admissão de novos lotes. As transferências interrompidas são repetidas por lote. O cache local é limitado a 8 GiB e 24 horas quando o agente está livre. O coordenador remove transferências órfãs após 24 horas. A limpeza de trabalhos encerrados continua separada pela opção `--limpeza`.
- A reserva vence em 120 segundos. Na terceira tentativa sem sucesso, consulte o erro no painel. Pause a fila para impedir novas reservas. A revogação invalida as reservas da estação. Remova também o acesso da conta de computador nos compartilhamentos.
- Para atualizar, aumente VERSION em agent.py e compile com o mesmo certificado. Disponibilize o novo AnaliseAgent.exe assinado em uma pasta UNC de leitura para as máquinas e escrita somente para os responsáveis pelo build. Para piloto, suspenda a atualização nas outras máquinas antes de publicar. O agente consulta a pasta ao iniciar e a cada 15 minutos, após concluir os lotes ativos. O supervisor valida assinatura, produto e versão crescente. Restaura o anterior se não houver comunicação em 100 segundos. Mudanças do supervisor, configuração ou certificado exigem manutenção manual.
- Homologue duas estações com um PDF de mais de 32 páginas. Teste pausa, interrupção, recuperação, nova revisão, corte, flipbook, reinício sem login e atualização com retorno. Confira os POSTs autenticados pela intranet e pelo proxy autorizado. Meça tempo, CPU, tráfego e espaço antes de expandir.
- Para voltar ao modo anterior, pause a fila, aguarde a conclusão dos lotes, pare os serviços e o coordenador, desative o indicador na API e no coordenador e reinicie os processos legados. Preserve tabelas e arquivos. Para voltar à frota reative primeiro o coordenador e depois a API e as estações.
