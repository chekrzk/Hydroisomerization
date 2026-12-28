param([string]$Toolchain = 'C:\msys64\ucrt64\bin')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$oldPath = $env:Path
$oldThreads = $env:OMP_NUM_THREADS
$b = 'benchmarks/profile'
function Assert-ProfileStep {
    if ($LASTEXITCODE -ne 0) {throw "Profiling failed ($LASTEXITCODE)"}
}
Push-Location $root
try {
    $env:Path = "$Toolchain;$env:Path"
    $env:OMP_NUM_THREADS = '4'
    python "$b/instrument.py"
    Assert-ProfileStep
    python "$b/instrument.py" --row
    Assert-ProfileStep
    foreach ($mode in 'hpc-OFF','prof-OFF','prof-ON','prof-row') {
        $src = 'build/prof-src'
        if ($mode -eq 'hpc-OFF') { $src = '.' }
        if ($mode -eq 'prof-row') { $src = 'build/prof-row-src' }
        $omp = if ($mode -eq 'prof-ON') {'ON'} else {'OFF'}
        $dir = "build/$mode"
        cmake -S $src -B $dir -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_PREFIX_PATH=$(Split-Path -Parent $Toolchain)" "-DHYDROISO_OPENMP=$omp"
        Assert-ProfileStep
        cmake --build $dir
        Assert-ProfileStep
        ctest --test-dir $dir --output-on-failure
        Assert-ProfileStep
    }
    $out = (New-Item -ItemType Directory -Path "build/profile-$(Get-Date -Format yyyyMMdd-HHmmss)").FullName
    python "$b/measure.py" $out
    Assert-ProfileStep
    $exe="build/$((Get-Item $out).Name)/kernels.exe"
    gfortran -O3 -fcheck=all -Ibuild/hpc-OFF/modules "$b/kernels.f90" build/hpc-OFF/libhydroiso_core.a -o $exe
    if ($LASTEXITCODE) {throw 'kernel build'}
    $exe = (Resolve-Path $exe).Path
    $config = "../../../benchmarks/openmp/V2.1.nml"
    $bin = (Resolve-Path build/hpc-OFF/hydroiso_v1.exe).Path
    $probe = New-Item -ItemType Directory -Force -Path "$out/probe"
    Push-Location $probe
    try {
        'cells,rep,kernel,us,checksum' | Set-Content -Encoding ascii "$out/kernels.csv"
        foreach ($n in 100,600,1600,3200) {
            & $bin simulate --config $config --output . --linear-solver band --output-interval 3600 --radial-cells $n
            if ($LASTEXITCODE) {throw 'kernel input'}
            & $exe $config $n | Add-Content -Encoding ascii "$out/kernels.csv"
            if ($LASTEXITCODE) {throw 'kernel check'}
        }
    } finally {Pop-Location}
    python "$b/summarize.py" $out
    if ($LASTEXITCODE) {throw 'summary'}
    Write-Output $out
} finally {
    $env:Path = $oldPath
    $env:OMP_NUM_THREADS = $oldThreads
    Pop-Location
}
