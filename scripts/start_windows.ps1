param([switch]$Rebuild,[switch]$RestartAgent)
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Run=if ($env:QF_RUNTIME) { [IO.Path]::GetFullPath($env:QF_RUNTIME) } else { Join-Path $Root '.runtime' }
New-Item -ItemType Directory -Path $Run -Force | Out-Null

function Default-Setting($Name,$Value) {
    if (-not [Environment]::GetEnvironmentVariable($Name,'Process')) {
        [Environment]::SetEnvironmentVariable($Name,[string]$Value,'Process')
    }
}
$Defaults=@{
    QF_HOME=$Root; QF_AGENT_DATA=(Join-Path $Run 'agent'); QF_LOG_DIR=(Join-Path $Run 'ruoyi-logs')
    QF_DB_HOST='127.0.0.1'; QF_DB_PORT=33306; QF_DB_USER='root'; QF_DB_NAME='qf_clinic'
    QF_REDIS_HOST='127.0.0.1'; QF_REDIS_PORT=36379; QF_JAVA_PORT=38080
    QF_AGENT_PORT=38081; QF_WEB_PORT=35173
}
$Defaults.GetEnumerator() | ForEach-Object { Default-Setting $_.Key $_.Value }
Default-Setting QF_JAVA_URL "http://127.0.0.1:$env:QF_JAVA_PORT"
Default-Setting QF_AI_URL "http://127.0.0.1:$env:QF_AGENT_PORT"
if ($env:QF_DB_NAME -notmatch '^[A-Za-z0-9_]+$') { throw 'Invalid QF_DB_NAME' }
$Secrets=Join-Path $Run 'secrets.env'
if (-not (Test-Path -LiteralPath $Secrets)) {
    @(
        'QF_BRIDGE_SECRET=' + [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
        'QF_TOKEN_SECRET=' + [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    ) | Set-Content -LiteralPath $Secrets -Encoding ascii
}
Get-Content -LiteralPath $Secrets | ForEach-Object {
    $name,$value=$_ -split '=',2
    Default-Setting $name $value
}

function Is-PortOpen($HostName,$Port) {
    $socket=[Net.Sockets.TcpClient]::new()
    try { return $socket.ConnectAsync($HostName,[int]$Port).Wait(450) -and $socket.Connected }
    catch { return $false }
    finally { $socket.Dispose() }
}
function Wait-Port($Name,$HostName,$Port) {
    for ($i=0;$i -lt 90;$i++) {
        if (Is-PortOpen $HostName $Port) { return }
        Start-Sleep -Milliseconds 350
    }
    throw "$Name did not listen on port $Port. Check $Run."
}
function Run-Process($Name,$Exe,$Arguments,$WorkDir) {
    $options=@{
        FilePath=$Exe; ArgumentList=$Arguments; WorkingDirectory=$WorkDir; WindowStyle='Hidden'
        RedirectStandardOutput=(Join-Path $Run "$Name.stdout.log")
        RedirectStandardError=(Join-Path $Run "$Name.stderr.log")
    }
    (Start-Process @options -PassThru).Id | Set-Content -LiteralPath (Join-Path $Run "$Name.pid")
}

$Mysql=if ($env:QF_MYSQL) { $env:QF_MYSQL } else { (Get-Command mysql.exe).Source }
$MysqlBin=Split-Path -Parent $Mysql
if (-not (Is-PortOpen $env:QF_DB_HOST $env:QF_DB_PORT)) {
    if ($env:QF_DB_HOST -ne '127.0.0.1' -or $env:QF_DB_PASSWORD) {
        throw 'Start the configured MySQL server first.'
    }
    $Server=Join-Path $MysqlBin 'mysqld.exe'
    $Base=Split-Path -Parent $MysqlBin
    $Data=Join-Path $Run 'mysql'
    $MysqlData=$Data
    if ($Data -match '[^\x00-\x7F]') {
        $AsciiRun=Join-Path $env:LOCALAPPDATA 'qf_clinic_run'
        if (-not (Test-Path -LiteralPath $AsciiRun)) {
            cmd /c "mklink /J ""$AsciiRun"" ""$Run""" | Out-Null
        }
        $MysqlData=Join-Path $AsciiRun 'mysql'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Data 'mysql'))) {
        New-Item -ItemType Directory -Path $Data -Force | Out-Null
        & $Server --no-defaults --initialize-insecure "--basedir=$Base" "--datadir=$MysqlData" --console
        if ($LASTEXITCODE) { throw 'MySQL initialization failed.' }
    }
    Run-Process 'mysql' $Server "--no-defaults --basedir=""$Base"" --datadir=""$MysqlData"" --bind-address=127.0.0.1 --port=$env:QF_DB_PORT --mysqlx=0 --console" $Root
    Wait-Port 'MySQL' $env:QF_DB_HOST $env:QF_DB_PORT
}
$DbArgs=@('--protocol=tcp',"--host=$env:QF_DB_HOST","--port=$env:QF_DB_PORT","--user=$env:QF_DB_USER",'--default-character-set=utf8mb4','--batch','--skip-column-names')
if ($env:QF_DB_PASSWORD) { $env:MYSQL_PWD=$env:QF_DB_PASSWORD }
try {
    & $Mysql @DbArgs -e "CREATE DATABASE IF NOT EXISTS $env:QF_DB_NAME CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
    if ($LASTEXITCODE) { throw 'Cannot create or open demo database.' }
    $BaseSql='source/backend/sql'
    $Upstream=(Get-ChildItem -Path $BaseSql -Filter 'ry_*.sql' -File | Select-Object -First 1).Name
    foreach ($stage in @(@('sys_user',$Upstream,'quartz.sql'),@('qf_confirmation','qf_clinic.sql'))) {
        $seeded=& $Mysql @DbArgs $env:QF_DB_NAME -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='$($stage[0])';"
        if ($LASTEXITCODE) { throw 'Cannot inspect demo database.' }
        if ($seeded -eq '0') {
            foreach ($sql in $stage[1..($stage.Length-1)]) {
                & $Mysql @DbArgs $env:QF_DB_NAME -e "SOURCE $BaseSql/$sql"
                if ($LASTEXITCODE) { throw "Initialization failed for $sql" }
            }
        }
    }
    & $Mysql @DbArgs $env:QF_DB_NAME -e "SOURCE $BaseSql/qf_patient_registration.sql"
    if ($LASTEXITCODE) { throw 'Patient registration migration failed.' }
    & $Mysql @DbArgs $env:QF_DB_NAME -e "SOURCE $BaseSql/qf_week3.sql"
    if ($LASTEXITCODE) { throw 'V3.0 migration failed.' }
    & $Mysql @DbArgs $env:QF_DB_NAME -e "SOURCE $BaseSql/qf_week4.sql"
    if ($LASTEXITCODE) { throw 'V4.0 migration failed.' }
    foreach ($sql in @('qf_week5.sql','qf_week5_map.sql','qf_week6.sql')) {
        & $Mysql @DbArgs $env:QF_DB_NAME -e "SOURCE $BaseSql/$sql"
        if ($LASTEXITCODE) { throw "Incremental migration failed for $sql" }
    }
} finally {
    if ($env:QF_DB_PASSWORD) { Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue }
}
if (-not (Is-PortOpen $env:QF_REDIS_HOST $env:QF_REDIS_PORT)) {
    if ($env:QF_REDIS_HOST -ne '127.0.0.1' -or $env:QF_REDIS_PASSWORD) { throw 'Start the configured Redis server.' }
    $Redis=$env:QF_REDIS_SERVER
    if (-not $Redis) {
        $Redis=(Get-ChildItem -LiteralPath (Join-Path $Root '.runtime/redis') -Filter 'redis-server.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
    }
    if (-not $Redis) { $Redis=(Get-Command redis-server.exe -ErrorAction SilentlyContinue).Source }
    if (-not $Redis) { throw 'Redis unavailable. Set QF_REDIS_SERVER or start a compatible local server.' }
    $RedisDir=$Run
    if ($Run -match '[^\x00-\x7F]') {
        $AsciiRun=Join-Path $env:LOCALAPPDATA 'qf_clinic_run'
        if (-not (Test-Path -LiteralPath $AsciiRun)) {
            cmd /c "mklink /J ""$AsciiRun"" ""$Run""" | Out-Null
        }
        $RedisDir=$AsciiRun
    }
    Run-Process 'redis' $Redis "--bind 127.0.0.1 --port $env:QF_REDIS_PORT --appendonly no --dir ""$RedisDir""" $Root
    Wait-Port 'Redis' $env:QF_REDIS_HOST $env:QF_REDIS_PORT
}

$Python=$env:QF_PYTHON
if (-not $Python) {
    $Bundled=Join-Path $Root '.runtime/python/python.exe'
    $Python=if (Test-Path -LiteralPath $Bundled) { $Bundled } else { (Get-Command python.exe).Source }
}
& $Python -c 'import sys; assert sys.version_info[:2] == (3,13), "Python 3.13 required"'
if ($LASTEXITCODE) { throw 'Set QF_PYTHON to a Python 3.13 executable.' }
if ($RestartAgent -and (Is-PortOpen '127.0.0.1' $env:QF_AGENT_PORT)) {
    $port = [int]$env:QF_AGENT_PORT
    $line = netstat -ano -p TCP | Select-String "^\s*TCP\s+127\.0\.0\.1:$port\s+\S+\s+LISTENING\s+(\d+)\s*$" | Select-Object -First 1
    if (-not $line) { throw "Could not identify the local Agent process on port $port." }
    $agentId = [int]$line.Matches[0].Groups[1].Value
    $process = Get-Process -Id $agentId
    $agentPidFile = Join-Path $Run 'agent.pid'
    $owned = (Test-Path -LiteralPath $agentPidFile) -and ((Get-Content -LiteralPath $agentPidFile) -eq "$agentId")
    $localPythonPath = Join-Path $Root '.runtime/python/python.exe'
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/healthz" -TimeoutSec 5
    if ($health.state -ne 'ok' -or $health.version -ne '2.0.0' -or
        (-not $owned -and $process.Path -ne $localPythonPath) -or
        $process.Path -ne (Get-Item -LiteralPath $Python).FullName) {
        throw "The listener on port $port could not be confirmed as this project's Agent."
    }
    Stop-Process -Id $agentId
    if (-not $process.WaitForExit(10000)) { throw 'The Agent did not stop within ten seconds.' }
}
if (-not (Is-PortOpen '127.0.0.1' $env:QF_AGENT_PORT)) {
    & $Python -c 'import uvicorn, langgraph; from langgraph.checkpoint.sqlite import SqliteSaver'
    if ($LASTEXITCODE) {
        & $Python -m pip install -r source/agent/requirements.txt
        if ($LASTEXITCODE) { throw 'Python dependencies failed.' }
    }
    $keyFile = Join-Path $Run 'deepseek.key'
    $keyLoaded = $false
    if (-not $env:DEEPSEEK_API_KEY -and (Test-Path -LiteralPath $keyFile)) {
        try {
            $wrapped = Get-Content -LiteralPath $keyFile -Raw
            $secureKey = ConvertTo-SecureString -String $wrapped.Trim()
            try { $env:DEEPSEEK_API_KEY = [Net.NetworkCredential]::new('', $secureKey).Password }
            finally { $secureKey.Dispose() }
            $keyLoaded = $true
        } catch {
            Write-Warning 'DeepSeek key is unreadable for this Windows account. Run configure_deepseek.bat to set it again.'
        }
    }
    try {
        Run-Process 'agent' $Python "-m uvicorn --app-dir source/agent main:app --host 127.0.0.1 --port $env:QF_AGENT_PORT" $Root
    } finally {
        if ($keyLoaded) { Remove-Item Env:DEEPSEEK_API_KEY }
    }
    Wait-Port 'Agent' '127.0.0.1' $env:QF_AGENT_PORT
}

$Jar=Join-Path $Root 'source/backend/ruoyi-admin/target/ruoyi-admin.jar'
$Prebuilt=Join-Path $Root 'deploy/ruoyi-admin.jar'
if (-not (Is-PortOpen '127.0.0.1' $env:QF_JAVA_PORT)) {
    if ($Rebuild -or (-not (Test-Path -LiteralPath $Jar) -and -not (Test-Path -LiteralPath $Prebuilt))) {
        & (Get-Command mvn.cmd).Source -f source/backend/pom.xml "-Dmaven.repo.local=$Run/maven" -DskipTests package
        if ($LASTEXITCODE) { throw 'RuoYi build failed.' }
    }
    $Selected=if (Test-Path -LiteralPath $Jar) { $Jar } else { $Prebuilt }
    $RuntimeJar=Join-Path $Run 'clinic.jar'
    Copy-Item -LiteralPath $Selected -Destination $RuntimeJar -Force
    Run-Process 'java' (Get-Command java.exe).Source "-Duser.timezone=Asia/Shanghai -jar ""$RuntimeJar"" --spring.profiles.active=druid,clinic" $Root
    Wait-Port 'RuoYi' '127.0.0.1' $env:QF_JAVA_PORT
}
if (-not (Is-PortOpen '127.0.0.1' $env:QF_WEB_PORT)) {
    $Web=Join-Path $Root 'source/frontend'
    if ((Test-Path -LiteralPath (Join-Path $Web 'dist/index.html')) -or
        (Test-Path -LiteralPath (Join-Path $Root 'deploy/web/index.html'))) {
        Run-Process 'web' $Python 'scripts/serve_web.py' $Root
    } else {
        if (-not (Test-Path -LiteralPath (Join-Path $Web 'node_modules/vite/bin/vite.js'))) {
            & (Get-Command npm.cmd).Source --prefix $Web ci --no-audit --no-fund --registry https://registry.npmjs.org
            if ($LASTEXITCODE) { throw 'Vue installation failed.' }
        }
        Run-Process 'web' (Get-Command node.exe).Source 'node_modules/vite/bin/vite.js' $Web
    }
    Wait-Port 'Vue' '127.0.0.1' $env:QF_WEB_PORT
}
Write-Host "QF web http://127.0.0.1:$env:QF_WEB_PORT/clinic/assistant"
Write-Host "Logs $Run"
