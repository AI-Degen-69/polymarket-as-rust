# Guard pristine capture pools against accidental deletion or modification on Windows NTFS.
# Uses explicit specific-right Deny ACEs:
#   - Directories: (CI)(DE,DC) only (no (OI)) so temp/lock/manifest atomic updates keep working
#   - Files:       ReadOnly (+R) + (DE,WD,AD,WEA,WA)
# Never denies Everyone, NT AUTHORITY\SYSTEM, or BUILTIN\Administrators.
# Usage:
#   pwsh -NoProfile -File scripts/protect-pristine.ps1 -Action Status
#   pwsh -NoProfile -File scripts/protect-pristine.ps1 -Action Lock
#   pwsh -NoProfile -File scripts/protect-pristine.ps1 -Action HardenOwner [-IncludeHoldout] [-Elevate]
#   pwsh -NoProfile -File scripts/protect-pristine.ps1 -Action Unlock -Path data/pristine -ConfirmUnlock
[CmdletBinding()]
param(
    [ValidateSet("Status", "Lock", "Unlock", "HardenOwner")]
    [string]$Action = "Status",

    [string[]]$TargetDirs = @("data/pristine", "data/pristine-15m"),

    [string[]]$ExtraFiles = @("logs/research/2026-12-29-btc-15m-ws-observation/btc-15m-4w.jsonl"),

    [switch]$IncludeHoldout,

    [string]$Path = "",

    [switch]$ConfirmUnlock,

    [switch]$Elevate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot

function Resolve-RepoPath {
    param([string]$InputPath)
    if ([System.IO.Path]::IsPathRooted($InputPath)) {
        return [System.IO.Path]::GetFullPath($InputPath)
    }
    return [System.IO.Path]::GetFullPath((Join-Path $RepoRoot $InputPath))
}

function Get-DenyPrincipals {
    $list = [System.Collections.Generic.List[string]]::new()
    $list.Add("*S-1-5-32-545") # BUILTIN\Users

    $reservedUsers = @("system", "local service", "network service")
    $user = if ($env:USERDOMAIN -and $env:USERNAME) {
        "$($env:USERDOMAIN)\$($env:USERNAME)"
    } elseif ($env:USERNAME) {
        $env:USERNAME
    } else {
        ""
    }
    if ($env:USERNAME -and ($reservedUsers -notcontains $env:USERNAME.Trim().ToLowerInvariant()) -and $user -and -not $list.Contains($user)) {
        $list.Add($user)
    }

    $null = & net localgroup CodexSandboxUsers 2>$null
    if ($LASTEXITCODE -eq 0 -and -not $list.Contains("CodexSandboxUsers")) {
        $list.Add("CodexSandboxUsers")
    }
    return @($list)
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-IcaclsChecked {
    param(
        [string[]]$Arguments,
        [string]$Context
    )
    $output = & icacls @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        $joined = ($output | ForEach-Object { "$_" }) -join " "
        throw "icacls failed for ${Context}: $joined"
    }
    return $output
}

function Lock-Directory {
    param(
        [string]$DirPath,
        [string[]]$Principals
    )
    $argsList = [System.Collections.Generic.List[string]]::new()
    $argsList.Add($DirPath)
    foreach ($p in $Principals) {
        $argsList.Add("/deny")
        $argsList.Add("${p}:(CI)(DE,DC)")
    }
    $null = Invoke-IcaclsChecked -Arguments $argsList.ToArray() -Context "dir $DirPath"
}

function Lock-File {
    param(
        [string]$FilePath,
        [string[]]$Principals
    )
    if (-not (Get-Item -LiteralPath $FilePath).IsReadOnly) {
        Set-ItemProperty -LiteralPath $FilePath -Name IsReadOnly -Value $true
    }
    $argsList = [System.Collections.Generic.List[string]]::new()
    $argsList.Add($FilePath)
    foreach ($p in $Principals) {
        $argsList.Add("/deny")
        $argsList.Add("${p}:(DE,WD,AD,WEA,WA)")
    }
    $null = Invoke-IcaclsChecked -Arguments $argsList.ToArray() -Context "file $FilePath"
}

function Unlock-SinglePath {
    param(
        [string]$ItemPath,
        [string[]]$Principals
    )
    $argsList = [System.Collections.Generic.List[string]]::new()
    $argsList.Add($ItemPath)
    foreach ($p in $Principals) {
        $argsList.Add("/remove:d")
        $argsList.Add($p)
    }
    $null = Invoke-IcaclsChecked -Arguments $argsList.ToArray() -Context "unlock $ItemPath"
    if (Test-Path -LiteralPath $ItemPath -PathType Leaf) {
        Set-ItemProperty -LiteralPath $ItemPath -Name IsReadOnly -Value $false
    }
}

function Get-AcceptedPrincipalNames {
    param([string[]]$Principals)
    $accepted = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($p in $Principals) {
        $null = $accepted.Add($p)
        $trimmed = $p.TrimStart("*")
        $null = $accepted.Add($trimmed)
        if ($trimmed -match "^S-1-") {
            try {
                $sid = [System.Security.Principal.SecurityIdentifier]::new($trimmed)
                $acct = $sid.Translate([System.Security.Principal.NTAccount]).Value
                $null = $accepted.Add($acct)
                if ($acct.Contains("\")) {
                    $null = $accepted.Add(($acct -split "\\", 2)[1])
                }
            } catch {
                # Ignore SID translation failure on non-standard environments.
            }
        } elseif ($trimmed.Contains("\")) {
            $null = $accepted.Add(($trimmed -split "\\", 2)[1])
        }
    }
    return $accepted
}

function Get-IcaclsAceEntries {
    param(
        [string]$TargetPath,
        [object[]]$Lines
    )
    $entries = [System.Collections.Generic.List[pscustomobject]]::new()
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        $text = "$($Lines[$i])".TrimEnd()
        if (-not $text -or $text -match "^Successfully processed") {
            continue
        }
        if ($i -eq 0 -and $text.StartsWith("$TargetPath ", [System.StringComparison]::OrdinalIgnoreCase)) {
            $text = $text.Substring($TargetPath.Length + 1)
        }
        $text = $text.Trim()
        $colonIdx = $text.LastIndexOf(":")
        if ($colonIdx -lt 1) {
            continue
        }
        $principal = $text.Substring(0, $colonIdx).Trim()
        $perms = $text.Substring($colonIdx + 1).Trim()
        $tokens = @([regex]::Matches($perms, "\(([^)]+)\)") | ForEach-Object { $_.Groups[1].Value.ToUpperInvariant() })
        $entries.Add([pscustomobject]@{
            Principal = $principal
            Tokens    = $tokens
        })
    }
    return @($entries)
}

function Test-PrincipalMatches {
    param(
        [string]$Principal,
        [System.Collections.Generic.HashSet[string]]$Accepted
    )
    if ($Accepted.Contains($Principal)) {
        return $true
    }
    if ($Principal.Contains("\")) {
        return $Accepted.Contains(($Principal -split "\\", 2)[1])
    }
    return $false
}

function Test-DirHasDenyDeDc {
    param(
        [string]$DirPath,
        [System.Collections.Generic.HashSet[string]]$Accepted
    )
    $lines = @(Invoke-IcaclsChecked -Arguments @($DirPath) -Context "status dir $DirPath")
    foreach ($ace in (Get-IcaclsAceEntries -TargetPath $DirPath -Lines $lines)) {
        if (-not (Test-PrincipalMatches -Principal $ace.Principal -Accepted $Accepted)) {
            continue
        }
        if (($ace.Tokens -notcontains "DENY") -or ($ace.Tokens -notcontains "CI") -or ($ace.Tokens -contains "OI")) {
            continue
        }
        $rights = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
        foreach ($tok in $ace.Tokens) {
            if ($tok -notin @("DENY", "CI", "OI", "I", "NP", "IO")) {
                foreach ($part in ($tok -split ",")) {
                    $null = $rights.Add($part.Trim())
                }
            }
        }
        if ($rights.Contains("DE") -and $rights.Contains("DC")) {
            return $true
        }
    }
    return $false
}

function Test-FileIsSealed {
    param(
        [string]$FilePath,
        [System.Collections.Generic.HashSet[string]]$Accepted
    )
    $item = Get-Item -LiteralPath $FilePath
    if (-not $item.IsReadOnly) {
        return $false
    }
    $lines = @(Invoke-IcaclsChecked -Arguments @($FilePath) -Context "status file $FilePath")
    foreach ($ace in (Get-IcaclsAceEntries -TargetPath $FilePath -Lines $lines)) {
        if (-not (Test-PrincipalMatches -Principal $ace.Principal -Accepted $Accepted)) {
            continue
        }
        if ($ace.Tokens -notcontains "DENY") {
            continue
        }
        $rights = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
        foreach ($tok in $ace.Tokens) {
            if ($tok -notin @("DENY", "CI", "OI", "I", "NP", "IO")) {
                foreach ($part in ($tok -split ",")) {
                    $null = $rights.Add($part.Trim())
                }
            }
        }
        if ($rights.Contains("DE") -and $rights.Contains("WD") -and $rights.Contains("AD") -and $rights.Contains("WEA") -and $rights.Contains("WA")) {
            return $true
        }
    }
    return $false
}

function Test-OwnerHardened {
    param([string]$ItemPath)
    $adminSid = [System.Security.Principal.SecurityIdentifier]::new("S-1-5-32-544")
    $ownerSid = (Get-Acl -LiteralPath $ItemPath).GetOwner([System.Security.Principal.SecurityIdentifier])
    return ($ownerSid.Equals($adminSid))
}

function Get-EffectiveTargetDirs {
    $dirs = [System.Collections.Generic.List[string]]::new()
    foreach ($d in $TargetDirs) {
        $dirs.Add((Resolve-RepoPath $d))
    }
    if ($IncludeHoldout) {
        $holdout = Resolve-RepoPath "data/holdout-sealed"
        if (-not $dirs.Contains($holdout)) {
            $dirs.Add($holdout)
        }
    }
    return @($dirs)
}

function Get-ProtectedFilesInDir {
    param([string]$DirPath)
    $leaf = Split-Path -Leaf $DirPath
    if ($leaf -eq "holdout-sealed") {
        return @(Get-ChildItem -LiteralPath $DirPath -File)
    }
    return @(Get-ChildItem -LiteralPath $DirPath -File -Filter "*_1w.jsonl")
}

$principals = Get-DenyPrincipals
$acceptedPrincipals = Get-AcceptedPrincipalNames -Principals $principals
$effectiveDirs = Get-EffectiveTargetDirs
$resolvedExtraFiles = @($ExtraFiles | ForEach-Object { Resolve-RepoPath $_ })

switch ($Action) {
    "Lock" {
        Write-Host "Deny principals: $($principals -join ', ')"
        foreach ($dir in $effectiveDirs) {
            if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
                Write-Host "[SKIP] missing dir: $dir"
                continue
            }
            Lock-Directory -DirPath $dir -Principals $principals
            $files = Get-ProtectedFilesInDir -DirPath $dir
            foreach ($f in $files) {
                Lock-File -FilePath $f.FullName -Principals $principals
            }
            Write-Host "[LOCKED] $dir ($($files.Count) file(s) sealed)"
        }
        foreach ($ef in $resolvedExtraFiles) {
            if (-not (Test-Path -LiteralPath $ef -PathType Leaf)) {
                Write-Host "[SKIP] missing extra file: $ef"
                continue
            }
            $parent = Split-Path -Parent $ef
            Lock-Directory -DirPath $parent -Principals $principals
            Lock-File -FilePath $ef -Principals $principals
            Write-Host "[LOCKED] $ef (parent dir DC denied)"
        }
    }

    "Status" {
        foreach ($dir in $effectiveDirs) {
            if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
                Write-Host "[MISSING] $dir"
                continue
            }
            $dirSealed = Test-DirHasDenyDeDc -DirPath $dir -Accepted $acceptedPrincipals
            $files = Get-ProtectedFilesInDir -DirPath $dir
            $sealedCount = 0
            foreach ($f in $files) {
                if (Test-FileIsSealed -FilePath $f.FullName -Accepted $acceptedPrincipals) {
                    $sealedCount++
                }
            }
            $ownerHardened = Test-OwnerHardened -ItemPath $dir
            $ownerLabel = if ($ownerHardened) {
                "HARDENED (BUILTIN\Administrators)"
            } else {
                "STANDARD - run -Action HardenOwner as Admin to block icacls bypass"
            }
            Write-Host "$dir | dir_deny_DE_DC=$dirSealed | files=$sealedCount/$($files.Count) sealed | owner=$ownerLabel"
        }
        foreach ($ef in $resolvedExtraFiles) {
            if (-not (Test-Path -LiteralPath $ef -PathType Leaf)) {
                Write-Host "[MISSING] $ef"
                continue
            }
            $parent = Split-Path -Parent $ef
            $dirSealed = Test-DirHasDenyDeDc -DirPath $parent -Accepted $acceptedPrincipals
            $fileSealed = Test-FileIsSealed -FilePath $ef -Accepted $acceptedPrincipals
            $ownerHardened = Test-OwnerHardened -ItemPath $ef
            $ownerLabel = if ($ownerHardened) {
                "HARDENED (BUILTIN\Administrators)"
            } else {
                "STANDARD - run -Action HardenOwner as Admin to block icacls bypass"
            }
            Write-Host "$ef | parent_deny_DE_DC=$dirSealed | file_sealed=$fileSealed | owner=$ownerLabel"
        }
    }

    "HardenOwner" {
        if (-not (Test-IsAdministrator)) {
            $argParts = [System.Collections.Generic.List[string]]::new()
            $argParts.Add("-NoProfile")
            $argParts.Add("-File")
            $argParts.Add("`"$PSCommandPath`"")
            $argParts.Add("-Action")
            $argParts.Add("HardenOwner")
            if ($PSBoundParameters.ContainsKey("TargetDirs")) {
                $argParts.Add("-TargetDirs")
                $argParts.Add((($TargetDirs | ForEach-Object { "`"$_`"" }) -join ","))
            }
            if ($PSBoundParameters.ContainsKey("ExtraFiles")) {
                $argParts.Add("-ExtraFiles")
                $argParts.Add((($ExtraFiles | ForEach-Object { "`"$_`"" }) -join ","))
            }
            if ($IncludeHoldout) {
                $argParts.Add("-IncludeHoldout")
            }
            $argString = $argParts -join " "
            $adminCmd = "pwsh $argString"
            if ($Elevate) {
                Write-Host "Requesting UAC elevation for: $adminCmd"
                Start-Process -FilePath "pwsh" -Verb RunAs -ArgumentList $argString
                exit 0
            }
            Write-Host "Not elevated. To transfer ownership to BUILTIN\Administrators (blocks icacls /remove:d bypass), run in an Administrator PowerShell:"
            Write-Host "  $adminCmd"
            exit 0
        }

        foreach ($dir in $effectiveDirs) {
            if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
                Write-Host "[SKIP] missing dir: $dir"
                continue
            }
            $null = Invoke-IcaclsChecked -Arguments @($dir, "/setowner", "*S-1-5-32-544") -Context "setowner dir $dir"
            $files = Get-ProtectedFilesInDir -DirPath $dir
            foreach ($f in $files) {
                $null = Invoke-IcaclsChecked -Arguments @($f.FullName, "/setowner", "*S-1-5-32-544") -Context "setowner file $($f.FullName)"
            }
            Write-Host "[HARDENED] $dir ($($files.Count) file(s) owned by BUILTIN\Administrators)"
        }
        foreach ($ef in $resolvedExtraFiles) {
            if (-not (Test-Path -LiteralPath $ef -PathType Leaf)) {
                Write-Host "[SKIP] missing extra file: $ef"
                continue
            }
            $parent = Split-Path -Parent $ef
            $null = Invoke-IcaclsChecked -Arguments @($parent, "/setowner", "*S-1-5-32-544") -Context "setowner parent $parent"
            $null = Invoke-IcaclsChecked -Arguments @($ef, "/setowner", "*S-1-5-32-544") -Context "setowner file $ef"
            Write-Host "[HARDENED] $ef (owned by BUILTIN\Administrators)"
        }
    }

    "Unlock" {
        if (-not $Path -or -not $ConfirmUnlock) {
            Write-Error "Unlock requires both -Path and -ConfirmUnlock."
            exit 1
        }
        $resolved = Resolve-RepoPath $Path
        if (-not (Test-Path -LiteralPath $resolved)) {
            Write-Error "Unlock target does not exist: $resolved"
            exit 1
        }
        if (Test-Path -LiteralPath $resolved -PathType Container) {
            Unlock-SinglePath -ItemPath $resolved -Principals $principals
            $children = Get-ChildItem -LiteralPath $resolved -Force -Recurse
            foreach ($child in $children) {
                Unlock-SinglePath -ItemPath $child.FullName -Principals $principals
            }
            Write-Host "[UNLOCKED] $resolved ($($children.Count) child item(s))"
        } else {
            Unlock-SinglePath -ItemPath $resolved -Principals $principals
            Write-Host "[UNLOCKED] $resolved"
        }
    }
}
