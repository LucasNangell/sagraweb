# Versionamento e commits

- Versão do sistema: `package.json` da raiz, em SemVer. Todo commit incrementa a versão, inclusive docs, testes, config, regras, refatoração e manutenção; não espere release ou deploy.
- `PATCH`: correção ou mudança sem funcionalidade nova. `MINOR`: funcionalidade compatível (zera `PATCH`). `MAJOR`: quebra do contrato público (zera `MINOR` e `PATCH`). Componentes sem teto: não suba `MAJOR` porque `MINOR` ficou alto; nunca renumere versões publicadas.
- Atualize no mesmo commit das alterações o `package.json` da raiz e o `package-lock.json` (`version` e `packages[""].version`); componentes com versão própria mantêm a sua. Não crie commit só de versão.
- A nova versão deve ser maior que a do commit anterior, a já presente no diretório de trabalho e a do `origin/main` (série 2.x; a 1.x terminou em `1.177.1`). Confira em `git diff --cached` antes de commitar; se ausente, igual ou menor, corrija.
- Mensagem: `<nova versão> - Descrição` (ex.: `1.158.1 - Atualiza regras de versionamento`). Envie o commit ao GitHub.

## Continuidade

- Validou uma implementação: commite-a com código, testes de regressão, migrações e recursos necessários; deixe trabalho paralelo ou incompleto de fora.
- Tudo o que vai para a próxima release vai para a `main` e para o `origin/main`. Não deixe funcionalidade pronta só em branch ou worktree: integre, ou registre no commit/relatório o que ficou de fora e por quê. Mudança intencional de regra de negócio: preserve e registre no commit e nos testes.
- Nenhum commit pode retirar funcionalidade entregue: confira `git merge-base --is-ancestor <commit-anterior> HEAD`. Nada de `git reset --hard`, `git clean` ou `git push --force` na `main` sem backup em `backup/...`.
- Antes de publicar, siga o [fluxo de integridade de releases](../../deploy/docs/CONTINUIDADE_RELEASE.md): confira os commits no `CHANGES.txt` e valide em DEV os fluxos afetados e suas dependências.

## DEV sempre na última versão

O checkout `C:\dev\SagraWeb` (DEV em `localhost:5173`) deve ser igual ao `origin/main`.

- Antes de qualquer tarefa: `git fetch origin` e `git rev-list --count HEAD..origin/main`; se estiver atrás, `git merge --ff-only origin/main` antes de editar. Se alterações não commitadas impedirem, pare e avise; não descarte nada.
- Todo commit feito na `main` vai ao `origin/main` no mesmo fluxo.
- Nunca rode `git clean` aqui: `Modelos/` guarda dados de runtime da Papelaria não versionados (PDFs, `config.json`, CDR, logos, redes); sem eles a Papelaria quebra. Remova só caminhos que você mesmo criou.
- Dados de runtime criados em outra worktree (ex.: `Modelos/papelaria/fontes`, `Modelos/papelaria/prova_pdf/<id>`) não vão pelo git: ao integrar, copie-os para `C:\dev\SagraWeb\Modelos`.
- Depois de avançar a `main`, reinicie Vite e API: `VITE_SAGRA_VERSION` é lido do `package.json` da raiz quando o Vite inicia.
