# Auditoria de UX — Análise Lab (`/analise-lab/$ano/$id`)

> ⚠️ Revisão feita em contexto único (sem sub-agentes), em 14/12/2026, no DEV (`localhost:5173`, OS 914/2026, v4).
> **Escopo: só desktop.** A página não será usada em celular nem tablet (decisão de 14/12/2026). O alvo é de 1024 a 1920+ px de largura *efetiva*: com a escala do Windows em 125–150%, um monitor de 1366 ou 1920 entrega só 1093–1280 px ao navegador, então janelas «pequenas» continuam sendo desktop.
> Telas verificadas: 1920×1080, 1440×900, 1280×720, 1280×800 e 1024×768, com a aba Inspeção (com e sem painel de problema e com uma ferramenta de marca ativa) e a aba Folhear. As medições em 768 e 375 ficam só como registro.
> Não foram verificados: seletor de arquivos («Trocar arquivo»), diálogo Concluir, modal da biblioteca e diálogo Replicar.
> O detector automático (`impeccable detect`) não sinalizou nada na pasta `features/analise-lab`, mas ele não avalia layout.

## 1. Diagnóstico geral

A página é uma ferramenta de trabalho (modo *Operate*): o analista lê o PDF, marca regiões e registra problemas com providências. A base é boa: o fluxo biblioteca → problema → marca no documento é coerente, há atalhos de zoom e os estados de carregamento e erro existem.

O problema central é estrutural. **O layout é feito de três colunas de largura fixa e não tem nenhum ponto de quebra (breakpoint).**

| Coluna | Largura | Onde |
|---|---|---|
| Barra lateral (biblioteca + problemas) | `w-[332px]` fixo | `AnaliseLabPage.tsx:1668` |
| Painel do problema | `w-[420px] max-w-[38vw]` | `AnaliseLabItemPanel.tsx:342` |
| Painel do portal do cliente (Folhear) | `w-[380px] max-w-[42vw]` | `AnaliseLabClientPortalPanel.tsx:154` |
| Visualizador | o que sobrar | `AnaliseLabPage.tsx:1845` |

A raiz usa `h-dvh overflow-hidden` (`AnaliseLabPage.tsx:1450`). Por isso, o que não cabe **não rola: fica cortado e inacessível**.

Largura que sobra para o visualizador com o painel do problema aberto:

| Tela | Visualizador | Barra de ferramentas do visualizador | Estado |
|---|---|---|---|
| 1920 | ~1170 px | 1 linha | ok, mas o painel do problema fica preso em 420 px enquanto sobra área cinza ao redor da página |
| 1440 | ~560 px | 1 linha | ok |
| 1280 | ~330 px | 2 linhas | apertado: a página do PDF fica estreita e o painel comprime o editor |
| 1024 | ~300 px | 4 linhas | ruim: réguas com números sobrepostos e página minúscula |
| 768 / 375 | — | — | fora do escopo (só desktop) |

## 2. Pontuação heurística (Nielsen, 0–4)

| # | Heurística | Nota | Problema principal |
|---|---|---|---|
| 1 | Visibilidade do estado do sistema | 3 | Avisos empilham faixas sem fechar (F11) |
| 2 | Correspondência com o mundo real | 3 | Termos do domínio corretos, mas há dois controles chamados «Crop» (F7) |
| 3 | Controle e liberdade | 2 | «Fechar» é só um texto pequeno; `confirm()` nativo bloqueia ao abrir (F6) |
| 4 | Consistência e padrões | 2 | As abas parecem botões de ação; há três tamanhos de fonte (9/10/11 px) para rótulos (F8, F9) |
| 5 | Prevenção de erros | 2 | Excluir fica ao lado de Salvar; o erro aparece antes de o usuário digitar (F4, F5) |
| 6 | Reconhecer em vez de lembrar | 3 | Formato do campo de páginas só no placeholder |
| 7 | Flexibilidade e eficiência | 2 | Nenhum painel pode ser recolhido; sem atalhos para as ferramentas de marca |
| 8 | Estética e minimalismo | 2 | Barra lateral dividida 50/50 entre a biblioteca e o trabalho principal (F10) |
| 9 | Recuperação de erros | 3 | Mensagens claras com «Tentar novamente» |
| 10 | Ajuda e documentação | 2 | Dicas só em `title` (tooltip nativo, com atraso e sem estilo); atalhos não aparecem em lugar nenhum além dele |
| **Total** | | **24/40** | **Aceitável**: base sólida, mas não é responsiva |

## 3. Achados

Severidade: **P0** impede a tarefa · **P1** dificulta muito · **P2** incomoda, mas há contorno · **P3** acabamento.

| ID | P | Onde | O que está errado | Correção |
|---|---|---|---|---|
| F1 | P1 | `AnaliseLabPage.tsx:1450,1668`; `AnaliseLabItemPanel.tsx:342` | Entre 1024 e 1279 px (notebook ou monitor com escala de 125–150%), o painel do problema aberto deixa o visualizador com ~300 px: a página do PDF fica minúscula, e a barra de ferramentas ocupa até 4 linhas. Em 1920 px acontece o contrário: as colunas não aproveitam o espaço extra. | Layout por faixas de largura de desktop (seção 4). |
| F2 | P2 | `AnaliseLabPage.tsx:1451-1525` | Cabeçalho sem ajuste de largura: em 1024 px, o título longo («Análise Lab — OS … · v4 (Original V4)» + produto) disputa espaço com quatro botões. | Em `lg` (< 1280): «Trocar arquivo» vai para um menu «⋯», e o título fica truncado com o texto completo em `title`. |
| F3 | P1 | `AnaliseLabItemPanel.tsx:276-280,674`; campos Escopo/Componente comentados em `:352-387` | Um problema existente sem páginas (lista mostra «0 pág.») abre com o erro vermelho «Informe as páginas.» e o Salvar desabilitado. Com o campo Escopo oculto, um problema de arquivo inteiro não pode ser salvo sem digitar páginas. | Para `escopo = "arquivo"`, não exigir páginas (ou pré-marcar «Todas as páginas»). Mostrar o erro só depois que o campo for tocado ou ao tentar salvar. |
| F4 | P1 | `AnaliseLabItemPanel.tsx` (rodapé) | «Excluir» fica colado ao «Salvar», do mesmo tamanho. O painel rola inteiro, e os botões de salvar saem da vista quando há muitas providências. | Rodapé fixo (`sticky bottom-0`) com Salvar à direita. Excluir vai para a esquerda, separado, como botão de texto vermelho. |
| F5 | P1 | `AnaliseLabItemPanel.tsx:434-449` | O editor HTML da descrição tem `max-h-[40vh]`. A 1280×720 e a 1024×768 ele encolhe até sumir (só a barra de rolagem aparece), porque perde a disputa de altura com Marcas e Providências. | Altura mínima (`min-h-32`) e colapsável («Descrição ▸»). Em telas altas (≥ 1000 px), pode crescer até 40vh como hoje. |
| F6 | P1 | `AnaliseLabPage.tsx:344` | Ao abrir a página, um `window.confirm()` nativo pergunta sobre capa/miolo para cada versão. Ele bloqueia a tela, e no Browser pane foi respondido «Cancelar» sozinho. | Trocar por um aviso dentro da página (faixa com «Considerar capa e miolo? Sim / Não»), sem bloquear. |
| F7 | P2 | `AnaliseLabToolbar.tsx:210-218` e `:412-416` | Dois controles com o mesmo nome, «Crop»: um alterna a visualização (crop/original, com %) e o outro abre a ferramenta de recorte. | Renomear para «Ver recortado» (alternância) e «Recortar origem…» (ferramenta). |
| F8 | P2 | `AnaliseLabPage.tsx:1476-1506` | As abas Inspeção/Folhear usam o mesmo estilo dos botões de ação (Concluir, Trocar arquivo) e não têm `aria-pressed` nem `role="tab"`. | Agrupar as abas em um *segmented control* (`role="tablist"`) separado visualmente das ações. |
| F9 | P2 | `AnaliseLabToolbar.tsx:26-34`, `AnaliseLabItemList.tsx:610,615`, `AnaliseLabClientPortalPanel.tsx:155-374` | Texto de interface em 9, 10 e 11 px. Há 16 controles com menos de 24 px e 4 botões só com ícone sem nome acessível. | Piso de 12 px para texto de interface (exceto números da régua). Alvos de clique de pelo menos 28 px. `aria-label` em todo botão só com ícone. |
| F10 | P2 | `AnaliseLabPage.tsx:1669-1684` | A barra lateral divide a altura meio a meio entre «Itens disponíveis» (biblioteca, de consulta) e «Problemas registrados» (o trabalho principal). | Biblioteca como seção recolhível, ou busca com resultados em popover. «Problemas registrados» ocupa o espaço restante. |
| F11 | P2 | `AnaliseLabPage.tsx:1528-1545,1616` | Até quatro faixas de aviso (erro, marcas antigas, warnings, «Gerando…») empilham acima do conteúdo, sem botão de fechar, e roubam altura do visualizador. | Uma única área de status, com prioridade e botão de fechar. O erro de ação some sozinho após sucesso. |
| F12 | P2 | `AnaliseLabItemPanel.tsx:343-349` | «Fechar» é um texto cinza de 12 px, sem aparência de botão. | Botão com ícone X e `aria-label="Fechar painel"`, no canto, com alvo de 32 px. |
| F13 | P3 | Ferramenta de marca ativa (`AnaliseLabMarkCreateOptions.tsx`) | A paleta de 10 ferramentas quebra e deixa o lápis sozinho em uma segunda linha. Aparecem dois campos de páginas (do problema e da marca) quase iguais. | Paleta em grade de 5 colunas. Rótulo do campo da marca: «Páginas desta marca». |
| F14 | P3 | `AnaliseLabItemPanel.tsx:419-428` | A mesma dica aparece em dois ramos de código idênticos. | Uma única condição `pagePickActive`. |
| F15 | P3 | Folhear, `AnaliseLabClientPortalPanel.tsx:155` | A faixa «Prévia do portal do cliente…» usa 10 px em âmbar e passa despercebida. | Texto de 12 px com ícone. |

## 4. Estratégia de layout para desktop (faixas de largura)

O visualizador do PDF é o conteúdo principal e deve ter **pelo menos ~600 px a partir de 1024 px**, com o painel do problema aberto. Os painéis cedem espaço para ele, nunca o contrário. Em telas largas, os painéis crescem um pouco para dar fôlego aos campos.

Usar os breakpoints padrão do Tailwind (`lg` 1024, `xl` 1280, `2xl` 1536). Não há componentes de Sheet ou Drawer em `packages/ui`. A sobreposição da barra lateral em `lg` pode ser feita com o próprio Tailwind (`absolute inset-y-0` + transição), sem dependência nova. O estado «barra lateral recolhida» pode ser salvo junto das preferências de visualização que já existem em `analiseLabViewPrefs.ts`.

| Faixa | Barra lateral (lista) | Painel do problema | Visualizador (com painel aberto) | Cabeçalho |
|---|---|---|---|---|
| **≥ 1536 (`2xl`)** | fixa, 320 px | 460 px | ≥ 750 px (1140 px em 1920) | completo |
| **1280–1535 (`xl`)** | 280 px; **recolhe para uma faixa de ícones de 48 px quando o painel do problema abre** (o usuário pode reabrir) | 400 px | ≥ 830 px recolhida; ≥ 600 px aberta | completo |
| **1024–1279 (`lg`)** | recolhida (48 px) por padrão; abre **por cima** do conteúdo, sem empurrar o visualizador | 360 px | ≥ 610 px | título truncado; «Trocar arquivo» no menu «⋯» |
| **< 1024** | — | — | — | fora do suporte: largura mínima `min-w-[1024px]` com rolagem horizontal, em vez de cortar o conteúdo |

Em qualquer faixa, um botão na própria barra lateral alterna recolher/expandir (atalho sugerido: `[`).

Barra de ferramentas do visualizador (`AnaliseLabToolbar.tsx`):

- **≥ 1280:** como hoje, em uma linha.
- **1024–1279:** os grupos secundários (grade, guias, cores, offset) vão para um popover «Exibição ▾». Fica em 1 linha.

Altura: monitores de 720–768 px de altura útil são comuns. O painel do problema precisa funcionar a 1280×720 sem esconder a descrição (F5) e com o Salvar visível (F4).

Folhear (`AnaliseLabClientPortalPanel.tsx`): o mesmo tratamento por faixa, com 340 px em `lg`, 380 px em `xl` e 420 px em `2xl`, no lugar de `w-[380px] max-w-[42vw]`.

## 5. Plano por fases

### Fase 0 — Correções de comportamento ✅ feita em 14/12/2026
1. **F3:** o problema de escopo «arquivo» (9 de 13 itens no DEV) abre sem erro, com o placeholder «Arquivo inteiro» e o Salvar liberado, e continua salvo como «arquivo» (`itemPanelScope`). Para os demais escopos, «Informe as páginas.» aparece em cinza até o campo ser alterado. Testes em `analiseLabPageSpec.test.ts`.
2. **F6:** o `confirm()` de capa/miolo virou uma faixa dentro da página, com uma pergunta por vez («1 de N») e os botões «Sim, capa e miolo» e «Não, arquivo único». Sem resposta, vale o padrão de arquivo único, como antes.

### Fase 1 — Ganhos rápidos, sem mudar o layout ✅ feita em 15/12/2026
Rodapé fixo com «Excluir» separado à esquerda; «X» para fechar o painel; «Recortada/Original» e «Recortar origem» (ícone de tesoura); abas em controle segmentado (`role="tablist"`); área de status única (erro > capa/miolo > avisos), com botão para fechar ou dispensar; texto de 12 px nos componentes da página (os balões e modais ficaram de fora); ações das linhas da lista com 24 px e nome acessível; paleta de marcas em 1×10 ou 2×5 (container query); «Páginas da marca»; aviso do portal com ícone.
3. **F4:** rodapé fixo do painel com Salvar e Excluir separados.
4. **F12:** botão «Fechar» com ícone.
5. **F7:** renomear os dois «Crop».
6. **F8:** abas como *segmented control* com `role="tablist"`/`aria-selected`.
7. **F9:** piso de 12 px, alvos de pelo menos 28 px e `aria-label` nos 4 botões só com ícone.
8. **F11:** área de status única com botão de fechar.
9. **F13, F14, F15:** paleta de marcas em grade, rótulo «Páginas desta marca» e limpezas pequenas.

### Fase 2 — Layout por faixas de desktop ✅ feita em 15/12/2026
10. **F1:** larguras por faixa no lugar dos valores fixos: painel 360/380/460 px, portal do cliente 340/380/420 px, barra lateral 280 px (`xl`) e 320 px (`2xl`). A raiz tem `min-w-[1024px]` dentro de um invólucro com rolagem horizontal própria, porque `html, body, #root` têm `overflow: hidden` no app todo.
11. **F1:** barra lateral recolhível, com a escolha guardada no navegador. Abaixo de 1280 px vira faixa de 48 px e abre por cima do documento; fecha com Esc, com clique fora ou ao escolher um item, e não abre durante a seleção de páginas. *Mudança:* sem recolhimento automático ao abrir o problema, porque a lista sumiria justamente quando o usuário quer trocar de problema. O painel de 380 px em `xl` já deixa o visualizador com 620 px a 1280×720.
12. **F2:** título truncado, com o texto completo na dica. *Mudança:* sem menu «⋯»; abaixo de 1280 px, «Trocar arquivo» fica só com o ícone.
13. **F10:** biblioteca recolhível na barra lateral, com a escolha guardada.
14. **F5:** descrição com altura mínima de 128 px e até 50 % da coluna. *Mudança:* não ficou recolhível, para cumprir o pedido de sempre mostrar o texto.
15. Barra do visualizador com *container queries* sobre a largura da própria coluna, não da janela:
    - Abaixo de 1024 px de coluna, grade, guias e offset vão para o popover «Exibição»; os controles da guia selecionada ficam na barra.
    - Os rótulos Área/Dimensões/Recortar origem aparecem a partir de 896 px de coluna.
    - O tamanho da página aparece a partir de 1152 px de coluna; abaixo disso vai para a dica de «Pág.».
    - Medido em 1 linha nos 5 tamanhos, com o painel aberto.
    - Exceção conhecida: com grade **e** offset ligados ao mesmo tempo, perto de 1024 px de coluna, a barra quebra em 2 linhas.

### Fase 3 — Verificação
16. Capturas de tela da aba Inspeção (painel do problema aberto + ferramenta de marca ativa) e da aba Folhear em 1024×768, 1280×720, 1366×768, 1440×900 e 1920×1080.

## 6. Critérios de aceite

- Nada cortado e nenhum controle inacessível de 1024 a 1920 px de largura e a partir de 720 px de altura (cada painel com rolagem própria). Abaixo de 1024 px, rolagem horizontal em vez de corte.
- Visualizador com pelo menos 600 px de largura a partir de 1024 px, com o painel do problema aberto.
- Barra de ferramentas do visualizador em 1 linha a partir de 1024 px.
- Em 1920 px, painéis mais largos que hoje, sem área cinza excessiva.
- Salvar sempre visível no painel do problema, sem rolar, inclusive a 1280×720.
- Descrição do problema visível (pelo menos 128 px) a 1280×720.
- Texto de interface com pelo menos 12 px e todos os botões só com ícone com nome acessível.
- Problema de escopo «arquivo» salvável sem digitar páginas (com teste).
- `pnpm typecheck` e `pnpm test:frontend` passando.
