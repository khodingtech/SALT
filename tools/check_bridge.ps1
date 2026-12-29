param([string]$Python)
$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "../integrations/powershell/Salt.psm1")
$request = @{
    pipeline = (Get-Content -Raw -Encoding UTF8 business/pipelines/main.json | ConvertFrom-Json)
    inputs = (Get-Content -Raw -Encoding UTF8 business/inputs/sample.json | ConvertFrom-Json)
}
$result = Invoke-Salt -Project business/salt.json -Product app -Python $Python -Request $request
if (-not $result.ok -or $result.output.values[0].value -ne "2100.50") {
    throw "Incorrect report from PowerShell"
}
Write-Output "PowerShell workflow verified"

# Plain .NET text avoids serializing file-provider metadata in Windows PowerShell.
$csvPath = (Resolve-Path -LiteralPath "sales-app.csv").ProviderPath
$csvText = [System.IO.File]::ReadAllText($csvPath, [System.Text.Encoding]::UTF8)
$sales = @{
    method = "sales.analyze"
    params = @{ text = $csvText }
}
$report = Invoke-Salt -Project sales-app.json -Product shop -Python $Python -Request $sales
if ($report.sales -ne "3900.50" -or $report.duplicates -ne 1 -or $report.rejected -ne 0) {
    throw "Unexpected sales totals from PowerShell"
}
Write-Output "::notice::Installed PowerShell sales check passed"
