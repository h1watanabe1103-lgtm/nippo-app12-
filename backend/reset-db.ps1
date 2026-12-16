$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DbFiles = @(
    (Join-Path $ProjectRoot "nippo.db"),
    (Join-Path $ProjectRoot "nippo.db-wal"),
    (Join-Path $ProjectRoot "nippo.db-shm"),
    (Join-Path $ProjectRoot "nippo.db-journal")
)

Write-Host "次のSQLiteファイルを削除します。"
$DbFiles | ForEach-Object { Write-Host "  $_" }
Write-Host "保存されている社員・日報・業務計画書のデータは削除されます。"
$answer = Read-Host "続行する場合は YES と入力してください"

if ($answer -cne "YES") {
    Write-Host "キャンセルしました。"
    exit 0
}

foreach ($file in $DbFiles) {
    if (Test-Path $file) {
        Remove-Item $file -Force
        Write-Host "削除しました: $file"
    }
}

Write-Host "DBファイルを削除しました。次回FastAPI起動時に空のDBとテーブルが作成されます。"
