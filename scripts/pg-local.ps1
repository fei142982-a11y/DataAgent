param(
    [ValidateSet("init", "start", "stop", "status", "psql")]
    [string]$Action = "start",
    [string]$PgRoot = "E:\Projects\_tools\pgsql",
    [string]$DataDir = "E:\Projects\_tools\pgdata",
    [int]$Port = 5432
)

$ErrorActionPreference = "Stop"
$binDir = Join-Path $PgRoot "bin"
$initdb = Join-Path $binDir "initdb.exe"
$pgCtl = Join-Path $binDir "pg_ctl.exe"
$psql = Join-Path $binDir "psql.exe"
$logFile = Join-Path (Split-Path $DataDir -Parent) "postgres.log"

if (-not (Test-Path $pgCtl)) {
    Write-Error "PostgreSQL binaries not found at $PgRoot"
    exit 1
}

function Initialize-Cluster {
    if (-not (Test-Path (Join-Path $DataDir "PG_VERSION"))) {
        New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
        $pwFile = Join-Path $env:TEMP "pg_super_pw.txt"
        [System.IO.File]::WriteAllText($pwFile, "postgres", (New-Object System.Text.UTF8Encoding($false)))
        try {
            & $initdb -D $DataDir -U postgres --pwfile=$pwFile -E UTF8 --locale=C --auth=scram-sha-256
            if ($LASTEXITCODE -ne 0) { throw "initdb failed with code $LASTEXITCODE" }
        } finally {
            Remove-Item $pwFile -Force -ErrorAction SilentlyContinue
        }
        # Bind strictly to localhost and chosen port
        Add-Content -Path (Join-Path $DataDir "postgresql.conf") -Value "`nlisten_addresses = '127.0.0.1'`nport = $Port`n"
    }
}

function Ensure-Database {
    $root = Split-Path -Parent $PSScriptRoot
    $venvPy = Join-Path $root "backend\.venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        & $venvPy -c "import psycopg; conn=psycopg.connect('postgresql://postgres:postgres@127.0.0.1:$Port/postgres', autocommit=True); cur=conn.cursor(); cur.execute(\"SELECT 1 FROM pg_database WHERE datname='dataagent'\"); cur.fetchone() or cur.execute(\"CREATE DATABASE dataagent ENCODING 'UTF8'\"); conn.close()"
        if ($LASTEXITCODE -ne 0) { throw "Ensure database dataagent failed" }
    } elseif (Test-Path $psql) {
        $env:PGPASSWORD = "postgres"
        $exists = & $psql -h 127.0.0.1 -p $Port -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='dataagent';"
        if ($exists.Trim() -ne "1") {
            & $psql -h 127.0.0.1 -p $Port -U postgres -d postgres -c "CREATE DATABASE dataagent ENCODING 'UTF8';"
        }
    }
}

function Clear-StalePid {
    $pidFile = Join-Path $DataDir "postmaster.pid"
    if (Test-Path $pidFile) {
        $firstLine = Get-Content $pidFile -TotalCount 1 -ErrorAction SilentlyContinue
        if ($firstLine -match '^\d+$') {
            $proc = Get-Process -Id ([int]$firstLine) -ErrorAction SilentlyContinue
            if (-not $proc) {
                Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

switch ($Action) {
    "init" {
        Initialize-Cluster
        Clear-StalePid
        & $pgCtl -D $DataDir status 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            & $pgCtl -D $DataDir -l $logFile -o "-p $Port" start
        }
        Ensure-Database
        Write-Output "PostgreSQL initialized and running on 127.0.0.1:$Port (db=dataagent)"
    }
    "start" {
        Initialize-Cluster
        Clear-StalePid
        & $pgCtl -D $DataDir status 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            & $pgCtl -D $DataDir -l $logFile -o "-p $Port" start
        } else {
            Write-Output "PostgreSQL already running."
        }
        Ensure-Database
    }
    "stop" {
        if (Test-Path (Join-Path $DataDir "postmaster.pid")) {
            & $pgCtl -D $DataDir stop -m fast
        } else {
            Write-Output "PostgreSQL is not running."
        }
    }
    "status" {
        & $pgCtl -D $DataDir status
    }
    "psql" {
        $env:PGPASSWORD = "postgres"
        & $psql -h 127.0.0.1 -p $Port -U postgres -d dataagent
    }
}
