[CmdletBinding()]
param([string]$ProjectRoot = '')

$ErrorActionPreference = 'Stop'
if (-not $ProjectRoot) { $ProjectRoot = Split-Path -Parent $PSScriptRoot }
$failureCount = 0
Get-ChildItem -LiteralPath $ProjectRoot -Filter '*.ps1' | ForEach-Object {
    $tokens = $null
    $parseErrors = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile(
        $_.FullName, [ref]$tokens, [ref]$parseErrors
    )
    $bytes = [IO.File]::ReadAllBytes($_.FullName)
    $containsUnicode = [Text.Encoding]::UTF8.GetString($bytes) -match '[^\x00-\x7F]'
    $hasBom = $bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191
    if (@($parseErrors).Count -gt 0 -or ($containsUnicode -and -not $hasBom)) {
        Write-Output ('FAIL: ' + $_.Name)
        $parseErrors | ForEach-Object { Write-Output $_.Message }
        if ($containsUnicode -and -not $hasBom) { Write-Output 'Non-ASCII scripts must use UTF-8 with BOM.' }
        $failureCount += 1
    } else {
        Write-Output ('PASS: ' + $_.Name)
    }
}
if ($failureCount -gt 0) { exit 1 }
