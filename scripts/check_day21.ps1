# Run from a Windows development checkout after building ruoyi-admin.
param([switch]$PageDemo,[switch]$ExamTest,[switch]$AgentTest,[int]$HoldSeconds=8,[switch]$Week5Test,[switch]$ArrivalTest,[switch]$ArrivalPageTest,[switch]$HandoverTest,[switch]$HandoverPageTest,[switch]$Day28Test,[switch]$Day29Legacy,[switch]$Day29New,[switch]$Day30Test)
$ErrorActionPreference='Stop'
if ($ArrivalPageTest) { $ArrivalTest=$true }
if ($HandoverPageTest) { $HandoverTest=$true }
$Root=Split-Path -Parent $PSScriptRoot
$Run=Join-Path $Root '.runtime'
$Link=Join-Path $env:LOCALAPPDATA 'qf_clinic_run'
$Redis=(Get-Item "$Run\redis\*\redis-server.exe").FullName
$Jar=Join-Path $Root 'source\backend\ruoyi-admin\target\ruoyi-admin.jar'
$Python=Join-Path $Run 'python\python.exe'
$Check=Join-Path $PSScriptRoot 'day21_check.py'
if (!(Test-Path $Jar)) { throw 'Build ruoyi-admin first.' }
if (!(Test-Path $Link) -or (Get-Item $Link).Target -ne $Run) {
    throw 'Use the English junction prepared by start_windows.ps1 for this checkout.'
}
$Dir=Join-Path $Link 'd21'
New-Item -ItemType Directory -Force $Dir | Out-Null
$Db='qf_day21_'+[guid]::NewGuid().ToString('N').Substring(0,10)
$ops='false'
if ($Day29Legacy -or $Day29New) {
    if ($Day29Legacy -and $Day29New) { throw 'Run Day 29 suites separately.' }
    if ($Day29Legacy) {
        $Db='qf_w34_day29_'+[guid]::NewGuid().ToString('N').Substring(0,10)
        $ops='true'
    }
    $env:QF_DB_NAME=$Db
    $env:QF_DB_HOST='127.0.0.1'
    $env:QF_DB_PORT='33421'
    $env:QF_DB_USER='root'
    $env:QF_DB_PASSWORD=''
    $env:QF_NOTICE_INTERVAL_MS='3600000'
    $env:PYTHONUTF8='1'
}
$Mysql=$Cache=$Backend=$Web=$Agent=$null
function Test-Day21Port([int]$Port) {
    $client=[Net.Sockets.TcpClient]::new()
    try { return $client.ConnectAsync('127.0.0.1',$Port).Wait(250) -and $client.Connected }
    catch { return $false }
    finally { $client.Dispose() }
}
function Wait-Day21Port($Process,[int]$Port) {
    for ($i=0;$i -lt 120;$i++) {
        if ($Process.HasExited) { throw "Process exited. Check $Dir" }
        if (Test-Day21Port $Port) { return }
        Start-Sleep -Milliseconds 500
    }
    throw "Timeout on $Port"
}
foreach ($port in 33421,36421,38421) {
    if (Test-Day21Port $port) { throw "Test port $port already occupied." }
}
try {
    if (($PageDemo -or $ArrivalPageTest -or $HandoverPageTest -or $Day28Test) -and (Test-Day21Port 35422)) { throw 'Demo port 35422 already occupied.' }
    if (!(Test-Path "$Dir\data\mysql")) {
        & mysqld --no-defaults --initialize-insecure "--datadir=$Dir\data"
        if ($LASTEXITCODE) { throw 'Test MySQL initialization failed.' }
    }
    $Mysql=Start-Process (Get-Command mysqld).Source -WindowStyle Hidden -PassThru -RedirectStandardError "$Dir\mysql.log" -ArgumentList "--no-defaults --datadir=`"$Dir\data`" --port=33421 --bind-address=127.0.0.1 --mysqlx=0 --console"
    Wait-Day21Port $Mysql 33421
    $Cache=Start-Process $Redis -WindowStyle Hidden -PassThru -RedirectStandardOutput "$Dir\redis.log" -ArgumentList "--bind 127.0.0.1 --port 36421 --appendonly no --dir `"$Dir`""
    Wait-Day21Port $Cache 36421
    Write-Host "Test schema $Db"
    & $Python -B $Check setup --db $Db
    if ($LASTEXITCODE) { throw 'Migration checks failed.' }
    Copy-Item $Jar "$Dir\test.jar" -Force
    if ($PageDemo -or $AgentTest -or $Week5Test -or $Day28Test -or $Day30Test -or $Day29Legacy -or $Day29New) {
        if (Test-Day21Port 38424) { throw 'Agent test port 38424 already occupied.' }
        $env:QF_BRIDGE_SECRET=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')
        $env:QF_JAVA_URL='http://127.0.0.1:38421'
        $env:QF_AI_URL='http://127.0.0.1:38424'
        $env:QF_AGENT_DATA=Join-Path $Dir $Db
        $env:DEEPSEEK_API_KEY=''
        $Agent=Start-Process $Python -WindowStyle Hidden -WorkingDirectory $Root -PassThru -RedirectStandardError "$Dir\agent.log" -ArgumentList '-B -m uvicorn --app-dir source/agent main:app --host 127.0.0.1 --port 38424'
        Wait-Day21Port $Agent 38424
        if ($AgentTest) { $Check=Join-Path $PSScriptRoot 'day24_check.py' }
        if ($Week5Test) { $Check=Join-Path $PSScriptRoot 'day25_check.py' }
    }
    if ($ExamTest -and !$PageDemo) {
        if ($HoldSeconds -gt 0) { $env:QF_EXAM_HOLD_SECONDS=[string]$HoldSeconds }
        $Check=Join-Path $PSScriptRoot 'day23_check.py'
    }
    if ($ArrivalTest) { $Check=Join-Path $PSScriptRoot 'day26_check.py' }
    if ($HandoverTest) { $Check=Join-Path $PSScriptRoot 'day27_check.py' }
    if ($Day28Test) { $Check=Join-Path $PSScriptRoot 'day28_check.py' }
    if ($Day30Test) { $Check=Join-Path $PSScriptRoot 'day30_check.py' }
    if ($Day29New) { $Check=Join-Path $PSScriptRoot 'day29_check.py' }
    $secret=[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')
    $Backend=Start-Process (Get-Command java).Source -WindowStyle Hidden -WorkingDirectory $Dir -PassThru -RedirectStandardOutput "$Dir\java.log" -RedirectStandardError "$Dir\java.err" -ArgumentList "-Duser.timezone=Asia/Shanghai -DQF_TOKEN_SECRET=$secret -DQF_DB_PORT=33421 -DQF_DB_NAME=$Db -DQF_REDIS_PORT=36421 -DQF_JAVA_PORT=38421 -DQF_OPERATIONS_ENABLED=$ops -jar test.jar --spring.profiles.active=druid,clinic"
    Wait-Day21Port $Backend 38421
    if ($PageDemo -or $ArrivalPageTest -or $HandoverPageTest -or $Day28Test) {
        $env:QF_WEB_PORT='35422'
        $env:QF_JAVA_URL='http://127.0.0.1:38421'
        $Web=Start-Process $Python -WindowStyle Hidden -WorkingDirectory $Root -PassThru -ArgumentList '-B scripts/serve_web.py' -RedirectStandardError "$Dir\web.log"
        Wait-Day21Port $Web 35422
    }
    if ($Day29Legacy) {
        & $Python -B scripts/regression.py --output "$Dir\$Db\original45.json"
        $first=$LASTEXITCODE
        & $Python -B scripts/coordination_acceptance.py --week 4 --output "$Dir\$Db\original30.json"
        if ($first -or $LASTEXITCODE) { throw 'Legacy verification failed. Inspect original45.json and original30.json.' }
    } elseif ($PageDemo) {
        Write-Host 'Clinic: http://127.0.0.1:35422/clinic/referrals'
        Read-Host 'Press Enter to stop the isolated demo'
    } else {
        $env:QF_TEST_ARRIVAL_PAGE=[string][bool]$ArrivalPageTest
        $env:QF_TEST_HANDOVER_PAGE=[string][bool]$HandoverPageTest
        & $Python -B $Check api --db $Db
        if ($LASTEXITCODE) { throw 'API checks failed.' }
    }
} finally {
    if ($Agent -and !$Agent.HasExited) { $Agent.Kill(); $Agent.WaitForExit() }
    if ($Web -and !$Web.HasExited) { $Web.Kill(); $Web.WaitForExit() }
    if ($Backend -and !$Backend.HasExited) { $Backend.Kill(); $Backend.WaitForExit() }
    if ($Cache -and !$Cache.HasExited) {
        & (Join-Path (Split-Path $Redis) 'redis-cli.exe') -p 36421 shutdown nosave
        [void]$Cache.WaitForExit(5000)
    }
    if ($Mysql -and !$Mysql.HasExited) {
        & mysqladmin --host=127.0.0.1 -P33421 -uroot shutdown
        [void]$Mysql.WaitForExit(10000)
    }
}
