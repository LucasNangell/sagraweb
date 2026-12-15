# Revisão da biblioteca de problemas técnicos

Gerado por `app/backend/scripts/migrar_problemas_padrao.py`. Edite o **JSON** (este arquivo é só leitura).
Cada providência é uma opção («ou» entre elas); linhas dentro de uma opção são passos da mesma opção.

## Arquivo

### #13 — Arquivo .pdf com falha no carregamento (7 usos)

**Descrição:** Ao abrir arquivo, o mesmo apresenta uma grande demora na exibição das páginas, dificultando a continuidade do processo de produção

1. `cliente_corrige` Encaminhar novo arquivo .pdf procurando antes fazer uma revisão no arquivo aberto em busca de elementos muito complexos como lente, sombreamentos, degradê, elementos vetoriais com excesso de pontos, etc

### #14 — Arquivo com Capa e Miolo juntos (46 usos)

**Descrição:** Capas e Miolo montados num mesmo arquivo

1. `cliente_corrige` Encaminhar Capas e Miolo em arquivos .pdf separados, sendo o arquivo da Capa composto por quatro páginas na sequência: 1ª, 2ª, 3ª e 4ª Capa

**Observações ao cliente:** Observação:  Por padrão as Capas não recebem numeração de página

**Nota interna (SEFOC):** Se a encadernação for do tipo SEM Lombada fazer a separação dos arquivos

### #15 — Arquivo desmembrado (10 usos)

**Descrição:** As páginas da publicação foram encaminhadas em múltiplos arquivos ao invés de um arquivo único com todas as páginas na sequência  Nomes dos arquivos não permitem identificar a sequência que as páginas devem ser montadas

1. `cliente_corrige` Encaminhar arquivo .pdf único, com todas as páginas na sequência de leitura desejada<br>Havendo necessidade de envio de arquivo desmembrado, deverão ser encaminhados arquivos com nomes que permitam identificar a sequência das páginas ou Capas

### #16 — Arquivo em formato .pdf pendente de ajustes pela Gráfica (1 usos)

**Descrição:** O arquivo .pdf possui problemas que serão resolvidos pela Pré-Impressão, difíceis de serem feitos no arquivo fechado

1. `cliente_corrige` Encaminhar arquivo aberto para facilitar os ajustes que serão feitos pela Gráfica

### #17 — Arquivo em formato aberto, mas não empacotado (2 usos)

**Descrição:** Foi encaminhado arquivo digital aberto, mas sem o devido empacotamento com a inclusão das fontes, imagens linkadas, etc

1. `cliente_corrige` Encaminhar arquivo fechado em formato .pdf
2. `cliente_corrige` Encaminhar arquivo empacotado, utilizando o recurso de empacotamento nativo do aplicativo utilizado para a construção do arquivo

### #18 — Arquivo em formato inadequado (13 usos)

**Descrição:** Arquivo encaminhado em formato .doc (Word), .xls (Excel) , .ppt (Power Point)  Arquivo em formato .pdf bloqueado e protegido contra edição, impedindo a continuidade do processo de produção

1. `cliente_corrige` Encaminhar arquivo convertido para .pdf, utilizando, por exemplo, uma impressora virtual<br>Encaminhar arquivo .pdf com todas as permissões de edição

## Divergências na OS

### #29 — Divergências na OS - ajustes de CotaTiragem (0 usos)
> ⚠ título do HTML difere: 'Divergências na OS - ajustes de Cota/Tiragem'

**Descrição:** Quando houver alteração de OS com impacto na Cota/Tiragem, usar o texto a seguir

1. `cliente_corrige` Neste caso será feita alteração na Tiragem para manter a cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho<br>Neste caso informar qual deverá ser a nova Cota e a nova Tiragem, considerando as seguintes opções:<br>Opções após ajuste para 28 páginas Cor e 44 Pb<br>Opções após ajuste para 72 páginas Cor<br>Neste caso informar qual deverá ser a nova Cota e a nova Tiragem, considerando as seguintes opções:<br>Valor originais<br>custo unitário de 56<br>Tiragem: 209 exemplares<br>Cota: 11.704<br>Opções de TIRAGEM e COTA após ajustes na OP com o novo unitário de 64<br>1ª opção: mantendo TIRAGEM original<br>Tiragem: 209 Cota: 13.376<br>2ª opção: mantendo COTA (próxima à) original<br>Tiragem: 182 Cota: 11.648<br>3a opção: informar outros valores de TIRAGEM e COTA com o apoio da Seção de Controle de Cotas Gráficas (ramal 6-2715)

### #87 — Divergências na OS - Cores (0 usos)
> ⚠ título do HTML difere: 'Divergências na OS'

**Descrição:** OS: miolo PB  Arquivo: textos coloridos nas páginas ...

1. `cliente_corrige` Encaminhar novo arquivo .pdf, convertendo as páginas para a especificação de cores da OS
2. `grafica_ajusta` Autorizar a alteração da OS para se adequar ao arquivo, com o consequente ajuste de Tiragem/Cota, neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho

### #30 — Divergências na OS - Formato Final (369 usos)
> ⚠ título do HTML difere: 'Divergências na OS'

**Descrição:** OS: A4 (297 x 210mm)  OS: A5 (148,5 x 210mm

1. `cliente_corrige` Encaminhar novo arquivo .pdf no formato final indicado na OS, com sangria de 5mm e devidas marcas de corte, Conforme as medidas a seguir:Largura (considerando o formato final desejado): 5mm (sangria) + 148,5 mm (arte da 4ª capa) + {{medida_mm}}mm (lombada) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = {{medida_mm_2}}mm Altura (considerando o formato final desejado): 5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `grafica_ajusta` Autorizar o ajuste do arquivo pela Gráfica para se adequar a OS, com a consequente redução ou ampliação no tamanho das letras e imagens de todas as páginas, a depender do ajuste necessário

### #86 — Divergências na OS - Quantidade de páginas (0 usos)
> ⚠ título do HTML difere: 'Divergências na OS'

**Descrição:** Formato Final  OS: A4 (297 x 210mm)  OS: A5 (148,5 x 210mm)  Arquivo PDF:  Quantidade de páginas  OS: {{valor}} páginas (4 págs. de Capa + {{valor_2}} págs. de Miolo)  Arquivo: {{valor_3}} páginas de Miolo  Cores  OS: miolo PB  Arquivo: textos coloridos nas páginas ...  Tiragem:  Orçamento: 550 exemplares  OS: 550 exemplares

1. `cliente_corrige` Formato Final<br>Encaminhar novo arquivo .pdf no formato final indicado na OS, com sangria de 5mm e devidas marcas de corte, Conforme as medidas a seguir:<br>Largura (considerando o formato final desejado):<br>5mm (sangria) + 148,5 mm (arte da 4ª capa) + {{medida_mm}}mm (lombada) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = {{medida_mm_2}}mm<br>Altura (considerando o formato final desejado):<br>5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `grafica_ajusta` Autorizar o ajuste do arquivo pela Gráfica para se adequar a OS, com a consequente redução ou ampliação no tamanho das letras e imagens de todas as páginas, a depender do ajuste necessário<br>Páginas<br>Encaminhar novo arquivo .pdf com a quantidade de páginas correta
3. `grafica_ajusta` Autorizar o ajuste na OS, com o consequente ajuste de Tiragem/Cota. Neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho<br>Cores<br>Encaminhar novo arquivo .pdf, convertendo as páginas para a especificação de cores da OS
4. `grafica_ajusta` Autorizar a alteração da OS para se adequar ao arquivo, com o consequente ajuste de Tiragem/Cota, neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho

**Nota interna (SEFOC):** Confirmar as especificações da OS

### #88 — Divergências na OS - Tiragem (0 usos)
> ⚠ título do HTML difere: 'Divergências na OS'

**Descrição:** Formato Final  OS: A4 (297 x 210mm)  OS: A5 (148,5 x 210mm)  Arquivo PDF:  Quantidade de páginas  OS: {{valor}} páginas (4 págs. de Capa + {{valor_2}} págs. de Miolo)  Arquivo: {{valor_3}} páginas de Miolo  Cores  OS: miolo PB  Arquivo: textos coloridos nas páginas ...  Tiragem:  Orçamento: 550 exemplares  OS: 550 exemplares

1. `cliente_corrige` Formato Final<br>Encaminhar novo arquivo .pdf no formato final indicado na OS, com sangria de 5mm e devidas marcas de corte, Conforme as medidas a seguir:<br>Largura (considerando o formato final desejado):<br>5mm (sangria) + 148,5 mm (arte da 4ª capa) + {{medida_mm}}mm (lombada) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = {{medida_mm_2}}mm<br>Altura (considerando o formato final desejado):<br>5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `grafica_ajusta` Autorizar o ajuste do arquivo pela Gráfica para se adequar a OS, com a consequente redução ou ampliação no tamanho das letras e imagens de todas as páginas, a depender do ajuste necessário<br>Páginas<br>Encaminhar novo arquivo .pdf com a quantidade de páginas correta
3. `grafica_ajusta` Autorizar o ajuste na OS, com o consequente ajuste de Tiragem/Cota. Neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho<br>Cores<br>Encaminhar novo arquivo .pdf, convertendo as páginas para a especificação de cores da OS
4. `grafica_ajusta` Autorizar a alteração da OS para se adequar ao arquivo, com o consequente ajuste de Tiragem/Cota, neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho

**Nota interna (SEFOC):** Confirmar as especificações da OS

## Formato final

### #53 — Formato Final fora do padrão para o produto (2 usos)

**Descrição:** Formato final das páginas está fora do padrão do produto oferecido pela Gráfica

1. `cliente_corrige` Encaminhar novo arquivo .pdf em um dos formatos pré-definidos (A5, A4, A3)
2. `grafica_ajusta` Autorizar o ajuste do arquivo pela Gráfica para o formato adequado, com a consequente alteração das margens brancas do Miolo

### #56 — Formato Final fora dos limites (1 usos)

**Descrição:** O formato final excede limites suportados pelos equipamentos de impressão da Gráfica.      Equipamento   Formato Mínimo   Formato Máximo       Offset KOMORI   200 x 280mm   540 x 750mm       Offset SM 74   280 x 220mm   740 x 530mm       Digital SIELT   -   660 x 300mm

1. `cliente_corrige` Encaminhar novo arquivo .pdf com formato final alterado para o formato máximo suportado.

### #54 — Formato Final fora dos limites de acabamento (0 usos)

**Descrição:** O formato final do arquivo excede os limites de produção impostos pelos equipamentos de acabamento da Gráfica  A seguir as medidas máximas possíveis  Largura: 560mm, considerando a capa aberta e já incluídas a lombada e a área de sangria;  Altura: 540mm

1. `cliente_corrige` Manter o formato e alterar a encadernação de lombada / grampo canoa para espiral
2. `cliente_corrige` Reduzir o formato final da publicação (capa e miolo) para, no máximo, 560mm de largura (formato aberto), já incluídas a lombada e a área de sangria

### #55 — Formato final fora dos limites de impressão (2 usos)

**Descrição:** Formato final excede limites suportados pelos equipamentos de impressão da Gráfica  Digital:  SIELT: 660 x 300mm  SEFOC - Plotter: 960 x 660mm. Formato maior?  Offset:  KOMORI:  Formato mínimo: 200 (compr) x 280mm (largura)  Formato máximo: 540 (compr) x 750mm (largura)  Mancha Gráfica máxima: 520 x 740mm (só frente)  SM 74:  Formato mínimo: 280 (compr) 220mm (largura)  Formato máximo: 740 (compr) 530mm (largura)  Mancha Gráfica máxima: 510 x 730mm (Reversão)  PM 52:  Formato mínimo: 150 (compr) x 120mm (largura)  Formato máximo: 520 (compr) x 370mm (largura)  Mancha Gráfica máxima: 510 x 350mm (só frente)  CATU:  Formato mínimo: 300 (compr) 300mm (largura)  Formato máximo: 656 (compr) 470mm (largura)  Mancha Gráfica máxima: 646 x 450mm (Reversão)

1. `cliente_corrige` Encaminhar novo arquivo .pdf com formato final alterado para o formato máximo: {{valor}} x {{medida_mm}}mm

### #76 — Padrão de Cartão de Visita não atendido (0 usos)
> ⚠ sem providências

**Descrição:** A arte encaminhada não segue os padrões de Cartão de Visita estabelecidos pela CGraf  Opção 1:  SEFOC elaborar arte seguindo os padrões e aguardar concordância do cliente  Opção 2:  SEFOC Preparar arte fora do padrão CGraf, seguindo original encaminhado  Opção 3:  Manter arte do Cartão fora do padrão da CGraf  No e-mail de prova orientar o cliente que se quiser o cartão conforme modelo encaminhado, deverá encaminhar arquivo digital finalizado em PDF.


## Paginação e montagem

### #47 — Espelhamento entre páginas (34 usos)

**Descrição:** Imagens entre as páginas # e # estão desencontradas, não se encaixarão corretamente quando as páginas se juntarem no produto final. As duas imagens não formarão uma imagem contínua

1. `cliente_corrige` Enviar novo arquivo .pdf corrigindo o espelhamento das imagens, de maneira que se encaixem corretamente
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #68 — Múltiplo de 4 não atendido (13 usos)

**Descrição:** Arquivo contém {{valor}} páginas, não atendendo a quantidade múltipla de 4 necessária para a continuidade do trabalho

1. `cliente_corrige` Encaminhar novo arquivo .pdf com a quantidade de páginas necessária, para atender o múltiplo de 4 devem ser removidas {{valor_2}} ou incluídas {{valor_3}} páginas
2. `cliente_corrige` Informar onde deverão ser inseridas as páginas brancas adicionais necessárias ou quais páginas deverão ser excluídas

**Observações ao cliente:** Observação:  Com a alteração na quantidade de páginas será feito o consequente ajuste de Tiragem/Cota, neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho

### #77 — Páginas no arquivo - distribuição e montagem inadequadas (23 usos)
> ⚠ sem providências

**Descrição:** O arquivo contém páginas imposicionadas lado a lado, o que dificulta o processo de produção  Providencias:  Encaminhar novo arquivo .pdf com as páginas individualizadas e na sequência de leitura desejada


### #78 — Páginas no arquivo - distribuição inadequadamente pela área de impressão (0 usos)
> ⚠ sem providências

**Descrição:** O arquivo foi montado já com a distribuição da página por toda a área de impressão, o que dificulta o processo de produção  Providencias:  Encaminhar novo arquivo .pdf com as páginas individualizadas e na sequência de leitura desejada


### #82 — Sequência de capas incorreta (14 usos)

**Descrição:** A sequência das capas parece estar incorreta  A sequência das capas está invertida, 4ª Capa na posição da 1ª Capa e vice-versa

1. `cliente_corrige` Encaminhar novo arquivo .pdf, garantindo que as capas estejam na sequência de leitura desejada<br>Encaminhar novo arquivo .pdf, trocando a posição da 1ª e 4ª Capa

### #83 — Sequência de páginas fora do padrão (58 usos)

**Descrição:** O arquivo foi montado com posicionamento e distribuição de páginas fora do padrão, como segue:  Sumário/ Folha de rosto  Página em branco/ Agradecimentos  Início do conteúdo (Pág. 07)

1. `cliente_corrige` Enviar novo arquivo .pdf, invertendo a ordem das páginas 01 e 02<br>Enviar novo arquivo .pdf. reposicionando as páginas mencionadas conforme padrão a seguir:<br>Folha de Rosto/ Página em branco<br>Agradecimentos/ Página em branco<br>Sumário/ Página em branco<br>Apresentação/ Página em branco<br>Início do conteúdo (Pág. 09)
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Observações ao cliente:** Observação:  Manter a quantidade total de páginas como múltiplo de quatro  Após o reposicionamento das páginas, verificar a necessidade de renumeração das páginas do miolo e a correção dos números no Sumário  Reposicionar as páginas adequadamente, incluindo páginas em branco onde for necessário  Com a alteração na quantidade de páginas será feito o consequente ajuste de Tiragem/Cota, neste caso será feita alteração na Tiragem para manter a Cota original do pedido, exceto se houver manifestação diferente pelo solicitante do trabalho

### #84 — Sequência de páginas incorreta (9 usos)

**Descrição:** A sequência de páginas do Miolo está incorreta

1. `cliente_corrige` Encaminhar novo arquivo .pdf, garantindo que as páginas estejam na sequência de leitura desejada

## Numeração de páginas

### #75 — Numeração de páginas (0 usos)

**Descrição:** Problemas: Ausente, excessiva (em páginas em branco), desalinhada ou invertida (par/ímpar).

1. `cliente_corrige` Encaminhar novo arquivo .pdf do miolo com a numeração correta e posicionada adequadamente (centro ou espelhada).

### #69 — Numeração de páginas - alinhamento inconsistente (197 usos)

**Descrição:** Numeração de páginas desalinhada no sentido vertical  Numeração de páginas desalinhada no sentido horizontal. Esta falha fica perceptível para o leitor à medida que ele folheia as páginas da publicação

1. `cliente_corrige` Encaminhar novo arquivo .pdf do miolo padronizando a posição dos números em relação às margens em todas as páginas da publicação
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #70 — Numeração de páginas - posicionamento inadequado (52 usos)

**Descrição:** Numeração de páginas alinhada para um só lado em todas as páginas

1. `cliente_corrige` Encaminhar novo arquivo .pdf corrigido, posicionando toda a numeração para o centro das páginas ou à esquerda nas páginas pares e à direita nas ímpares

### #71 — Numeração de páginas - posição invertida (24 usos)

**Descrição:** A numeração de páginas do miolo está invertida: Páginas pares estão com número posicionado à direita e as ímpares à esquerda

1. `cliente_corrige` Encaminhar arquivo .pdf corrigido, posicionando os números das páginas ímpares à direita e das pares à esquerda
2. `cliente_corrige` Reposicionar a numeração no centro

### #72 — Numeração de páginas - sequência inadequada (87 usos)

**Descrição:** Por padrão as capas não são contadas nem numeradas e não devem ser consideradas na numeração do Miolo  A sequência da numeração está incorreta:  Página {{paginas}} numerada como {{valor}}, a numeração segue incorreta daí em diante  Observação:  Todas as páginas do miolo devem ser consideradas para a contagem (iniciando-se pela Folha de Rosto), mas a numeração normalmente só é exibida a partir da primeira página ímpar após o Sumário

1. `cliente_corrige` Encaminhar novo arquivo .pdf do miolo com a numeração de páginas correta. Ajustar o Sumário caso necessário
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #73 — Numeração de páginas ausente (97 usos)

**Descrição:** Arquivo foi encaminhado com as páginas sem numeração sequencial  A falta da numeração favorece a ocorrência de erros no posicionamento das páginas durante a etapa de encadernação

1. `cliente_corrige` Encaminhar novo arquivo .pdf do miolo, com as páginas numeradas. Os números devem estar centralizados ou posicionados nas extremidades
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Nota interna (SEFOC):** o cliente só poderá optar pela impressão sem a numeração nas páginas caso as páginas tenham diferenças facilmente identificáveis entre sim, como no caso de Catálogos de Arte, por exemplo

### #74 — Numeração de páginas excessiva (95 usos)

**Descrição:** Por padrão páginas pré-textuais, em branco ou de separação de Capítulo não recebem numeração impressa:  Páginas {{paginas}} estão numeradas

1. `cliente_corrige` Encaminhar novo arquivo .pdf corrigido, excluindo a numeração dessas páginas
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

## Margens

### #65 — Mancha gráfica com margem abaixo de 7mm (247 usos)
> ⚠ alerta SEFOC vazio

**Descrição:** Foram constatados elementos gráficos muito próximos das bordas de página, não respeitando a margem de segurança para refile:  Elementos do rodapé estão a menos de 2mm da borda inferior  Página {{paginas}}:

1. `cliente_corrige` Enviar novo arquivo .pdf, deixando uma distância de pelo menos 7mm entre elementos gráficos e as marcas de corte. A margem de segurança mínima para refile é de 5mm
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Observações ao cliente:** Para AEROGRAMAS/MALAS diretas que exigirem cola/picote, é necessário deixar uma margem mínima de 15mm  Margem de segurança para impressão digital sem refile: 7mm

### #66 — Mancha gráfica muito próxima da lombada (13 usos)

**Descrição:** Elementos gráficos da capa estão muito próximos da borda interna, serão prejudicados pela dobra do “bigode”

1. `cliente_corrige` Encaminhar novo arquivo .pdf de capa, deixando um espaço mínimo de 12mm entre os elementos gráficos e a dobra da lombada (7mm da dobra do bigode + 4mm de margem)
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Observações ao cliente:** Dicas  No processo de acabamento tipo lombada, a parte interna da primeira e última página do miolo é colada na capa para dar sustentação à colagem das páginas na lombada. Essa pequena parte das páginas coladas à capa é chamada de “bigode”, a tendência é que ao abrir o livro surja a dobra do bigode na 1ª e 4ª capa.

### #67 — Margens do Miolo inconsistentes (20 usos)

**Descrição:** Margens das páginas pares e das ímpares apresentam medidas inconsistentes  Margens com medidas diferentes em determinadas páginas do arquivo

1. `cliente_corrige` Encaminhar novo arquivo .pdf, igualando as margens nas páginas pares e ímpares, de preferência mantendo as margens internas maiores que as externas
2. `cliente_corrige` Encaminhar novo arquivo .pdf, deixando as margens esquerda e direita de todas as páginas com a mesma medida
3. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

## Sangria

### #80 — Sangria ausente (523 usos)

**Descrição:** Ausência de sangria para a correta impressão dos elementos gráficos que devem ser impressos até a borda das páginas:  1ª Capa: box vermelho  Páginas {{paginas}}:  Sangria mínima sugerida: 5mm  Sangria mínima aceita: 3mm

1. `cliente_corrige` Encaminhar novo arquivo .pdf incluindo sangria de 5mm e as devidas marcas de corte<br>Após a criação da área de sangria o arquivo deverá ter ao final as seguintes medidas:<br>Largura (considerando o formato final desejado):<br>5mm (sangria) + 148,5 mm (arte da 4ª capa) + {{medida_mm}}mm (lombada) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = {{medida_mm_2}}mm<br>Altura (considerando o formato final desejado):<br>5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `cliente_corrige` Corrigir o arquivo criando margem interna branca de 10mm, dessa forma descartando a necessidade de criação da sangria
3. `grafica_ajusta` Autorizar o ajuste do arquivo pela Gráfica, com o consequente surgimento de margens brancas e redução no tamanho das letras e imagens de todas as páginas

**Observações ao cliente:** Dicas  Sangria e Marcas de Corte  As marcas de corte indicam o local do refile, ou corte das páginas que determina o formato final da publicação.  No exemplo é possível observar que na parte superior da figura não há sangria, pois a imagem não vai até a linha de corte horizontal onde será a borda do papel após o acabamento. A sangria nesse caso não é necessária caso o designer queira manter a margem branca acima da imagem.  Já na parte lateral esquerda, a figura vai além da marca de corte vertical (parte mais esbranquiçada com a seta em cima)  Essa área extra que vai além da marcar de corte lateral esquerda é a Sangria.  A Sangria é necessária quando se deseja que a imagem seja impressa até a borda do papel, para evitar que no resultado final haja um filete branco entre a borda do papel e a imagem, no caso do corte sofrer alguma variação durante a produção.

### #81 — Sangria com elementos gráficos excessivos (129 usos)

**Descrição:** Arquivo apresenta Área de Sangria (espaço além das marcas de corte) com elementos em excesso, que dificultam o processo de produção

1. `cliente_corrige` Encaminhar novo arquivo mantendo apenas as marcas de corte e a sangria, retirando as Barras de Calibragem de cor, marcas de registro, etc

**Observações ao cliente:** Dicas

**Nota interna (SEFOC):** Encaminhar como Problema apenas se não for possível a retirada pela Gráfica, no caso de publicações com muitas páginas ou se a retirada prejudicar a arte

## Lombada

### #19 — Arte da lombada posicionada de forma inadequada (9 usos)

**Descrição:** Texto da Lombada não está centralizado na espessura:  Texto deslocado para a direta / esquerda

1. `cliente_corrige` Encaminhar novo arquivo .pdf de capa, ajustando a posição do texto da Lombada
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #61 — Lombada ausente (33 usos)

**Descrição:** Arte da Capa foi montada sem a Lombada  Considerando que a publicação vai ultrapassar o limite para encadernação tipo Grampo Canoa, será necessária a inclusão da lombada com a espessura indicada pela Gráfica

1. `cliente_corrige` Encaminhar arquivo .pdf com a Capa aberta, incluindo lombada, área de sangria e marcas de corte, conforme medidas a seguir:<br>Largura (considerando o formato final desejado):<br>5mm (sangria) + 148,5 mm (arte da 4ª capa) + {{medida_mm}}mm (lombada) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = {{medida_mm_2}}mm<br>Altura (considerando o formato final desejado):<br>5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema, caso em que o trabalho será impresso com uma Lombada branca criada pela própria Gráfica

**Observações ao cliente:** Dicas  Lombada  Montagem do arquivo de capa com a Lombada:  Observação:  Não é necessário páginas de arquivo para 2ª e 3ª Capa caso estejam em branco

### #60 — Lombada ausente ou inadequada (0 usos)
> ⚠ imagem descartada (não há arquivo de imagem no modelo); texto fora de bloco conhecido: '[IMAGEM: Diagrama de Montagem Capa Aberta]'

**Descrição:** Arte da Capa foi montada sem a Lombada necessária ou com lombada quando será grampo canoa.

1. `cliente_corrige` Encaminhar arquivo .pdf com a Capa aberta, incluindo lombada, sangria e marcas de corte.<br>Cálculo de largura: 5mm (sangria) + 4ª capa + Lombada + 1ª capa + 5mm (sangria).

### #62 — Lombada desrespeitada (8 usos)

**Descrição:** Elementos gráficos da 1ª e 4ª Capa estão invadindo a área de lombada  Textos da 1ª e 4ª Capa estão invadindo a área de lombada

1. `cliente_corrige` Encaminhar novo arquivo .pdf com os elementos gráficos / textos reposicionados fora da lombada

### #63 — Lombada inadequada - ajustar medida (134 usos)

**Descrição:** Arquivo da capa foi montado com lombada de {{medida_mm}}mm. No entanto, considerando as características do trabalho, será necessária lombada de {{medida_mm_2}}mm

1. `cliente_corrige` Encaminhar novo arquivo .pdf da capa com a lombada ajustada para {{medida_mm_3}}mm

### #64 — Lombada inadequada - retirar (7 usos)

**Descrição:** Arquivo da capa foi montado com lombada, no entanto, a publicação será feita com acabamento Grampo Canoa

1. `cliente_corrige` Encaminhar novo arquivo .pdf com arte da Capa sem lombada, conforme as medidas a seguir:<br>Largura (considerando o formato final desejado):<br>5mm (sangria) + 148,5 mm (arte da 4ª capa) + 148,5mm (arte da 1ª capa) + 5mm (sangria) = 307mm<br>Altura (considerando o formato final desejado):<br>5mm (sangria na parte superior) + 210mm (arte) + 5mm (sangria na parte inferior) = 220mm
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema, prejudicando assim o planejamento estético da Capa

**Nota interna (SEFOC):** Eventualmente a SEFOC poderá fazer a remoção da lombada

## Acabamento

### #1 — Acabamento - Correção de Creep impedida (2 usos)

**Descrição:** O trabalho com acabamento grampo canoa exige correção de Creep, mas não atende os requisitos:  Espelhamento de imagens ou textos próximo ao centro do miolo: Páginas {{paginas}}  Margem interna das páginas menor que 12mm (Ajuste consome cerca de 5mm): Páginas {{paginas_2}}  A correção desloca o conteúdo das páginas para a margem interna à medida que chega ao centro do Miolo, para evitar a apara indevida do conteúdo das margens externas  Dicas  Creep acontece devido o acabamento em grampo canoa, o conteúdo no centro do livreto ficará mais próximo da borda externa das páginas do que aqueles no início ou no fim. O mesmo vale para elementos repetidos como números de página, abas, bordas e muito mais. Isso pode causar bordas desalinhadas e outros problemas que fazem o livreto parecer desarticulado e mal impresso. Em casos de deslizamento severo de grampeamento, por causa da grande quantidade de páginas, há uma possibilidade de que o conteúdo possa realmente ser aparado.

1. `cliente_corrige` Encaminhar novo arquivo .pdf reposicionando a imagem espelhada para as páginas {{paginas_3}}, distante da parte central do Miolo<br>Encaminhar novo arquivo .pdf aumentando a margem interna das páginas para 12mm
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema, ciente de que a margem interna ficará mais estreita devido o ajuste. Espelhamento e conteúdo das margens internas ficarão comprometidos
3. `imprimir_como_esta` Autorizar a impressão dispensando a correção de Creep. A numeração ficará desalinhada e o conteúdo das margens externas poderá ser aparado no refile final

**Nota interna (SEFOC):** Critério para uso do Creeping: Livretos grampo canoa com Miolo AP 75g de 40 a 88 páginas

### #2 — Acabamento - Dobras com medidas inadequadas (51 usos)

**Descrição:** Foi utilizada medida inadequada no espaço entre as dobras, o que irá impedir o fechamento correto do folder durante a etapa de acabamento

1. `cliente_corrige` Encaminhar novo arquivo .pdf, reposicionando as dobras para que as páginas encaixem corretamente ao serem dobradas<br>Sugerimos as seguintes medidas:<br>Frente: 97 / 100 / 100mm<br>Verso: 100 / 100 / 97mm<br>Caso necessário, ajustar a arte às novas medidas<br>Aplicar sangria de 5mm e devidas marcas de corte e dobra<br>No formato A3 paisagem, as medidas entre as dobras deverão ser as seguintes:<br>Frente: 137 / 141,5 / 141,5mm<br>Verso: 141,5 / 141,5 / 137mm<br>Caso necessário, ajustar a arte às novas medidas<br>Aplicar sangria de 5mm e devidas marcas de corte e dobra

### #3 — Acabamento - Falta de orientações para dobra (5 usos)

**Descrição:** Arquivo não apresenta marcas de dobra, que indicam a posição das dobras  Trabalho terá acabamento com dobras diferenciadas, mas não foi encaminhado modelo impresso das dobras

1. `cliente_corrige` Encaminhar novo arquivo .pdf com as devidas marcas de dobra<br>Encaminhar modelo de dobra impresso

### #4 — Acabamento - Furos muito próximos da área de corte (9 usos)

**Descrição:** A posição dos furos está muito próxima da borda

1. `cliente_corrige` Encaminhar novo arquivo .pdf com furos a 10mm do corte final

### #5 — Acabamento - Furos sem modelo indicando a posição (7 usos)

**Descrição:** A indicação das posições dos furos não consta do arquivo encaminhado, ou em qualquer modelo impresso

1. `cliente_corrige` Encaminhar arquivo .pdf incluindo a indicação da posição dos furos
2. `cliente_corrige` Encaminhar modelo impresso demonstrando a posição

### #8 — Acabamento - Marcas de corte (7 usos)

**Descrição:** Duplicadas, invadindo a arte ou ausentes.

1. `cliente_corrige` Enviar novo arquivo .pdf corrigido, mantendo apenas as marcas de corte que indicam o formato final do trabalho, distantes pelo menos 3mm da arte.

### #6 — Acabamento - marcas de corte duplicadas (3 usos)

**Descrição:** Arquivo apresenta marcas de corte duplicadas, sobrepostas

1. `cliente_corrige` Enviar novo arquivo .pdf corrigido, mantendo apenas as marcas de corte que indicam o formato final do trabalho

### #7 — Acabamento - marcas de corte invadindo a arte (30 usos)

**Descrição:** O arquivo .pdf contém marcas de corte que ficarão aparentes na versão impressa, pois estão invadindo a mancha gráfica

1. `cliente_corrige` Encaminhar novo arquivo .pdf com marcas de corte distantes pelo ao menos 3,5mm da arte<br>Usar as marcas de corte geradas pelo software de edição

### #9 — Acabamento - Montagem inadequada para a dobra (6 usos)

**Descrição:** Disposição das páginas não está de acordo com o modelo de dobra produzida pela Gráfica. A sequência de leitura das páginas ficará incorreta após as dobras  A Gráfica não oferece o serviço de dobras indicadas pela disposição de páginas no arquivo

1. `cliente_corrige` Encaminhar novo arquivo .pdf com a disposição correta das páginas, de acordo com o modelo a seguir:

### #10 — Acabamento - páginas em excesso para grampo canoa (1 usos)

**Descrição:** Arquivo supera o limite de 60 a 80 páginas ou a espessura de 5mm para a encadernação do tipo Grampo Canoa

1. `grafica_ajusta` Autorizar a substituição do papel para {{valor}}g, de forma que a espessura da publicação seja reduzida para {{medida_mm}}mm
2. `cliente_corrige` Alterar a encadernação para Espiral, neste caso fornecendo o espiral e as capas PVC na mesma quantidade da tiragem solicitada ou Grampo Lateral
3. `cliente_corrige` Alterar a encadernação para Lombada e encaminhar arquivo de arte da Capa aberta, incluindo lombada de {{medida_mm_2}}mm
4. `imprimir_como_esta` Autorizar a produção da publicação desconsiderando o problema, caso em que poderá haver a perda de informações na extremidade das páginas internas além da tendência das páginas ficarem se abrindo

### #11 — Acabamento com Verniz - arquivo montado fora do padrão pra verniz (0 usos)

**Descrição:** Arquivo montado fora dos padrões sugeridos pela Gráfica, trazendo dúvidas quanto à aplicação do verniz

1. `cliente_corrige` Encaminhar arquivo PDF seguindo as orientações da Gráfica, conforme segue:
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema, correndo o risco da Gráfica aplicar o verniz em local indevido

### #12 — Acabamento com Verniz - desalinhado em relação à arte (2 usos)

**Descrição:** 1ª Capa: Verniz está desalinhado em relação à arte impressa

1. `cliente_corrige` Encaminhar arquivo indicando a posição do verniz, ajustado para o encaixe adequado com a arte que será impressa
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

## Cores

### #20 — Cores - Arquivo em RGB (90 usos)

**Descrição:** O arquivo está no padrão de cor RGB, não usado para impressão Offset

1. `cliente_corrige` Enviar novo arquivo .pdf convertido para o padrão de cor CMYK, configurando todos os textos e elementos gráficos de cor preta para que sejam impressos apenas em preto K 100% (C 0% - M 0% - Y 0% - K 100%)
2. `grafica_ajusta` Autorizar a conversão automática pela Gráfica, aceitando o risco de alteração significativa nas cores esperadas

### #21 — Cores - Cobertura de tinta (12 usos)

**Descrição:** A mistura de cores da imagem de fundo ultrapassa o limite de cobertura de tinta imposta pelos equipamentos de impressão da Gráfica, comprometendo a impressão e o resultado final:  Páginas {{paginas}}:  Os tons mais escuros nas imagens do deputado ficarão comprometidos

1. `cliente_corrige` Enviar novo arquivo .pdf ajustando a porcentagem das cores CMYK que compõe a cor do fundo, respeitando o limite 280% de cobertura total de tinta

### #22 — Cores - elemento com Overprint sobre fundo escuro (2 usos)

**Descrição:** Overprint aplicado em elemento gráfico sobreposto a fundo escuro, na prática isso faz com que o elemento de cima se misture com o debaixo e desapareça  Dicas  Overprint impede que seja criada a reserva de cor no elemento que está abaixo, ou seja, o elemento de cima não recorta o elemento de baixo.  Quando se aplica Overprint no elemento que está acima, ocorre a mistura de cores do elemento de cima com o que está embaixo.  Quando se remove o Overprint, o elemento de baixo é recortado obedecendo o formato do que está em cima, fazendo com que a cor de cima fique completamente visível.  Uso comum do Overprint  Em textos pretos sobre fundos coloridos, pra evitar que a reserva de cor abaixo do texto não crie filetes brancos no caso de problema de registro (encaixe das cores)  Em elementos coloridos sobre fundos coloridos claros, para criar um efeito de mistura dando a impressão de existir uma terceira na junção dos elementos  Quando não usar Overprint  Em elementos brancos, sobre fundos de cor inclusive branco, pois elemento irá desaparecer  Em elementos coloridos sobre fundos escuros, pois o elemento de cima irá desaparecer  Quando se deseja que o elemento de cima seja impresso na sua cor pura

1. `cliente_corrige` No software de diagramação usado pra criar o arquivo, retirar o Overprint do elemento apontado e gerar novo arquivo .pdf

### #23 — Cores - Elementos gráficos em RGB (48 usos)

**Descrição:** Arquivo apresenta elementos gráficos no padrão de cor RGB, não usado para impressão Offset:  Página {{paginas}}:

1. `cliente_corrige` Enviar novo arquivo .pdf. convertendo os elementos apontados para o padrão de cor CMYK, configurando todos os textos e elementos gráficos de cor preta para que sejam impressos apenas em preto K 100% (C 0% - M 0% - Y 0% - K 100%)
2. `grafica_ajusta` Autorizar a conversão automática pela Gráfica, aceitando o risco de alteração significativa nas cores esperadas

### #24 — Cores - espaço de cor incorreto (1 usos)
> ⚠ providência curta/incompleta: 'Encaminhar'

**Descrição:** PDF apresenta imagens e ilustrações em espaços de cor inadequados ou inconsistentes.

1. `cliente_corrige` Encaminhar

**Nota interna (SEFOC):** caso necessário fazer a conversão usando os recursos do Acrobat ou do Check.

### #25 — Cores - Imagens PB configurados em quatro cores (137 usos)

**Descrição:** Arquivo apresenta imagens Preto e Branco configuradas indevidamente em quatro cores (CMYK), ao invés de Tons de cinza, o que irá gerar excesso de tinta dificultando a secagem além de comprometer o resultado final:  Página {{paginas}}:

1. `cliente_corrige` Enviar novo arquivo .pdf corrigido, convertendo as imagens CMYK para Tons de cinza (K)
2. `grafica_ajusta` Autorizar a conversão automática pela Gráfica, aceitando o risco de alteração significativa nas cores esperadas

**Nota interna (SEFOC):** Para converter para Tons de cinza eventuais imagens configuradas em 4 cores, fazer 2 checagens do arquivo, uma em PB e outra em policromia. Substituir no arquivo final as imagens convertidas para Tons de cinza

### #26 — Cores - Overprint não aplicado (4 usos)

**Descrição:** Arquivo apresenta elementos gráficos sobre fundo colorido sem aplicação de Overprint. No material impresso existe a possibilidade do papel branco ficar aparente entre os elementos gráficos e o fundo colorido:  - Página 01: Moldura (Linhas e elementos em preto)  Dicas  Overprint impede que seja criada a reserva de cor no elemento que está abaixo, ou seja, o elemento de cima não recorta o elemento de baixo.  Quando se aplica Overprint no elemento que está acima, ocorre a mistura de cores do elemento de cima com o que está embaixo.  Quando se remove o Overprint, o elemento de baixo é recortado obedecendo o formato do que está em cima, fazendo com que a cor de cima fique completamente visível.  Uso comum do Overprint  Em textos pretos sobre fundos coloridos, pra evitar que a reserva de cor abaixo do texto não crie filetes brancos no caso de problema de registro (encaixe das cores)  Em elementos coloridos sobre fundos coloridos claros, para criar um efeito de mistura dando a impressão de existir uma terceira na junção dos elementos  Quando não usar Overprint  Em elementos brancos, sobre fundos de cor inclusive branco, pois elemento irá desaparecer  Em elementos coloridos sobre fundos escuros, pois o elemento de cima irá desaparecer  Quando se deseja que o elemento de cima seja impresso na sua cor pura

1. `cliente_corrige` No software de diagramação, aplicar Overprint nos elementos apontados e gerar novo arquivo .pdf

### #27 — Cores - Textos e elementos gráficos pretos configurados em quatro cores (173 usos)

**Descrição:** Arquivo contém textos e elementos gráficos na cor preta, mas configurados indevidamente em quatro cores (CMYK), o que pode gerar problemas de registro na impressão causando o efeito "fantasma":  Páginas {{paginas}}: QR Code  Página {{paginas_2}}: Texto no topo  Veja demonstração do problema que pode surgir na impressão:

1. `cliente_corrige` Enviar novo arquivo .pdf corrigido, configurando todos os textos e elementos gráficos em preto para que sejam impressos apenas em preto K 100% (C 0% - M 0% - Y 0% - K 100%)
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Nota interna (SEFOC):** Para textos e elementos em vetor, o ajuste poderá ser feito usando o PitStop / O ajuste automático pelo pre-flight transforma num tom de preto a partir da média das quatro cores utilizadas, o que pode deixar o texto cinza ao invés de K 100%

### #28 — Cores - Textos pretos configurados em quatro cores (185 usos)

**Descrição:** Arquivo contém textos na cor preta, mas configurados indevidamente em quatro cores (CMYK)

1. `cliente_corrige` Enviar novo arquivo .pdf corrigido, configurando todos os textos em preto para que sejam impressos apenas em preto K 100% (C 0% - M 0% - Y 0% - K 100%)
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Nota interna (SEFOC):** Para textos em vetor o ajuste será feito usando o PitStop

### #44 — Elementos gráficos - Calço inadequado de ciano em objetos pretos (2 usos)

**Descrição:** Um caso conhecido  O brasão filetado nas capas do CEDI é calçado pelo Check, pois os fios do brasão foram construídos como objetos preenchidos ao invés de outline.

1. `cliente_corrige` SEFOC substituir o brasão e encaminhar o brasão correto para o CEDI.

## Imagens

### #57 — Imagens e ilustrações pendentes de tratamento (45 usos)

**Descrição:** Imagens apresentam invasão e desequilíbrio de cores, tons muito escuros, baixo contraste e falta de definição, problemas que serão ainda mais evidenciados na impressão Offset

1. `cliente_corrige` Corrigir o arquivo por meio de software de tratamento de imagens, visando aumentar o contraste entre as cores e suavizar a saturação excessiva de cores das imagens
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Observações ao cliente:** Observação:  Lembramos que a Gráfica não dispõe de estrutura que permita a ela manipular os arquivos digitais encaminhados por seus clientes e que é deles a responsabilidade pelo envio dos arquivos digitais em boas condições de reprodução

### #59 — Imagens e Ilustrações sem qualidade (1 usos)

**Descrição:** Imagens em baixa resolução (serrilhadas), distorcidas ou logomarcas em raster.

1. `cliente_corrige` Encaminhar novo arquivo .pdf usando imagens com alta resolução e vetores para logos.

### #58 — Imagens e Ilustrações sem qualidade de impressão (266 usos)

**Descrição:** Imagens sem qualidade de impressão:  1ª Capa: Imagem principal serrilhada  Páginas #: Imagens em baixa resolução  Imagens distorcidas:  1ª Capa: Imagem achatada na largura ou na altura  Páginas #:  Logomarcas em formato Raster ao invés de Vetor, com impacto direto na definição e qualidade destes elementos no resultado final:  Páginas #:

1. `cliente_corrige` Encaminhar novo arquivo .pdf usando imagens com qualidade de impressão (evitar imagens distorcidas ou serrilhadas)
2. `cliente_corrige` Encaminhar novo arquivo .pdf corrigindo a proporção das imagens
3. `cliente_corrige` Substituir os elementos mencionados por formato vetorial
4. `cliente_corrige` Encaminhar assinatura de próprio punho do parlamentar, para digitalização pela Gráfica
5. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Nota interna (SEFOC):** Zoom de 150% para checar qualidade

## Fontes

### #48 — Fonte textual com restrições de uso (1 usos)

**Descrição:** Os softwares de produção acusam que a fonte FuturaLtCn-Italic é uma versão de demonstração e portanto tem restrições de uso, o que impede o prosseguimento da produção

1. `cliente_corrige` Encaminhar novo arquivo .pdf substituindo a fonte original restrita por uma sem impedimentos de uso
2. `cliente_corrige` Encaminhar novo arquivo .pdf convertendo as fontes para curva

**Observações ao cliente:** Observação:  É aconselhado a conferência do .pdf após a correção do arquivo

### #49 — Fontes em contraste inadequado para leitura (30 usos)

**Descrição:** No arquivo há textos BRANCOS sobre fundo claro, prejudicando o contraste e a leitura  No arquivo há textos PRETOS sobre fundo escuro, prejudicando o contraste e a leitura

1. `cliente_corrige` Encaminhar novo arquivo .pdf, alterando as cores de texto ou de fundo nestes pontos para melhorar a legibilidade

### #50 — Fontes rasterizadas (Como imagem) (85 usos)

**Descrição:** No arquivo há textos em formato RASTER ao invés de FONTE DE TEXTO e ainda em resolução insuficiente para a impressão com boa definição  No resultado final é alta a probabilidade de ficarem perceptíveis a falta de definição nas letras e as bordas serrilhadas nestes textos

1. `cliente_corrige` Encaminhar novo arquivo .pdf preservando os elementos gráficos vetoriais como VETOR e preservando os textos como FONTE DE TEXTO
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema, com alta probabilidade de textos e traços serem impressos serrilhados e sem definição

**Observações ao cliente:** Dicas  Caso o arquivo tenha sido criado em software de edição de imagens (ex.: Photoshop) ao invés de software vetorial (ex.: InDesign, Corel, Illustrator) é possível, ao fechar o .pdf, marcar a opção Preservar Recursos de Edição do Photoshop.

### #52 — Fontes textuais ausentes (2 usos)

**Descrição:** Os softwares de produção acusam ausência da fonte FuturaLtCn-Italic. Não é possível confirmar onde a fonte está sendo utilizada mas o prosseguimento do trabalho sem a correção do erro mencionado traz o risco de ocorrer algum problema de texto no resultado final  Os softwares de produção acusam ausência da fonte FuturaLtCn-Italic e exibem em seu lugar uma fonte substituta

1. `cliente_corrige` Enviar novo arquivo .pdf, convertendo todos os textos em curva ou incorporando a fonte durante o fechamento do arquivo

### #51 — Fontes textuais ausentes ou rasterizadas (0 usos)

**Descrição:** Softwares acusam ausência de fonte ou textos estão como imagem (raster) com baixa resolução.

1. `cliente_corrige` Enviar novo arquivo .pdf, convertendo todos os textos em curva ou incorporando a fonte durante o fechamento do arquivo.<br>Encaminhar novo arquivo .pdf preservando os elementos gráficos vetoriais como VETOR.

## Editoração

### #31 — Editoração - data desatualizada (6 usos)

**Descrição:** Arquivo apresenta o ano de {{valor}}{{valor_2}} / a data de {{valor_3}}{{valor_4}}, época em que foi feita a impressão anterior

1. `cliente_corrige` Encaminhar novo arquivo .pdf com a data atualizada
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #32 — Editoração - Publicação oficial das Edições Câmara (0 usos)

**Descrição:** Arquivo encaminhado pra produção foi elaborado pelas Edições Câmara, possui direitos autorias e sua utilização é vedado ao Deputados na cota parlamentar, exceto no caso de haver autorização expressa do CEDI

1. `cliente_corrige` Encaminhar novo arquivo .pdf com arte própria do gabinete
2. `cliente_corrige` Encaminhar o arquivo .pdf com a autorização expressa para uso do arquivo pelo gabinete

### #33 — Editoração - Sumário ausente (6 usos)

**Descrição:** A publicação possui muitas páginas e não contém Sumário para auxiliar o leitor na busca pelo conteúdo

1. `cliente_corrige` Encaminhar novo arquivo .pdf, incluindo Sumário no início do Miolo / depois da página de Apresentação
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #35 — Editoração - Sumário inconsistente (42 usos)

**Descrição:** Sumário com indicação de páginas que não têm correspondência no miolo  Sumário mostra o conteúdo, mas não contem a indicação das páginas correspondentes no miolo

1. `cliente_corrige` Encaminhar novo arquivo .pdf, corrigindo a relação entre os tópicos do sumário e o conteúdo do miolo
2. `cliente_corrige` Encaminhar novo arquivo .pdf, incluindo a indicação das páginas
3. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #34 — Editoração - Sumário inconsistente ou ausente (0 usos)

**Descrição:** Sumário com indicação de páginas que não têm correspondência no miolo ou ausência total de sumário em publicações extensas.

1. `cliente_corrige` Encaminhar novo arquivo .pdf, corrigindo a relação entre os tópicos do sumário e o conteúdo do miolo
2. `cliente_corrige` Encaminhar novo arquivo .pdf, incluindo Sumário no início do Miolo.

### #36 — Editoração - Índice usado como Sumário (14 usos)

**Descrição:** Arquivo apresenta uma página de ÍNDICE que por padrão recebe o título de SUMÁRIO

1. `cliente_corrige` Encaminhar novo arquivo .pdf, substituindo o termo ÍNIDICE por SUMÁRIO
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

**Observações ao cliente:** Dicas  Função do Sumário  Enumeração das principais divisões (capítulo, seções, artigos, etc.) de um documento, na mesma ordem em que a matéria nele se sucede; visa facilitar uma melhor visão do conjunto da obra e a localização de suas partes, para tanto, deve aparecer no início da publicação e indicar, para cada parte, a paginação (conforme as normas técnicas brasileiras).  Função do Índice  Segundo a norma ABNT - Associação Brasileira de Normas Técnicas, NBR 6034:2004:  Relação de palavras ou frases, ordenadas segundo determinado critério, que localiza e remete para as informações contidas num texto. Não confundir índice com sumário e lista. O índice deve ser impresso no final do documento, com paginação consecutiva ou em volume separado.

### #37 — Editoração com problemas (335 usos)

**Descrição:** Imagem sobreposta:  Texto oculto:  Crédito da foto oculto:  Texto truncado:  Texto encavalado:  Linhas órfãs:  Títulos órfãos:  Rodapé/Cabeçalho fora de padrão:  Erros gramaticais/ortográficos:  Falhas na justificação:  Manchas indevidas:  Elemento estranho disposto na arte:  Página {{paginas}}: Fio branco...  Observação:  Os erros foram detectados por acaso, visto que a Gráfica não oferece serviços de análise de conteúdo ou de revisão de texto

1. `cliente_corrige` Encaminhar novo arquivo .pdf, revisando o trabalho e corrigindo o conteúdo incorreto
2. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #38 — Editoração fora do padrão - ausência de apresentação do parlamentar (1 usos)
> ⚠ sem providências

**Descrição:** -- Verificar com SECOG se ainda vale --  A publicação deve incluir texto que vincule a atuação do parlamentar ao tema da norma, conforme interpretação da Assessoria Técnica e Jurídica da Câmara – ASTEC/DILEG no Processo 108110/2018  “não há vedação a que os parlamentares solicitem impressão de textos legais já editados oficialmente pela Câmara dos Deputados, contudo, não poderá ser considerada publicação oficial da câmara dos Deputados, ou seja, não deve conter elementos bibliográficos oficiais da Câmara, conforme Art. 3º, parágrafo 2º do Ato da Mesa 74/2016; também não pode haver a inserção da imagem fotográfica do parlamentar para evitar a configuração de promoção pessoal, e deve ser acrescido de conteúdo vinculado à divulgação da atuação parlamentar diferenciada da promoção pessoal ou propaganda eleitoral velada.”


### #39 — Editoração fora do padrão - elementos oficiais (19 usos)

**Descrição:** Brasão em versão desatualizada e com falhas de construção  Logomarca descaracterizadas ou em desuso  A logomarca da Comissão foge ao padrão estabelecido pelo Manual de Identidade Visual da Câmara

1. `cliente_corrige` Substituir a logomarca pela versão atualizada, enviada em anexo
2. `cliente_corrige` Substituir o Brasão pela versão atualizada
3. `imprimir_como_esta` Autorizar a impressão desconsiderando o problema

### #40 — Editoração fora do padrão - Nome do parlamentar não informado (2 usos)

**Descrição:** No trabalho não consta o nome do parlamentar, requisito para utilização da cota de impressão de produtos, conforme regulamenta o Ato da Mesa n. 74/2016  Observação  O nome do parlamentar pode também constar em algum outro lugar na publicação, como Folha de Rosto ou Colofão (página com informações técnicas geralmente no final da publicação)

1. `cliente_corrige` Encaminhar novo arquivo .pdf constando a identificação do parlamentar

### #42 — Editoração fora do padrão - propaganda eleitoral (0 usos)

**Descrição:** É vedada a inclusão de quaisquer conjuntos de elementos formais que representem, gráfica ou visualmente e de forma sistematizada o nome do parlamentar tais como:  Logotipos, símbolos visuais ou padrões de cores ou slogans

1. `cliente_corrige` Enviar novo arquivo .pdf, excluindo os elementos gráficos apontados

### #41 — Editoração fora do padrão - propaganda eleitoral 2 (0 usos)

**Descrição:** Em obediência ao Ato que regulamenta o uso da cota parlamentar é vedado qualquer elemento que sugira propaganda eleitoral. Exemplo:  Promoção direta de empresas ou políticos aliados;  Indicação do número do partido de forma explícita, exceto em endereços eletrônicos;  Apologia e promoção direta do partido;  Comentários agressivos a terceiros ou adversários políticos;  Foto em correspondências.  Norma:  Ato da Mesa 74, de 2016. Art. 10. O conteúdo e a utilização do material impresso no âmbito do gabinete parlamentar, das Lideranças e representações partidárias, bem como dos produtos confeccionados por meio do uso da cota de que tratam o inciso I do art. 2º e o art. 4º, são de responsabilidade exclusiva, respectivamente, do Deputado, da Liderança e da representação partidária, observadas especialmente:  I - a legislação referente a direitos autorais e ao uso de imagem, em caso de acréscimo de fotos, ilustrações, artigos e estudos de terceiros relacionados à sua atuação parlamentar;  II - a legislação eleitoral, para que não haja nos textos mensagem que possa ser caracterizada como propaganda eleitoral;  III - a vedação de promoção pessoal de autoridades ou servidores públicos.

1. `cliente_corrige` Encaminhar novo arquivo .pdf alterando ou eliminando o conteúdo inadequado mencionado

### #43 — Editoração fora do padrão - Uso de elementos exclusivos (2 usos)

**Descrição:** O arquivo contém elementos gráficos de uso exclusivo em publicações oficiais da Editora da Câmara (COEDI):  Brasão  Timbre da Câmara  Crédito para a Coordenação de Edições Câmara  Folha técnica contendo legislatura, numero de série, etc

1. `cliente_corrige` Encaminhar novo arquivo .pdf excluindo tais elementos
2. `grafica_ajusta` Autorizar a Gráfica a fazer a exclusão

### #79 — Restrições editoriais - Logomarca da Câmara dos Deputados (1 usos)

**Descrição:** A logomarca da Câmara dos Deputados utilizada no arquivo é restrita a "ações, programas ou eventos institucionais promovidos pelos órgãos político-legislativos e técnico-administrativos devidamente autorizados.", conforme consta no Manual de Identidade Visual da Câmara dos Deputados, redigido pela Secretaria de Comunicação Social da Câmara - SECOM

1. `cliente_corrige` Encaminhar novo arquivo .pdf sem a logomarca da Câmara dos Deputados (Para maiores esclarecimentos sugerimos procurar a SECOM da Câmara dos Deputados)

## Elementos oficiais

### #46 — Elementos gráficos - chancela dos Correios (0 usos)

**Descrição:** Carimbo fora da posição exigida, ilegível ou desatualizado.

1. `cliente_corrige` Posicionar o Carimbo dos Correios no lado direito.<br>Aumentar o carimbo para as dimensões mínimas ou substituir pela versão atualizada.

### #45 — Elementos gráficos - chancela dos Correios (carimbo) (1 usos)

**Descrição:** Arquivo apresenta carimbo fora da posição exigida pelos Correios, sob o risco da postagem não ser aceita  Arquivo apresenta carimbo ilegível  Arquivo apresenta carimbo desatualizado

1. `cliente_corrige` Posicionar o Carimbo dos Correios no lado direito<br>Aumentar o carimbo para as dimensões mínimas de #x#mm<br>Substituir o carimbo pela versão atualizada, que segue anexa
