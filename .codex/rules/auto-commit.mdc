---
alwaysApply: true
---

# Versionamento e commits

- O SAGRA Web é um sistema estável. A versão do sistema fica no `package.json` da raiz; `1.151.0` é o marco inicial desta política e preserva o histórico anterior.
- Use Semantic Versioning (`MAJOR.MINOR.PATCH`) para cada release, considerando o conjunto de mudanças desde a última versão. Não incremente a versão a cada commit ou alteração isolada.
- Incremente `PATCH` para correções compatíveis; `MINOR` para funcionalidades compatíveis, agrupadas na release; `MAJOR` para mudanças incompatíveis no contrato público. Ao incrementar `MINOR`, reinicie `PATCH` em zero; ao incrementar `MAJOR`, reinicie `MINOR` e `PATCH` em zero.
- Os componentes de versão não têm limite máximo: não aumente `MAJOR` apenas porque `MINOR` ficou alto, nem renumere versões já publicadas.
- Atualize o `package.json` da raiz e os metadados correspondentes quando preparar uma release. Componentes com versionamento independente mantêm suas próprias versões.
- Faça commit das alterações concluídas com uma descrição breve. Em commits de release, use o formato `1.151.0 - Descrição`. Envie o commit ao GitHub conforme as permissões aplicáveis.
