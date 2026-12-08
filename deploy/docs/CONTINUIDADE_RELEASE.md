# Continuidade das releases do SAGRA Web

## Durante a implementação

1. Valide cada alteração pelos pontos de entrada que os usuários usam. Cubra o cenário corrigido e os comportamentos anteriores que continuam válidos. Quando a mudança de comportamento for intencional, descreva o resultado esperado no commit e atualize os testes correspondentes.
2. Faça um commit por implementação concluída, com o incremento SemVer no `package.json` e no `package-lock.json`. Inclua testes, migrações e arquivos necessários à entrega. Integre e envie os commits da entrega para `main`.
3. Preserve o histórico dos commits integrados. Use novos commits para corrigir ou reverter decisões anteriores. Confira se trabalhos concluídos em outras branches foram integrados antes de empacotar.

## Preparar e publicar

1. Use um checkout limpo no commit atual da `main` no GitHub. O empacotador roda typecheck, Vitest, pytest e um novo build da SPA. Falhas novas, testes incompletos e erros de build bloqueiam a preparação. As duas listas de falhas conhecidas só podem perder entradas entre a base ativa e a candidata.
2. Confira o intervalo entre a produção ativa e a candidata em `CHANGES.txt`. O registro `RELEASE-HISTORY.json` inclui os SHAs desse intervalo e o SHA do último pacote preparado, quando disponível. A candidata precisa conter ambos os históricos. O manifesto SHA-256 verifica os arquivos do pacote e a evidência de origem depois da cópia e novamente no servidor.
3. Valide em DEV os fluxos alterados e os fluxos relacionados usando a mesma versão candidata. Para mudanças de banco, confira as migrações necessárias, a compatibilidade com dados existentes e o plano de volta.
4. Publique o pacote preparado. A troca exige um ensaio bem-sucedido do mesmo pacote com a release que está ativa naquele momento. O publicador executa o ensaio se ainda estiver pendente. Após a troca, confirme a release no health e confira os fluxos afetados.

O uso de `-SkipBuild` no envio reaproveita um pacote integral que passou nos testes para o mesmo commit e versão. As opções `-SkipTests`, `-SkipFrontend` e `-UpdateBaseline` bloqueiam a preparação. As opções de republicação e de troca da API seguem as mesmas checagens.

## Primeira preparação com histórico verificável

Se a produção ativa antecede esse controle, confira o que está publicado e identifique o commit correspondente. Se a release antiga trouxe alterações fora do Git, recupere e integre as mudanças que devem continuar valendo antes de escolher uma base. Use o SHA completo já conferido:

```powershell
powershell -NoProfile -File deploy/scripts/deploy_release.ps1 -ReleaseName "staging_YYYYMMDD_HHMMSS" -LegacyBaseCommit "<SHA>"
```

Depois que uma release rastreável estiver ativa, o script identifica a base automaticamente. Para uma reversão operacional, use o fluxo de rollback. Para uma mudança funcional intencional, integre um commit com o comportamento desejado e prepare uma nova release.
