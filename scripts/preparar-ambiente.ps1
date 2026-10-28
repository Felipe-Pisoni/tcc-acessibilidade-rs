$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path .venv\Scripts\python.exe)) {
    & py -3.14 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Erro ao criar o ambiente Python 3.14" }
}
& .\.venv\Scripts\python.exe -m pip install -r requirements.lock
if ($LASTEXITCODE -ne 0) {
    Write-Host "Instalacao das dependencias falhou; tentando Python 3.13."
    & py -3.13 -m venv --clear .venv
    if ($LASTEXITCODE -ne 0) { throw "Erro ao criar o ambiente Python 3.13" }
    & .\.venv\Scripts\python.exe -m pip install -r requirements.lock
    if ($LASTEXITCODE -ne 0) { throw "Erro ao instalar requirements.lock com Python 3.13" }
}
& .\.venv\Scripts\python.exe -m pip install -e . --no-deps
if ($LASTEXITCODE -ne 0) { throw "Erro ao instalar o pacote local" }
& npm ci
if ($LASTEXITCODE -ne 0) { throw "Erro ao instalar as dependencias Node" }
& .\.venv\Scripts\python.exe -m tcc_a11y ambiente --instalar-chrome
if ($LASTEXITCODE -ne 0) { throw "Erro ao instalar o Chrome" }
& .\.venv\Scripts\python.exe -m tcc_a11y ambiente --conferir
if ($LASTEXITCODE -ne 0) { throw "Erro ao conferir as versoes" }
& .\.venv\Scripts\python.exe -m pytest tests/integracao/test_ambiente.py -m integracao -s
if ($LASTEXITCODE -ne 0) { throw "Erro nos testes de integracao do ambiente" }
