# SAGRA Web

Em toda implementação que grava dados pela API, siga a [regra de escrita via HTTP POST](.cursor/rules/api-write-post.mdc), inclusive para edições e exclusões acessíveis pela internet.

# Versionamento e commits

- O SAGRA Web é um sistema estável. A versão do sistema fica no `package.json` da raiz; `1.151.0` é o marco inicial desta política e preserva o histórico anterior.
- Todo commit deve obrigatoriamente atualizar a versão do sistema usando Semantic Versioning (`MAJOR.MINOR.PATCH`), inclusive commits de documentação, testes, configuração, regras, refatoração ou manutenção. Não aguarde uma release ou deploy para incrementar a versão.
- Incremente `PATCH` para correções compatíveis e mudanças sem novas funcionalidades; `MINOR` para funcionalidades compatíveis; `MAJOR` para mudanças incompatíveis no contrato público. Considere o conjunto de alterações incluídas no commit. Ao incrementar `MINOR`, reinicie `PATCH` em zero; ao incrementar `MAJOR`, reinicie `MINOR` e `PATCH` em zero.
- Os componentes de versão não têm limite máximo: não aumente `MAJOR` apenas porque `MINOR` ficou alto, nem renumere versões já publicadas.
- Antes de cada commit, atualize o `package.json` da raiz e os metadados correspondentes que repetem a versão do sistema, incluindo `version` e `packages[""].version` do `package-lock.json`. Componentes com versionamento independente mantêm suas próprias versões.
- Inclua a atualização da versão no mesmo commit das alterações; não crie um commit separado apenas para incrementar a versão. Cada novo commit deve ter uma versão superior à do commit anterior e não pode reduzir uma versão já presente no diretório de trabalho ou publicada.
- Confira no conteúdo preparado para commit (`git diff --cached`) se o incremento e os metadados estão incluídos e consistentes. Se a versão estiver ausente, igual ou inferior à anterior, corrija antes de executar o commit.
- Faça commit das alterações concluídas com uma descrição breve, sempre no formato `<nova versão> - Descrição` (por exemplo, `1.158.1 - Atualiza regras de versionamento`). Envie o commit ao GitHub conforme as permissões aplicáveis.

Esta seção prevalece sobre qualquer orientação anterior conflitante, inclusive `.codex/rules/auto-commit.mdc`, que indicava incrementar a versão apenas em releases.

## Continuidade das implementações

- Após validar cada implementação concluída, faça seu commit com a versão correspondente. Inclua código, testes de regressão, migrações e recursos que a implementação precisa. Deixe trabalhos paralelos e incompletos fora desse commit.
- Integre e envie todos os commits destinados à próxima release para a `main`. Preserve os commits já entregues na história da branch. Se uma regra de negócio mudar de propósito, preserve a mudança e registre o comportamento esperado no commit e nos testes.
- Antes de publicar, siga o [fluxo de integridade de releases](deploy/docs/CONTINUIDADE_RELEASE.md). Confira os commits no `CHANGES.txt` e valide em DEV os fluxos afetados e suas dependências.

As regras de continuidade também prevalecem sobre orientações de deploy anteriores que permitam empacotar mudanças sem commit ou publicar uma release com testes incompletos.
