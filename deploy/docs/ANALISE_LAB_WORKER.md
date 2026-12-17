# Serviço de preparação da Análise Lab

Para distribuir o processamento entre computadores Windows, siga o [guia da frota e da instalação manual](../../worker/analise_worker/README.md). Em produção, a API principal inicia e supervisiona o coordenador automaticamente. Para desligar a fila distribuída, configure `SAGRA_LAB_DISTRIBUTED=0`.

O serviço gera mestras, prévias e miniaturas antes da abertura da página. Em DEV grava em `D:\Archive\AnaliseLab`. O perfil de produção usa um disco fixo local em `S:\Archive\AnaliseLab`. Os dois ambientes têm a mesma estrutura por ano e OS.

## Piloto DEV

Use o Python e o perfil MySQL local do SAGRA DEV. Reserve OS sintéticas e mantenha os originais fora da raiz de derivados. Para uma OS sintética `2147480001/2098`, o exemplo abaixo espera a pasta `D:\Archive\AnaliseLab-fixtures\2098\2147480001\Original v1` e o andamento operacional de teste.

```powershell
$env:ENV = 'development'
python app/backend/analise_lab_worker.py --os 2098:2147480001 --originais-sinteticos D:\Archive\AnaliseLab-fixtures
```

O processo espera observar o mesmo conjunto de arquivos em duas verificações. A fila mantém o estado em `tabAnaliseLabPreparacao`. A raiz usa links relativos aos artefatos e recusa links ou junções fora do arquivo local previsto. A sessão de análise é vinculada quando o analista confirma a montagem.

Para conferir os gatilhos sem aceitar tarefas, acrescente `--observar`. Para supervisão no Windows, configure o executável Python do ambiente no supervisor já adotado pelo SAGRA e use o diretório da release como diretório de trabalho. Use a conta de serviço com leitura dos originais e escrita no armazenamento local. Capture a saída do processo e configure reinício em caso de falha.

Por padrão, o recebimento em Expedição, Correspondência ou SEDIR produz um inventário no log. Compare a lista com os derivados sintéticos permitidos. Para validar a exclusão no ambiente de teste, reinicie com a opção `--limpeza` e as mesmas OS sintéticas. A limpeza remove arquivos identificados no catálogo. Ela preserva os originais e as tabelas de itens, marcas e providências.

O aviso de capacidade de DEV é registrado no log e em `tabAnaliseLabVolume`. Para ensaiar a entrega no DEV, acrescente `--destinatario-teste PONTO` com o ponto sintético autorizado. Essa opção envia o aviso somente ao ponto informado. Os destinatários administrativos configurados no SAGRA são usados no perfil de produção. A reserva padrão é de 2 GiB e pode ser ajustada por `--reserva-gib`.

## Pausa e retomada

Encerre o processo pelo supervisor ou com Ctrl+C e aguarde o término. O banco preserva o catálogo e a fila. Ao iniciar novamente com os mesmos parâmetros, o serviço reaproveita mestras válidas e retoma reservas vencidas. Se um volume estiver indisponível, restaure o volume local antes de reiniciar. Para pausar exclusões, reinicie sem `--limpeza`.

A remoção física concluída libera espaço. Uma nova solicitação elegível de análise permite reconstruir as visualizações a partir dos originais preservados. Mantenha os artefatos e os registros de fila ao voltar à versão anterior.

A habilitação em produção exige homologar o processo Windows com a conta de serviço, o volume físico, a API e a recuperação de falhas. O piloto de DEV usa OS específicas. A opção `--descobrir` fica disponível apenas para a execução de produção autorizada.
