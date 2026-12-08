#Requires -Version 5.1

function Invoke-ReleaseGit {
    param([string]$Root, [string[]]$GitArgs)

    $result = & git -C $Root @GitArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Git falhou ao verificar a release ($($GitArgs -join ' '))."
    }
    return $result
}

function Read-ReleaseJson([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Evidencia de release ausente: $Path. Gere um pacote completo."
    }
    return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Get-ReleaseSource([string]$Root) {
    $status = @(Invoke-ReleaseGit $Root @('status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=none'))
    if ($status.Count -gt 0) {
        throw ("Checkout com alteracoes. Use um checkout limpo apos integrar e enviar cada implementacao: " +
            (($status | Select-Object -First 10) -join '; '))
    }

    $commit = Invoke-ReleaseGit $Root @('rev-parse', 'HEAD')
    $package = Read-ReleaseJson (Join-Path $Root 'package.json')
    $lockText = Get-Content -LiteralPath (Join-Path $Root 'package-lock.json') -Raw -Encoding UTF8
    # Windows PowerShell 5.1 nao converte a chave vazia de packages[""] em propriedade.
    if ($PSVersionTable.PSVersion.Major -lt 6) {
        Add-Type -AssemblyName System.Web.Extensions
        $serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        $lock = $serializer.DeserializeObject($lockText)
    } else {
        $lock = $lockText | ConvertFrom-Json -AsHashtable
    }
    if ($package.version -notmatch '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$' -or
        $package.version -ne $lock['version'] -or $package.version -ne $lock['packages']['']['version']) {
        throw 'As versoes do package.json e do package-lock.json precisam coincidir.'
    }
    return [pscustomobject]@{ commit = $commit; version = $package.version; tests = 'ok' }
}

function Assert-ReleaseOnRemoteMain([string]$Root, [string]$Commit) {
    $main = Invoke-ReleaseGit $Root @('ls-remote', '--exit-code', 'origin', 'refs/heads/main')
    if (($main -split '\s+', 2)[0] -ne $Commit) {
        throw 'A release deve usar o commit atual da main no GitHub. Integre e envie os commits pendentes antes de gerar o pacote.'
    }
}

function Get-ReleaseBaselineEntries([string[]]$Lines) {
    $Lines | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') }
}

function Get-ReleaseHistory {
    param([string]$Root, [string]$ProdPath, $Source, [string]$LegacyBaseCommit)

    $active = Get-ActiveReleaseName $ProdPath
    $activePath = Get-ActiveReleasePath $ProdPath
    if ($active -and -not $activePath) { throw "Diretorio da release ativa ausente: $active" }
    $activeSourcePath = if ($activePath) { Join-Path $activePath 'RELEASE-SOURCE.json' }
    if ($activeSourcePath -and (Test-Path -LiteralPath $activeSourcePath)) {
        if ($LegacyBaseCommit) { throw 'Use -LegacyBaseCommit apenas na transicao de uma release legada.' }
        $baseCommit = (Read-ReleaseJson $activeSourcePath).commit
    } else {
        if ($LegacyBaseCommit -notmatch '^[0-9a-f]{40}$') {
            throw 'Release ativa sem origem Git verificavel. Reconcilie a versao e as implementacoes em producao e informe o SHA completo em -LegacyBaseCommit.'
        }
        $baseCommit = $LegacyBaseCommit
    }
    if ($baseCommit -notmatch '^[0-9a-f]{40}$') { throw 'Commit da release ativa invalido.' }

    $mergeBase = Invoke-ReleaseGit $Root @('merge-base', $baseCommit, $Source.commit)
    if ($mergeBase -ne $baseCommit) {
        throw "O commit da release ativa ($baseCommit) precisa estar no historico da candidata."
    }
    $releasesPath = Join-Path $ProdPath 'releases'
    $lastPrepared = Get-ChildItem -LiteralPath $releasesPath -Directory -ErrorAction SilentlyContinue |
        ForEach-Object { Get-Item -LiteralPath (Join-Path $_.FullName 'RELEASE-READY.txt') -ErrorAction SilentlyContinue } |
        Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
    $previousPreparedCommit = ''
    if ($lastPrepared) {
        $previousPreparedCommit = (Read-ReleaseJson (Join-Path $lastPrepared.DirectoryName 'RELEASE-SOURCE.json')).commit
        if ($previousPreparedCommit -notmatch '^[0-9a-f]{40}$' -or
            (Invoke-ReleaseGit $Root @('merge-base', $previousPreparedCommit, $Source.commit)) -ne $previousPreparedCommit) {
            throw "O commit do ultimo pacote concluido ($previousPreparedCommit) precisa estar no historico da candidata."
        }
    }
    $basePackage = Invoke-ReleaseGit $Root @('show', ("${baseCommit}:package.json")) | Out-String | ConvertFrom-Json
    if ($baseCommit -ne $Source.commit -and -not (Test-ReleaseVersionIncreased $Source.version $basePackage.version)) {
        throw "A versao candidata ($($Source.version)) precisa ser superior a da base ($($basePackage.version))."
    }
    foreach ($file in @('deploy/test-baseline-failures.txt', 'deploy/test-baseline-typecheck.txt')) {
        $previous = @()
        if (Invoke-ReleaseGit $Root @('ls-tree', '--name-only', $baseCommit, '--', $file)) {
            $previous = @(Get-ReleaseBaselineEntries (Invoke-ReleaseGit $Root @('show', "${baseCommit}:$file")))
        }
        $current = @(Get-ReleaseBaselineEntries (Get-Content -LiteralPath (Join-Path $Root $file) -Encoding UTF8))
        $added = @($current | Where-Object { $_ -cnotin $previous })
        if ($added.Count) { throw "Corrija as falhas novas em vez de aceita-las em ${file}: $($added -join '; ')" }
    }
    $range = "$baseCommit..$($Source.commit)"
    return [pscustomobject]@{
        baseRelease = [string]$active
        baseCommit = $baseCommit
        previousPreparedCommit = $previousPreparedCommit
        commits = @(Invoke-ReleaseGit $Root @('rev-list', '--reverse', '--topo-order', $range))
        changes = @(Invoke-ReleaseGit $Root @('log', '--reverse', '--topo-order', '--format=%H %s', $range))
    }
}

function Test-ReleaseVersionIncreased([string]$Candidate, [string]$Previous) {
    if ($Candidate -notmatch '^\d+\.\d+\.\d+$' -or $Previous -notmatch '^\d+\.\d+\.\d+$') {
        throw 'Versao SemVer invalida na comparacao entre releases.'
    }
    $a = $Candidate.Split('.')
    $b = $Previous.Split('.')
    for ($i = 0; $i -lt 3; $i++) {
        # Compara inclusive componentes acima do limite de System.Version.
        if ($a[$i].Length -ne $b[$i].Length) { return $a[$i].Length -gt $b[$i].Length }
        $comparison = [string]::CompareOrdinal($a[$i], $b[$i])
        if ($comparison -ne 0) { return $comparison -gt 0 }
    }
    return $false
}

function Assert-PublishReleasePolicy {
    param([string]$ProdPath, [string]$ReleaseName, [switch]$Preparing)

    $release = Join-Path (Join-Path $ProdPath 'releases') $ReleaseName
    $readyFile = Join-Path $release 'RELEASE-READY.txt'
    if (-not $Preparing -and -not (Test-Path -LiteralPath $readyFile -PathType Leaf)) {
        throw "Release $ReleaseName sem preparacao concluida. Gere e envie um pacote completo."
    }
    $source = Read-ReleaseJson (Join-Path $release 'RELEASE-SOURCE.json')
    if (-not $Preparing -and (Get-Content -LiteralPath $readyFile -Raw).Trim() -ne $source.commit) {
        throw 'Marcador de preparacao aponta para outro commit.'
    }
    $history = Read-ReleaseJson (Join-Path $release 'RELEASE-HISTORY.json')
    $manifest = Read-ReleaseJson (Join-Path $release 'RELEASE-INTEGRITY.json')
    foreach ($required in @('RELEASE-SOURCE.json', 'RELEASE-HISTORY.json', 'CHANGES.txt', 'RELEASE.txt', 'app/frontend/version.json')) {
        if (-not $manifest.files.PSObject.Properties[$required]) {
            throw "Manifesto de publicacao incompleto: $required"
        }
    }
    if ($source.tests -ne 'ok' -or $source.commit -notmatch '^[0-9a-f]{40}$' -or
        $history.baseCommit -notmatch '^[0-9a-f]{40}$' -or
        ($source.commit -ne $history.baseCommit -and $source.commit -ne @($history.commits)[-1])) {
        throw 'Origem, historico ou testes da release invalidos.'
    }

    $active = Get-ActiveReleaseName $ProdPath
    if ($active -eq $ReleaseName) { return }
    $activePath = Get-ActiveReleasePath $ProdPath
    if ($active -and -not $activePath) { throw "Diretorio da release ativa ausente: $active" }
    $activeSourcePath = if ($activePath) { Join-Path $activePath 'RELEASE-SOURCE.json' }
    if ($activeSourcePath -and (Test-Path -LiteralPath $activeSourcePath)) {
        $previous = Read-ReleaseJson $activeSourcePath
        if (($previous.commit -ne $history.baseCommit -and $previous.commit -notin @($history.commits)) -or
            -not (Test-ReleaseVersionIncreased $source.version $previous.version)) {
            throw "A candidata precisa conter o commit da release ativa ($active) e ter versao superior."
        }
    } elseif ([string]$active -ne $history.baseRelease) {
        throw 'A release legada ativa mudou desde a preparacao. Reconcilie a base e gere outro pacote.'
    }
}

function Assert-ReleaseRehearsal {
    param([string]$ReleasePath, [string]$ActiveRelease, [string]$ReleaseName)

    $receipt = Read-ReleaseJson (Join-Path $ReleasePath 'RELEASE-REHEARSAL.json')
    $hash = (Get-FileHash -LiteralPath (Join-Path $ReleasePath 'RELEASE-INTEGRITY.json')).Hash
    if ($receipt.manifestHash -ne $hash -or ($ActiveRelease -ne $ReleaseName -and
        $receipt.activeRelease -ne $ActiveRelease)) {
        throw 'Ensaio invalido para o pacote ou para a release ativa atual. Reexecute ensaio-zero-downtime.ps1.'
    }
}
