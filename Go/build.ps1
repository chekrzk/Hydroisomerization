param([string]$Toolchain = 'C:\msys64\ucrt64\bin', [switch]$Generate, [switch]$Package)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:Path = "$Toolchain;$env:Path"
$build = Join-Path $root 'build\fortran-release'
$dist = Join-Path $root 'build\Hydroiso'
$engine = Join-Path $dist 'engine'
function Assert-HydroBuild {
    if ($LASTEXITCODE -ne 0) { throw "Build step failed ($LASTEXITCODE)" }
}
Push-Location $PSScriptRoot
try {
    cmake -S $root -B $build -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_PREFIX_PATH=$(Split-Path -Parent $Toolchain)"
    Assert-HydroBuild
    cmake --build $build
    Assert-HydroBuild
    ctest --test-dir $build --output-on-failure
    Assert-HydroBuild
    if ($Generate) {
        go run github.com/a-h/templ/cmd/templ@v0.3.1118 generate
        Assert-HydroBuild
    }
    New-Item -ItemType Directory -Force -Path $engine | Out-Null
    $module = go list -m
    Assert-HydroBuild
    go build -trimpath -ldflags "-X $module/internal/config.defaultMode=desktop" -o "$dist\Hydroiso.exe" ./cmd/api
    Assert-HydroBuild
    Copy-Item -LiteralPath "$build\hydroiso_v1.exe" -Destination $engine
    Copy-Item -LiteralPath "$root\config.yaml" -Destination $dist
    Copy-Item -LiteralPath 'README.md' -Destination $dist
    Copy-Item -LiteralPath 'internal\transport\http\static\LICENSE' -Destination "$dist\Plotly-LICENSE.txt"
    # Bundle transitive UCRT64 dependencies, never copy Windows system DLLs.
    $pending = [System.Collections.Generic.Queue[string]]::new()
    $pending.Enqueue('..\build\Hydroiso\engine\hydroiso_v1.exe')
    $seen = @{}
    while ($pending.Count -gt 0) {
        $path = $pending.Dequeue()
        $imports = & "$Toolchain\objdump.exe" -p $path
        Assert-HydroBuild
        foreach ($line in $imports) {
            if ($line -notmatch 'DLL Name:\s*([\w.+-]+\.dll)') { continue }
            $name = $Matches[1]
            $source = Join-Path $Toolchain $name
            if ($seen[$name] -or !(Test-Path -LiteralPath $source)) { continue }
            $seen[$name]=$true
            Copy-Item -LiteralPath $source -Destination $engine
            $pending.Enqueue($source)
        }
    }
    foreach ($library in 'sundials','libgcc','libgfortran','libquadmath','libwinpthread') {
        $licenseDir = Join-Path (Split-Path -Parent $Toolchain) "share\licenses\$library"
        if (Test-Path -LiteralPath $licenseDir) {
            New-Item -ItemType Directory -Force -Path "$dist\licenses" | Out-Null
            Copy-Item -LiteralPath $licenseDir -Destination "$dist\licenses" -Recurse -Force
        }
    }
    $release = & "$dist\Hydroiso.exe" --version
    Assert-HydroBuild
    Write-Output $release
    if ($Package) {
        if ($release -notmatch '^Hydroiso (\d+\.\d+\.\d+)$') { throw 'Invalid version' }
        $version = $Matches[1]
        $arch = go env GOARCH
        Assert-HydroBuild
        $zip = Join-Path $root "build\Hydroiso-$version-windows-$arch.zip"
        # Include only distribution files. Avoid including local settings, logs or test runs.
        $files = @('Hydroiso.exe','config.yaml','README.md','Plotly-LICENSE.txt','engine','licenses')
        $paths = foreach ($file in $files) { Join-Path $dist $file }
        Compress-Archive -LiteralPath $paths -DestinationPath $zip -Force
        Write-Output $zip
    }
    Write-Output "$dist\Hydroiso.exe"
} finally { Pop-Location }
