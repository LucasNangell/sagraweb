---
alwaysApply: true
---

# Versionamento e commits

- O SAGRA Web é um sistema estável. A versão do sistema fica no `package.json` da raiz; `1.151.0` é o marco inicial desta política e preserva o histórico anterior.
- Todo commit deve obrigatoriamente atualizar a versão do sistema usando Semantic Versioning (`MAJOR.MINOR.PATCH`), inclusive commits de documentação, testes, configuração, regras, refatoração ou manutenção. Não aguarde uma release ou deploy para incrementar a versão.
- Incremente `PATCH` para correções compatíveis e mudanças sem novas funcionalidades; `MINOR` para funcionalidades compatíveis; `MAJOR` para mudanças incompatíveis no contrato público. Considere o conjunto de alterações incluídas no commit. Ao incrementar `MINOR`, reinicie `PATCH` em zero; ao incrementar `MAJOR`, reinicie `MINOR` e `PATCH` em zero.
- Os componentes de versão não têm limite máximo: não aumente `MAJOR` apenas porque `MINOR` ficou alto, nem renumere versões já publicadas.
- Antes de cada commit, atualize o `package.json` da raiz e os metadados correspondentes que repetem a versão do sistema, incluindo `version` e `packages[""].version` do `package-lock.json`. Componentes com versionamento independente mantêm suas próprias versões.
- Inclua a atualização da versão no mesmo commit das alterações; não crie um commit separado apenas para incrementar a versão. Cada novo commit deve ter uma versão superior à do commit anterior e não pode reduzir uma versão já presente no diretório de trabalho ou publicada.
- Confira no conteúdo preparado para commit (`git diff --cached`) se o incremento e os metadados estão incluídos e consistentes. Se a versão estiver ausente, igual ou inferior à anterior, corrija antes de executar o commit.
- Faça commit das alterações concluídas com uma descrição breve, sempre no formato `<nova versão> - Descrição` (por exemplo, `1.158.1 - Atualiza regras de versionamento`). Envie o commit ao GitHub conforme as permissões aplicáveis.

## Continuidade das implementações

- Após validar cada implementação concluída, faça seu commit com a versão correspondente. Inclua código, testes de regressão, migrações e recursos que a implementação precisa. Deixe trabalhos paralelos e incompletos fora desse commit.
- Integre e envie todos os commits destinados à próxima release para a `main`. Preserve os commits já entregues na história da branch. Se uma regra de negócio mudar de propósito, preserve a mudança e registre o comportamento esperado no commit e nos testes.
- Antes de publicar, siga o [fluxo de integridade de releases](../../deploy/docs/CONTINUIDADE_RELEASE.md). Confira os commits no `CHANGES.txt` e valide em DEV os fluxos afetados e suas dependências.

## DEV sempre na última versão

- A `main` local (checkout `C:\dev\SagraWeb`, usado pelo DEV em `localhost:5173`) deve ser sempre igual a `origin/main`. Antes de começar qualquer tarefa, rode `git fetch origin` e confira `git rev-list --count HEAD..origin/main`; se houver commits atrás, avance com `git merge --ff-only origin/main` antes de editar. Se a árvore tiver alterações não commitadas que impeçam o avanço, pare e avise o usuário; não descarte nada.
- Não deixe commit só na `main` local: todo commit feito na `main` deve ser enviado ao `origin/main` no mesmo fluxo, para que o DEV nunca divirja da última versão.
- Nenhum commit novo pode retirar funcionalidade já entregue. Antes de criar um commit, confira que os commits já integrados continuam presentes (`git merge-base --is-ancestor <commit-anterior> HEAD`); não use `git reset --hard`, `git clean` ou `git push --force` na `main` sem backup em branch `backup/...`.
- Nunca rode `git clean` no checkout do DEV: `Modelos/` (PDFs, `config.json`, CDR, logos e redes da Papelaria) tem dados de runtime não versionados. Apagá-los quebra a Papelaria (por exemplo, a repetição falha com «não tem modelo com PDF configurado»). Para limpar, remova só caminhos específicos que você mesmo criou.
- Dados de runtime criados em outra worktree (por exemplo `Modelos/papelaria/fontes`, modelos novos em `Modelos/papelaria/prova_pdf/<id>`) não vão pelo git: ao integrar a funcionalidade na `main`, copie-os também para `C:\dev\SagraWeb\Modelos`, senão o DEV fica sem eles.
- Branches de trabalho com commits não integrados à `main` são risco de regressão. Antes de encerrar uma entrega, integre-os à `main` ou registre no commit/relatório o que ficou de fora e por quê; nunca deixe funcionalidade pronta só numa branch ou worktree.
- A versão do DEV é a versão do `origin/main`: a próxima versão deve ser superior à versão de `origin/main` (hoje a série 2.x; a série 1.x anterior fica na história como `1.177.1`).
- Ao reiniciar o DEV após avançar a `main`, reinicie o Vite e a API: a versão exibida (`VITE_SAGRA_VERSION`) é lida do `package.json` da raiz quando o Vite inicia.
