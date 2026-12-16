---
paths:
  - "deploy/**"
  - "*.bat"
  - "GUIA_DEPLOY_RELEASES_SAGRA.md"
---

---
description: Deploy Windows, releases e infraestrutura
globs:
  - "deploy/**/*"
  - "*.bat"
  - "GUIA_DEPLOY_RELEASES_SAGRA.md"
alwaysApply: false
---

<!-- generated-by: bootstrap-project-rules -->

# Deploy e infraestrutura

## Ambiente

Deploy **Windows + PowerShell**; sem Docker ou GitHub Actions no repositório.

## Fluxo confirmado

1. Build SPA → `apps/web/dist/`; empacotamento copia para `deploy/release/app/frontend/` (`VITE_BASE_PATH=/sagra/`, `VITE_API_BASE_URL=/sagra/api`).
2. Empacotar: `pnpm package:release` → `deploy/release/`.
3. Deploy remoto: `deploy/scripts/deploy_release.ps1`, `deploy-producao.ps1`.
3b. Publicar (ativar): `publicar-ultimo-release-remoto.bat -ReleaseName <rel>` (DEV) ou `publicar-release.bat` (servidor) — troca **sem queda** por padrão (`deploy/scripts/deploy-zero-downtime.ps1`: ponte 8051 + include no upstream do Nginx + dreno + rollback; reload do Nginx como SYSTEM). Ensaio: `-PublisherFileName ensaio-zero-downtime.ps1`. Nunca ativar só trocando `current`.
4. Servidor: releases versionadas + `shared/` persistente (`config`, logs, `Modelos`).
5. Watchdog: `SAGRA-SystemWatchdog` monitora API + `SAGRA-SyncAndamentos`; ver `deploy/templates/instalar-servico-watchdog-sistema.ps1` e `docs/RUNBOOK_WATCHDOG_SISTEMA.md`.

## Scripts úteis

- `deploy/scripts/rollback_release.ps1`
- `deploy/scripts/finish-release-junctions.ps1`
- `iniciar-servidor.bat` — dev local (não usar `deploy/release/iniciar-api.bat` para dev).

## Proxy

Nginx: `deploy/nginx/conf/`. Cloudflare workers: `deploy/cloudflare-worker-painel*.js`.

## Referências

`GUIA_DEPLOY_RELEASES_SAGRA.md`, `deploy/scripts/package-release.ps1`, `deploy/templates/LEIA-ME-DEPLOY.md`.

## Integridade da publicação

- Só empacote commits que sejam ancestrais de `origin/main` (`git merge-base --is-ancestor <commit> origin/main`). O DEV deve estar no mesmo commit ou em um posterior, para que nenhuma versão de DEV perca funcionalidade publicada.
- Empacote o commit atual da `main` no GitHub, em checkout limpo. Integre antes todos os commits destinados à entrega, incluindo correções e mudanças intencionais.
- Use o empacotador oficial para executar typecheck, Vitest, pytest e o build. Confira versão, commits em `CHANGES.txt` e a integridade do pacote. Corrija falhas novas antes de seguir.
- Em DEV, valide o comportamento esperado dos fluxos afetados pela release. Em produção, publique o mesmo pacote após ensaio e confira a versão, a API e os fluxos afetados. Veja [Continuidade das releases](../../deploy/docs/CONTINUIDADE_RELEASE.md).
