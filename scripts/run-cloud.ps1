param(
    [string]$Notebook = "examples/notebook",
    [string]$State = ".marginmolt/cloud"
)
$ErrorActionPreference = "Stop"
$previousAccount = $env:CLOUDFLARE_ACCOUNT_ID
$previousToken = $env:CLOUDFLARE_API_TOKEN
try {
    if (-not ($previousAccount -and $previousToken)) {
        $file = Join-Path $env:LOCALAPPDATA "MarginMolt/workers-ai.credential.xml"
        $credential = Import-Clixml -LiteralPath $file
        $env:CLOUDFLARE_ACCOUNT_ID = $credential.UserName
        $env:CLOUDFLARE_API_TOKEN = $credential.GetNetworkCredential().Password
    }
    python -m marginmolt.cli scan $Notebook --state $State --model cloudflare
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    python -m marginmolt.cli review --state $State
    exit $LASTEXITCODE
} finally {
    $env:CLOUDFLARE_ACCOUNT_ID = $previousAccount
    $env:CLOUDFLARE_API_TOKEN = $previousToken
}
