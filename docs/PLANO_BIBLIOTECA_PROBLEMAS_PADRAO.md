# Plano — Estrutura e padronização da biblioteca `tabProblemasPadrao`

Data da análise: 15/12/2026 (base DEV, 87 registros, IDs 1–88).
Objetivo: guardar cada problema técnico em campos estruturados, com as providências como linhas próprias, para que o Análise Lab use os dados diretamente, sem extrair nada do HTML.

---

## 1. Diagnóstico

### 1.1 Estrutura atual

```sql
tabProblemasPadrao (ID PK, TituloPT varchar(255), ProbTecHTML longtext, Categoria varchar(100) DEFAULT 'Geral')
```

Tudo está dentro de `ProbTecHTML`: título, descrição, providências, dicas e notas internas da SEFOC. O Lab cria cada item copiando esse HTML e extrai as providências com `parse_providencias_from_html`, que busca os `<li class="action-item">` (`app/backend/services/analise_lab_providencias_service.py`).

### 1.2 Problemas encontrados (medidos)

| # | Problema | Evidência | Efeito |
|---|---|---|---|
| A | **Notas internas da SEFOC chegam ao cliente** | 13 modelos têm `alert-sefoc` ou "Observação (para Sefoc)" no corpo. **108 PTs clássicos** (de 4.080) foram gravados com o texto "Alerta SEFOC" no `HTML_Snapshot`. Nenhuma rotina remove esse texto do snapshot. | Uma orientação interna pode aparecer no PT enviado ao cliente. |
| B | **Placeholders `##` não preenchidos** | 19 modelos usam `##` (páginas, medidas). 35 PTs clássicos e 3 itens do Lab foram gravados com `##`. | O PT sai com lacunas. |
| C | **Providências achatadas** | Na lista `<li>`, cada linha é tratada como uma providência separada. 7 modelos têm um `<li>` só com "; ou". 10 modelos dividem uma mesma providência em sub-passos terminados em ":" (ex. #61 e #80: "Largura:", "5mm + 148,5mm + …"). | No Lab, o separador "; ou" e cada sub-passo viram providências próprias, que podem ser selecionadas sem as outras. |
| D | **Alternativa × passo cumulativo não é distinguível** | 44 modelos indicam alternativas com "ou" no fim do texto. Em outros (ex. #51), duas linhas são passos obrigatórios em conjunto. | Não é possível saber se o cliente deve fazer tudo ou escolher uma opção. |
| E | **Categoria inútil** | 59 dos 87 estão em "Geral". O prefixo do título ("Cores - …", "Lombada …") já traz a categoria real. | A biblioteca do Lab não agrupa direito. |
| F | **HTML heterogêneo** | 55 modelos são documentos completos (`<html><body>`). 32 são fragmentos com `<style>` embutido. Há 87 cópias do mesmo CSS. Em 33 modelos a barra de providências fica fora do `.document-container`. Em 5 modelos (29, 30, 86, 87, 88), o `<h2>` difere de `TituloPT`. | O snapshot fica grande e inconsistente. Cada consumidor precisa "limpar" o HTML (`_clean_item_html_snapshot`, `strip_providencias_from_html`). |
| G | **Duplicados e itens sem uso** | 16 modelos nunca foram usados. A maioria são variantes "X ou Y" de itens que já existem (34, 51, 60…). | A busca na biblioteca fica poluída. |
| H | **Excluir apaga o histórico** | `delete_problema_padrao` grava `ID_ProblemaPadrao = NULL` nos PTs clássicos. O título dos PTs clássicos é lido por `LEFT JOIN tabProblemasPadrao`, sem cópia própria. | Excluir ou fundir um modelo apaga o título de PTs antigos. Renomear um modelo altera o título dos PTs já enviados. |
| I | **Conteúdo incompleto** | #24 tem a providência "Encaminhar" (incompleta). #38, #76, #77 e #78 não têm providências. O alerta de #65 está vazio. 9 modelos têm dicas, e parte delas cita imagens ("No exemplo…") que não existem. | Exige revisão humana. |

> Lado positivo: o Lab é novo (16 itens, 33 providências). Mudar o formato agora custa pouco.

---

## 2. Estrutura proposta

Princípio: **os campos estruturados são a fonte da verdade, e `ProbTecHTML` passa a ser gerado a partir deles.** É o mesmo padrão que o Lab já usa com `project_html_snapshot`. Assim, a Análise clássica, o `report_service`, o PDF e o portal continuam funcionando sem alteração.

### 2.1 Tabelas

```sql
-- Categorias com ordem de exibição (14 linhas)
CREATE TABLE tabProblemaPadraoCategoria (
  ID     INT AUTO_INCREMENT PRIMARY KEY,
  Nome   VARCHAR(100) NOT NULL UNIQUE,
  Ordem  INT NOT NULL DEFAULT 0,
  Ativo  TINYINT(1) NOT NULL DEFAULT 1
);

-- Biblioteca: colunas novas; TituloPT, Categoria e ProbTecHTML são mantidos
ALTER TABLE tabProblemasPadrao
  ADD COLUMN CategoriaID      INT NULL,            -- FK tabProblemaPadraoCategoria
  ADD COLUMN Descricao        TEXT NULL,           -- fragmento HTML restrito (p, strong, em, br, ul/li); sem <h2>, sem CSS
  ADD COLUMN Observacoes      TEXT NULL,           -- conteúdo ao cliente após as providências (dicas, observações)
  ADD COLUMN NotaInterna      TEXT NULL,           -- só SEFOC; NUNCA é projetada no HTML
  ADD COLUMN Ativo            TINYINT(1) NOT NULL DEFAULT 1,
  ADD COLUMN SubstituidoPorID INT NULL,            -- quando fundido em outro
  ADD COLUMN Ordem            INT NOT NULL DEFAULT 0,
  ADD COLUMN DataAtualizacao  DATETIME NULL ON UPDATE CURRENT_TIMESTAMP;

-- Providências do modelo: mesmo formato de tabAnaliseLabItemProvidencia
CREATE TABLE tabProblemaPadraoProvidencia (
  ID              INT AUTO_INCREMENT PRIMARY KEY,
  ProblemaID      INT NOT NULL,                    -- FK tabProblemasPadrao ON DELETE CASCADE
  Ordem           INT NOT NULL DEFAULT 0,
  Texto           TEXT NOT NULL,                   -- pode ter várias linhas (sub-passos da MESMA opção)
  Tipo            VARCHAR(32) NOT NULL DEFAULT 'cliente_corrige',
  SelecionadaPadrao TINYINT(1) NOT NULL DEFAULT 1,
  INDEX (ProblemaID, Ordem)
);
```

### 2.2 Regras do modelo de providências

- **Uma linha = uma opção** que o cliente pode escolher. Entre duas linhas, a relação é sempre **"ou"**. O renderizador insere "; ou" entre elas. Ninguém digita mais o "ou".
- **Passos cumulativos** de uma mesma opção ficam no mesmo `Texto`, um por linha. Exemplo, #80 Sangria ausente (hoje 9 `<li>`, ficam 3 opções):
  1. *cliente_corrige*: "Encaminhar novo arquivo .pdf incluindo sangria de 5mm e marcas de corte. Medidas finais:↵Largura: 5mm + 148,5mm + {{lombada_mm}}mm + 148,5mm + 5mm = {{largura_mm}}mm↵Altura: 5mm + 210mm + 5mm = 220mm"
  2. *cliente_corrige*: "Corrigir o arquivo criando margem interna branca de 10mm, dispensando a sangria"
  3. *grafica_ajusta*: "Autorizar o ajuste do arquivo pela Gráfica, com surgimento de margens brancas e redução…"
- **Tipo** (3 valores, constante no backend):
  - `cliente_corrige`: o cliente envia um novo arquivo.
  - `grafica_ajusta`: o cliente autoriza a Gráfica a corrigir.
  - `imprimir_como_esta`: o cliente autoriza a impressão sem correção.

  Com o tipo, o Lab pode agrupar e ordenar as opções. Também pode sinalizar `ResolucaoObrigatoria` quando o item não tiver nenhuma opção `imprimir_como_esta` selecionada. Essa regra fica como opção a decidir: o vínculo automático já foi retirado uma vez.
- **Placeholders nomeados** no lugar de `##`: `{{paginas}}`, `{{lombada_mm}}`, `{{largura_mm}}`, `{{sangria_mm}}`… Em `Descricao` e `Texto`, o Lab destaca os placeholders não preenchidos e avisa ao concluir a análise (evita o problema B).

### 2.3 Projeção (gerada, não editada)

Uma única função `render_problema_html(problema, providencias)` monta o mesmo layout atual: `section-title` com o `TituloPT`, `.description`, `providencias-bar` e `action-list` (com "; ou"), e `tips-title` com as dicas. O CSS vem de **uma única constante**, `PT_DOCUMENT_STYLES`, que já existe em `pdf_html_convert.py`. `NotaInterna` nunca entra no HTML.
`ProbTecHTML` é regravado sempre que o modelo é salvo. Os consumidores antigos continuam lendo `ProbTecHTML`.

### 2.4 Regra de histórico (corrige H)

- **Nunca apagar.** O DELETE da biblioteca vira `Ativo = 0`. Fundir = `Ativo = 0` + `SubstituidoPorID`. Os PTs antigos **não** são re-apontados.
- A biblioteca do Lab e a da Análise mostram só os modelos com `Ativo = 1`. Os JOINs de título continuam encontrando os inativos.
- `TituloPT` continua sendo o título exibido ao cliente e deve permanecer estável. A categoria fica em coluna própria, mas o prefixo "Cores - …" **não** é removido do título, porque isso alteraria 4.080 PTs antigos. Na lista da biblioteca, o Lab pode esconder o prefixo visualmente.

---

## 3. Tratamento dos dados (migração única)

Não há migrator automático. A migração usa um script SQL em `deploy/sql/` e um script Python de conversão.

1. **Backup**: `CREATE TABLE tabProblemasPadrao_bkp_20261215 AS SELECT * FROM tabProblemasPadrao;`
2. **Schema**: `deploy/sql/2026-12-problemas-padrao-estruturado.sql` (seção 2.1) + seed das 14 categorias.
3. **Conversão automática para JSON de revisão** (`app/backend/scripts/migrar_problemas_padrao.py --dry-run`):
   - remove `<style>`, `<html>`, `<body>`, `.document-container` e `<h2>`;
   - `.description` antes das providências → `Descricao`;
   - tudo que vem após a lista de providências (dicas e "Observação:" ao cliente) → `Observacoes`;
   - `alert-sefoc` e `description obs` "(para Sefoc)" → `NotaInterna`;
   - `action-item` → agrupa em opções: uma linha "; ou" ou um texto terminado em "ou" fecha a opção; linhas terminadas em ":" e as seguintes ficam na mesma opção;
   - tipo: começa com "Autorizar a impressão / desconsiderando" → `imprimir_como_esta`; "Autorizar … pela Gráfica / conversão automática" → `grafica_ajusta`; o resto → `cliente_corrige`;
   - `##` → `{{valor}}` (renomear à mão na revisão);
   - categoria pela tabela da seção 5.
4. **Revisão humana do JSON** (o usuário/SEFOC confere principalmente os casos marcados "sub-passos", "li '; ou'" e "nota interna" da seção 5). O parser acerta os casos simples, mas a divisão em opções é uma decisão de conteúdo.
5. **Aplicação** (`--apply`): grava os campos e as providências e regenera `ProbTecHTML`, tudo numa transação.
6. **Ações de limpeza da seção 5** (desativar/fundir), somente após aprovação.

Testes de regressão do parser com os casos difíceis: #80, #61 e #11 (sub-passos + "; ou"), #51 (passos cumulativos), #24 (incompleto), #1 (nota interna + dicas + `##`).

---

## 4. Uso no Análise Lab e pontos de código afetados

| Ponto | Mudança |
|---|---|
| `analise_lab_items_service.register_from_library` / `providencias_service.seed_for_item` | Seed por `INSERT … SELECT` de `tabProblemaPadraoProvidencia` (copia `Texto`, `Tipo`, `SelecionadaPadrao`, `Origem='biblioteca'`). O parser HTML fica só como fallback para modelos ainda não migrados. |
| `tabAnaliseLabItemProvidencia.Tipo` | Passa a receber os 3 tipos acima (hoje só `livre`). Sem mudança de schema. |
| `build_providencias_html` | Insere "; ou" entre as opções e quebra de linha nos sub-passos. |
| Item do Lab | Novo campo `NotaInterna` (copiado do modelo, exibido só no painel de Inspeção, nunca no snapshot). |
| `GET /analise/problemas-padrao` | Retorna `categoria` (nome + ordem), `ativo`, `descricao` e `providencias[]`. Filtra `Ativo = 1` por padrão. |
| `AnaliseLabLibrary.tsx` | Agrupa por categoria na ordem definida. Busca por título + descrição. |
| `AnaliseLabLibraryManageModal.tsx` | Formulário estruturado: título, categoria, descrição, lista de opções (texto multilinha + tipo + ordem), observações, nota interna. Deixa de editar HTML cru. |
| `add_problema_padrao` / `update_problema_padrao` | Gravam os campos e as providências e regeneram `ProbTecHTML`. `add` usa `cursor.lastrowid` em vez de `SELECT MAX(ID)`, que hoje é uma condição de corrida. |
| `delete_problema_padrao` | Vira desativação (seção 2.4). Teste existente em `test_problemas_padrao_crud.py` precisa ser ajustado. |
| `report_service`, Análise clássica, portal | Sem mudança: continuam lendo `ProbTecHTML`, que agora sai sem nota interna. |
| `sat_registro_pt_migration.load_padrao_ids_by_title` | Sem mudança, porque os títulos permanecem estáveis. |
| MDB | A tabela é só MySQL. Não há dual-write. |

### Fases sugeridas

1. **F1 — Schema + migração + projeção**: os dados ficam corretos e as notas internas deixam de vazar, sem mexer na UI. Soft-delete.
2. **F2 — Lab consome a estrutura**: seed por tabela, tipos, "; ou" automático, nota interna no painel, destaque de `{{…}}`.
3. **F3 — Edição estruturada da biblioteca** (modal + endpoints).
4. **F4 — Limpeza de conteúdo** (seção 5), com a SEFOC.

Itens deliberadamente fora do plano: versionamento de modelos, placeholders preenchidos automaticamente a partir da OS, tradução das dicas com imagens.

---

## 5. Tabela por item (proposta para revisão)

"Usos" = itens na Análise clássica (`tabAnaliseItens`); o Lab ainda não tem uso relevante. "Ações hoje → opções" é a estimativa automática de quantos `<li>` existem e quantas opções ("ou") eles formam. Os sinais indicam o que precisa de atenção na revisão.

| ID | Categoria proposta | Título atual | Usos | Ações hoje → opções | Sinais | Ação proposta |
|---|---|---|---:|---|---|---|
| 1 | Acabamento | Acabamento - Correção de Creep impedida | 2 | 4 → 3 | `##`, nota interna, dicas, autorizar | Manter |
| 2 | Acabamento | Acabamento - Dobras com medidas inadequadas | 51 | 11 → 1 | sub-passos | Manter |
| 3 | Acabamento | Acabamento - Falta de orientações para dobra | 5 | 2 → 1 |  | Manter |
| 4 | Acabamento | Acabamento - Furos muito próximos da área de corte | 9 | 1 → 1 |  | Manter |
| 5 | Acabamento | Acabamento - Furos sem modelo indicando a posição | 7 | 2 → 2 |  | Manter |
| 8 | Acabamento | Acabamento - Marcas de corte | 7 | 1 → 1 |  | Manter |
| 6 | Acabamento | Acabamento - marcas de corte duplicadas | 3 | 1 → 1 |  | Ajustar caixa do título |
| 7 | Acabamento | Acabamento - marcas de corte invadindo a arte | 30 | 2 → 1 |  | Ajustar caixa do título |
| 9 | Acabamento | Acabamento - Montagem inadequada para a dobra | 6 | 1 → 1 | sub-passos | Manter |
| 10 | Acabamento | Acabamento - páginas em excesso para grampo canoa | 1 | 4 → 4 | `##`, autorizar | Ajustar caixa do título |
| 11 | Acabamento | Acabamento com Verniz - arquivo montado fora do padrão pra verniz | 0 | 3 → 2 | li "; ou", sub-passos, autorizar | Revisar: providência cita orientações que não existem |
| 12 | Acabamento | Acabamento com Verniz - desalinhado em relação à arte | 2 | 2 → 2 | autorizar | Manter |
| 13 | Arquivo | Arquivo .pdf com falha no carregamento | 7 | 1 → 1 |  | Manter |
| 14 | Arquivo | Arquivo com Capa e Miolo juntos | 46 | 1 → 1 | nota interna | Manter |
| 15 | Arquivo | Arquivo desmembrado | 10 | 2 → 1 |  | Manter |
| 16 | Arquivo | Arquivo em formato .pdf pendente de ajustes pela Gráfica | 1 | 1 → 1 |  | Manter |
| 17 | Arquivo | Arquivo em formato aberto, mas não empacotado | 2 | 2 → 2 |  | Manter |
| 18 | Arquivo | Arquivo em formato inadequado | 13 | 2 → 1 |  | Manter |
| 20 | Cores | Cores - Arquivo em RGB | 90 | 2 → 2 | autorizar | Manter |
| 21 | Cores | Cores - Cobertura de tinta | 12 | 1 → 1 | `##` | Manter |
| 22 | Cores | Cores - elemento com Overprint sobre fundo escuro | 2 | 1 → 1 | dicas | Manter |
| 23 | Cores | Cores - Elementos gráficos em RGB | 48 | 2 → 2 | `##`, autorizar | Manter |
| 24 | Cores | Cores - espaço de cor incorreto | 1 | 1 → 1 | nota interna | Corrigir: providência incompleta ("Encaminhar") |
| 25 | Cores | Cores - Imagens PB configurados em quatro cores | 137 | 2 → 2 | `##`, nota interna, autorizar | Manter |
| 26 | Cores | Cores - Overprint não aplicado | 4 | 1 → 1 | dicas | Manter |
| 27 | Cores | Cores - Textos e elementos gráficos pretos configurados em quatro cores | 173 | 2 → 2 | `##`, nota interna, autorizar | Manter |
| 28 | Cores | Cores - Textos pretos configurados em quatro cores | 185 | 2 → 2 | nota interna, autorizar | Manter |
| 44 | Cores | Elementos gráficos - Calço inadequado de ciano em objetos pretos | 2 | 1 → 1 |  | Manter |
| 29 | Divergências na OS | Divergências na OS - ajustes de CotaTiragem | 0 | 15 → 1 | sub-passos | Decidir título (h2 ≠ TituloPT) |
| 87 | Divergências na OS | Divergências na OS - Cores | 0 | 2 → 2 | autorizar | Manter (recente); decidir título |
| 30 | Divergências na OS | Divergências na OS - Formato Final | 369 | 2 → 1 | `##`, autorizar | Decidir título (h2 ≠ TituloPT) |
| 86 | Divergências na OS | Divergências na OS - Quantidade de páginas | 0 | 14 → 4 | `##`, nota interna, li "; ou", sub-passos, autorizar | Manter (recente); decidir título |
| 88 | Divergências na OS | Divergências na OS - Tiragem | 0 | 14 → 4 | `##`, nota interna, li "; ou", sub-passos, autorizar | Manter (recente); decidir título |
| 31 | Editoração | Editoração - data desatualizada | 6 | 2 → 2 | `##`, autorizar | Manter |
| 32 | Editoração | Editoração - Publicação oficial das Edições Câmara | 0 | 2 → 2 |  | Manter |
| 33 | Editoração | Editoração - Sumário ausente | 6 | 2 → 2 | autorizar | Manter |
| 35 | Editoração | Editoração - Sumário inconsistente | 42 | 3 → 3 | autorizar | Manter |
| 34 | Editoração | Editoração - Sumário inconsistente ou ausente | 0 | 2 → 2 |  | Desativar (coberto por 33 + 35) |
| 36 | Editoração | Editoração - Índice usado como Sumário | 14 | 2 → 2 | dicas, autorizar | Manter |
| 37 | Editoração | Editoração com problemas | 335 | 2 → 2 | `##`, autorizar | Revisar: título vago, 335 usos |
| 38 | Editoração | Editoração fora do padrão - ausência de apresentação do parlamentar | 1 | 0 → 0 |  | Completar providências |
| 39 | Editoração | Editoração fora do padrão - elementos oficiais | 19 | 3 → 3 | autorizar | Manter |
| 40 | Editoração | Editoração fora do padrão - Nome do parlamentar não informado | 2 | 1 → 1 |  | Manter |
| 42 | Editoração | Editoração fora do padrão - propaganda eleitoral | 0 | 1 → 1 |  | Revisar texto com 41 |
| 41 | Editoração | Editoração fora do padrão - propaganda eleitoral 2 | 0 | 1 → 1 |  | Fundir → 42 (ou vice-versa) |
| 43 | Editoração | Editoração fora do padrão - Uso de elementos exclusivos | 2 | 2 → 2 | autorizar | Manter |
| 79 | Editoração | Restrições editoriais - Logomarca da Câmara dos Deputados | 1 | 1 → 1 |  | Manter |
| 46 | Elementos oficiais | Elementos gráficos - chancela dos Correios | 0 | 2 → 1 |  | Revisar: sobrepõe 45 |
| 45 | Elementos oficiais | Elementos gráficos - chancela dos Correios (carimbo) | 1 | 3 → 1 |  | Revisar: sobrepõe 46 |
| 48 | Fontes | Fonte textual com restrições de uso | 1 | 2 → 2 |  | Manter |
| 49 | Fontes | Fontes em contraste inadequado para leitura | 30 | 1 → 1 |  | Manter |
| 50 | Fontes | Fontes rasterizadas (Como imagem) | 85 | 2 → 2 | dicas, autorizar | Manter |
| 52 | Fontes | Fontes textuais ausentes | 2 | 1 → 1 |  | Manter |
| 51 | Fontes | Fontes textuais ausentes ou rasterizadas | 0 | 2 → 1 |  | Desativar (coberto por 50 + 52) |
| 53 | Formato final | Formato Final fora do padrão para o produto | 2 | 2 → 2 | autorizar | Manter |
| 56 | Formato final | Formato Final fora dos limites | 1 | 1 → 1 |  | Revisar: sobrepõe 55 |
| 54 | Formato final | Formato Final fora dos limites de acabamento | 0 | 2 → 2 |  | Desativar (coberto por 55/56) |
| 55 | Formato final | Formato final fora dos limites de impressão | 2 | 1 → 1 | `##` | Manter |
| 76 | Formato final | Padrão de Cartão de Visita não atendido | 0 | 0 → 0 |  | Completar providências |
| 57 | Imagens | Imagens e ilustrações pendentes de tratamento | 45 | 2 → 2 | autorizar | Manter |
| 59 | Imagens | Imagens e Ilustrações sem qualidade | 1 | 1 → 1 |  | Fundir → 58 |
| 58 | Imagens | Imagens e Ilustrações sem qualidade de impressão | 266 | 5 → 5 | nota interna, autorizar | Manter |
| 19 | Lombada | Arte da lombada posicionada de forma inadequada | 9 | 2 → 2 | autorizar | Manter |
| 61 | Lombada | Lombada ausente | 33 | 7 → 2 | `##`, dicas, li "; ou", sub-passos, autorizar | Manter |
| 60 | Lombada | Lombada ausente ou inadequada | 0 | 2 → 1 |  | Desativar (coberto por 61/63/64) |
| 62 | Lombada | Lombada desrespeitada | 8 | 1 → 1 |  | Manter |
| 63 | Lombada | Lombada inadequada - ajustar medida | 134 | 1 → 1 | `##` | Manter |
| 64 | Lombada | Lombada inadequada - retirar | 7 | 7 → 2 | nota interna, li "; ou", sub-passos, autorizar | Manter |
| 65 | Margens | Mancha gráfica com margem abaixo de 7mm | 247 | 2 → 2 | `##`, nota interna, autorizar | Corrigir: alerta SEFOC vazio |
| 66 | Margens | Mancha gráfica muito próxima da lombada | 13 | 2 → 2 | dicas, autorizar | Manter |
| 67 | Margens | Margens do Miolo inconsistentes | 20 | 3 → 3 | autorizar | Manter |
| 75 | Numeração de páginas | Numeração de páginas | 0 | 1 → 1 |  | Desativar (genérico, sem uso) |
| 69 | Numeração de páginas | Numeração de páginas - alinhamento inconsistente | 197 | 2 → 2 | autorizar | Manter |
| 70 | Numeração de páginas | Numeração de páginas - posicionamento inadequado | 52 | 1 → 1 |  | Manter |
| 71 | Numeração de páginas | Numeração de páginas - posição invertida | 24 | 2 → 2 |  | Manter |
| 72 | Numeração de páginas | Numeração de páginas - sequência inadequada | 87 | 2 → 2 | `##`, autorizar | Manter |
| 73 | Numeração de páginas | Numeração de páginas ausente | 97 | 2 → 2 | nota interna, autorizar | Manter |
| 74 | Numeração de páginas | Numeração de páginas excessiva | 95 | 2 → 2 | `##`, autorizar | Manter |
| 47 | Paginação e montagem | Espelhamento entre páginas | 34 | 2 → 2 | autorizar | Manter |
| 68 | Paginação e montagem | Múltiplo de 4 não atendido | 13 | 2 → 2 | `##` | Manter |
| 77 | Paginação e montagem | Páginas no arquivo - distribuição e montagem inadequadas | 23 | 0 → 0 |  | Completar providências |
| 78 | Paginação e montagem | Páginas no arquivo - distribuição inadequadamente pela área de impressão | 0 | 0 → 0 |  | Completar providências |
| 82 | Paginação e montagem | Sequência de capas incorreta | 14 | 2 → 1 |  | Manter |
| 83 | Paginação e montagem | Sequência de páginas fora do padrão | 58 | 9 → 2 | li "; ou", sub-passos, autorizar | Manter |
| 84 | Paginação e montagem | Sequência de páginas incorreta | 9 | 1 → 1 |  | Manter |
| 80 | Sangria | Sangria ausente | 523 | 9 → 3 | `##`, dicas, li "; ou", sub-passos, autorizar | Manter |
| 81 | Sangria | Sangria com elementos gráficos excessivos | 129 | 1 → 1 | nota interna, dicas | Manter |

---

## 6. Decisão de 15/12/2026: biblioteca do Lab independente

A Análise continua em uso e **não será alterada por enquanto**. Por isso a biblioteca estruturada fica em tabelas **próprias do Análise Lab**, e a `tabProblemasPadrao` passa a ser apenas lida (fonte da importação). As seções 2.1, 2.3 e 3 (ALTER na `tabProblemasPadrao`, `ProbTecHTML` regenerado, backup) ficam **suspensas**. Valem o modelo de providências (2.2) e a regra de histórico (2.4), aplicados às tabelas do Lab.

| Tabela | Papel |
|---|---|
| `tabAnaliseLabProblemaCategoria` | 14 categorias com ordem de exibição |
| `tabAnaliseLabProblema` | Titulo, CategoriaID, Descricao, Observacoes, NotaInterna, Ativo, SubstituidoPorID, Ordem, **OrigemProblemaPadraoID** (ID na Análise, usado pelo espelho em `tabAnaliseItens`) |
| `tabAnaliseLabProblemaProvidencia` | uma linha por opção; Texto, Tipo, Ordem, SelecionadaPadrao |

- Criadas por `ensure_analise_lab_schema` (`app/backend/analise_lab_schema.py`), como as demais tabelas do Lab.
- Importação: `app/backend/scripts/migrar_problemas_padrao.py` (dry-run → JSON de revisão → `--apply`; recusa se já houver dados, salvo `--substituir`).
- Conversão: `app/backend/services/problemas_padrao_estrutura.py` (`render_problema_html` gera o `HtmlSnapshot` do item do Lab, sem a nota interna).

**Situação em 15/12/2026**
- DEV: biblioteca importada sem revisão (87 problemas, 142 opções: 99 `cliente_corrige`, 15 `grafica_ajusta`, 28 `imprimir_como_esta`; 12 com nota interna).
- Produção: as 3 tabelas foram criadas vazias; nenhum dado importado.
- Revisão pendente: `docs/revisao_problemas_padrao/`. Os modelos #29, #86, #87 e #88 são compostos e precisam ser divididos à mão. Para reimportar após a revisão: `--apply <json> --substituir`.

**F2 — Lab usa só a biblioteca própria (15/12/2026)**
- Endpoints `GET/POST /api/analise-lab/biblioteca`, `PUT /{id}` (ou `POST /{id}/atualizar`) e `DELETE /{id}` (ou `POST /{id}/excluir`, que só desativa). Exigem a permissão Análise. Serviço: `app/backend/services/analise_lab_biblioteca_service.py`.
- `tabAnaliseLabItem.ID_ProblemaLab` guarda o problema do Lab. `ID_ProblemaPadrao` continua com o ID da Análise (`OrigemProblemaPadraoID`), e por isso o espelho na conclusão não mudou. Problemas criados só no Lab espelham com `ID_ProblemaPadrao` NULL, como já acontecia com itens manuais.
- Registrar um item copia as providências estruturadas (texto, tipo, marcada por padrão), sem parser de HTML. O tipo é preservado no item, e o snapshot gera «; ou» entre as opções e `<br>` entre os passos.
- A nota interna aparece no painel do item (rascunho e item salvo), lida do problema da biblioteca, e nunca entra no snapshot.
- Frontend: lista agrupada por categoria, busca em título, descrição e providências; modal com campos estruturados (título, categoria, descrição, providências com tipo e ordem, observações, nota interna); "Excluir" virou "Desativar".
- Verificado no DEV: registro, nota interna, tipos gravados, duplicar e desativar; a `tabProblemasPadrao` ficou idêntica (mesmo hash antes e depois).
- Leitura que continua (só leitura): importar itens de uma análise clássica para o Lab ainda lê `tabAnaliseItens`/`tabProblemasPadrao`.
- Para produção: publicar o código e então rodar a importação (`migrar_problemas_padrao.py --apply`) no servidor, depois da revisão do JSON.
