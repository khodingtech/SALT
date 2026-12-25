# Local PowerShell bridge. Supply the Python interpreter with the SALT wheel installed.
function Invoke-Salt {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Project,
        [Parameter(Mandatory)][string]$Product,
        [Parameter(Mandatory)][System.Collections.IDictionary]$Request,
        [string]$Python = "python"
    )
    $file = (Resolve-Path -LiteralPath $Project -ErrorAction Stop).ProviderPath
    $payload = ConvertTo-Json -InputObject $Request -Depth 64 -Compress -ErrorAction Stop -WarningAction Stop
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    if ($OutputEncoding.GetByteCount($payload) -gt 262142) { throw "Request exceeds 256 KiB." }
    $raw = $payload | & $Python -I -m salt_runtime.services.bridge --project $file --product $Product
    $exit = $LASTEXITCODE
    if (-not $raw) { throw "SALT did not respond." }
    $reply = $raw | ConvertFrom-Json -ErrorAction Stop
    if ($exit -ne 0 -or $reply.version -ne 1 -or $reply.error) {
        throw "SALT request failed. $($reply.error)"
    }
    return ,$reply.result
}
Export-ModuleMember -Function Invoke-Salt
