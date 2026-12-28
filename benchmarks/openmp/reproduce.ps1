param([string]$Toolchain = 'C:\msys64\ucrt64\bin')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$oldPath = $env:Path
$oldThreads = $env:OMP_NUM_THREADS
function Assert-BenchmarkSuccess {
    if ($LASTEXITCODE -ne 0) { throw "Benchmark failed ($LASTEXITCODE)" }
}
Push-Location $root
try {
    $env:Path = "$Toolchain;$env:Path"
    $env:OMP_NUM_THREADS = '4'
    foreach ($mode in 'OFF','ON') {
        $dir = "build/hpc-$mode"
        cmake -S . -B $dir -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_PREFIX_PATH=$(Split-Path -Parent $Toolchain)" "-DHYDROISO_OPENMP=$mode"
        Assert-BenchmarkSuccess
        cmake --build $dir
        Assert-BenchmarkSuccess
        ctest --test-dir $dir --output-on-failure
        Assert-BenchmarkSuccess
    }
    $out = New-Item -ItemType Directory -Path "build/openmp-$(Get-Date -Format yyyyMMdd-HHmmss)"
    python "$PSScriptRoot/validate.py"
    Assert-BenchmarkSuccess
    python "$PSScriptRoot/sweep.py" --output "$out/grid.csv"
    Assert-BenchmarkSuccess
    python "$PSScriptRoot/sweep.py" --cells 300 400 500 600 800 1200 1600 --threads 0 4 6 --reps 5 --output "$out/refine.csv"
    Assert-BenchmarkSuccess
    python "$PSScriptRoot/sweep.py" --models V1 --cells 100 400 800 1600 --threads 0 4 6 --reps 3 --output "$out/v1.csv"
    Assert-BenchmarkSuccess
    python "$PSScriptRoot/report.py" "$out"
    Assert-BenchmarkSuccess
    Write-Output $out.FullName
} finally {
    $env:Path = $oldPath
    $env:OMP_NUM_THREADS = $oldThreads
    Pop-Location
}
