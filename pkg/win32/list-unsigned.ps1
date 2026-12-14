<#
    List the executables and libraries under one or more directories that have
    no Authenticode signature, in batches that pkg\win32\sign-files.bat can
    sign one call at a time:

        powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File list-unsigned.ps1 -OutDir <dir> <root> [<root> ...]

    Each batch is written to <OutDir>\batch-NNN.txt, one full path per line.
    With -ListOnly, the files are reported but no batches are written, and the
    restrictions on the paths that signing imposes do not apply, which is what
    an unsigned build uses. With -FailIfAny, nothing is written, and the script
    fails if any unsigned file is found, which Make.bat uses to check that
    signing left none behind.

    Windows' Smart App Control refuses to load native code that is neither
    signed nor known to Microsoft's reputation service, and the extension
    modules that pip installs from wheels are not signed by their authors, nor
    is anything else here that its author did not sign. Files that are
    already signed are left alone, so that a signature of their own (Python's,
    or Microsoft's on the Direct3D compiler, say) is never replaced; files
    whose signature is present but does not validate are reported and left
    alone too, as signing over them would hide a problem rather than fix it.

    A batch never holds two files with the same name, because signtool's /dg
    names each digest after the file's name alone, and is kept well under
    cmd.exe's 8191 character command line limit, since sign-files.bat passes
    the whole batch to signtool on one line. That applies twice over: once to
    the files themselves, and once to the digest files sign-files.bat names
    after them under %TEMP%, which can be the longer of the two lists.
#>
# Without this, PowerShell gives every parameter a position, and the first
# directory would be taken as -MaxChars rather than as one of -Root.
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)][string]$OutDir,
    [switch]$FailIfAny,
    [switch]$ListOnly,
    [int]$MaxChars = 6000,
    [Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)][string[]]$Root
)

$ErrorActionPreference = 'Stop'

$extensions = @('.exe', '.dll', '.pyd', '.node')

$unsigned = @()
$invalid = @()
foreach ($dir in $Root) {
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
        throw "list-unsigned: directory not found: $dir"
    }
    Get-ChildItem -LiteralPath $dir -Recurse -File -Force |
        Where-Object { $extensions -contains $_.Extension.ToLowerInvariant() } |
        Sort-Object FullName |
        ForEach-Object {
            $status = (Get-AuthenticodeSignature -LiteralPath $_.FullName).Status
            if ($status -eq 'NotSigned') {
                $unsigned += $_
            } elseif ($status -ne 'Valid') {
                $invalid += "$($_.FullName) ($status)"
            }
        }
}

foreach ($f in $invalid) {
    Write-Host "list-unsigned: warning: signature present but not valid, leaving alone: $f"
}

if ($FailIfAny) {
    if ($unsigned.Count -gt 0) {
        $unsigned | ForEach-Object { Write-Host "list-unsigned: still unsigned: $($_.FullName)" }
        throw "list-unsigned: $($unsigned.Count) file(s) are still unsigned"
    }
    Write-Host 'list-unsigned: no unsigned files remain'
    exit 0
}

if ($ListOnly) {
    $unsigned | ForEach-Object { Write-Host "list-unsigned: unsigned: $($_.FullName)" }
    Write-Host "list-unsigned: $($unsigned.Count) unsigned file(s)"
    exit 0
}

# sign-files.bat writes each file's digest to
# %TEMP%\sign-files-<two %RANDOM% values>\<name>.dig, and passes those to
# signtool on one line too. %RANDOM% is at most five digits.
$digestDirLength = ($env:TEMP + '\sign-files-').Length + 10

# Greedily place each file in the first batch that has room for it and holds no
# file of the same name.
$batches = New-Object System.Collections.ArrayList
foreach ($f in $unsigned) {
    $path = $f.FullName
    # Make.bat and sign-files.bat build the argument lists with delayed
    # expansion, which would eat a ! and, on a line holding one, a ^ even
    # inside quotes; CALL would expand a %; and cmd.exe reads the batch in the
    # console code page rather than as UTF-8. The paths are parsed several
    # times on the way to signtool, so cmd.exe's other special characters are
    # refused too, rather than relying on the quoting at every step.
    if ($path -match '[!%^&|<>()"]' -or $path -match '[^\x20-\x7E]') {
        throw "list-unsigned: cannot pass this path through cmd.exe: $path"
    }
    $name = $f.Name.ToLowerInvariant()
    # Each argument is quoted and preceded by a space.
    $cost = $path.Length + 3
    $digestCost = $digestDirLength + 1 + $f.Name.Length + '.dig'.Length + 3
    $batch = $null
    foreach ($b in $batches) {
        if (-not $b.Names.Contains($name) -and
            ($b.Chars + $cost) -le $MaxChars -and
            ($b.DigestChars + $digestCost) -le $MaxChars) {
            $batch = $b
            break
        }
    }
    if ($null -eq $batch) {
        $batch = [pscustomobject]@{
            Names = New-Object 'System.Collections.Generic.HashSet[string]'
            Paths = New-Object System.Collections.ArrayList
            Chars = 0
            DigestChars = 0
        }
        [void]$batches.Add($batch)
    }
    [void]$batch.Names.Add($name)
    [void]$batch.Paths.Add($path)
    $batch.Chars += $cost
    $batch.DigestChars += $digestCost
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
for ($i = 0; $i -lt $batches.Count; $i++) {
    $file = Join-Path $OutDir ('batch-{0:D3}.txt' -f ($i + 1))
    [IO.File]::WriteAllLines($file, [string[]]$batches[$i].Paths)
}

$unsigned | ForEach-Object { Write-Host "list-unsigned: unsigned: $($_.FullName)" }
Write-Host "list-unsigned: $($unsigned.Count) unsigned file(s) in $($batches.Count) batch(es)"
exit 0
