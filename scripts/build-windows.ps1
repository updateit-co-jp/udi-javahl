# Build JavaHL on a windows-2022 runner (Visual Studio 2022, pinned vcpkg checkout).
# Usage: build-windows.ps1 -Src <dir> -Stage <dir> -Version <x.y.z>
# Result: <Stage>\svn-javahl.jar, <Stage>\native\{libsvnjavahl-1.dll, libsvn_*-1.dll, dependency DLLs}
param(
    [Parameter(Mandatory)][string]$Src,
    [Parameter(Mandatory)][string]$Stage,
    [Parameter(Mandatory)][ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')][string]$Version
)
$ErrorActionPreference = 'Stop'
$Src = (Resolve-Path $Src).Path
New-Item -ItemType Directory -Force $Stage | Out-Null
$Stage = (Resolve-Path $Stage).Path
$native = Join-Path $Stage 'native'; New-Item -ItemType Directory -Force $native | Out-Null
# The existing CI entry point supplies only source/stage/version. Checkout the
# reviewed vcpkg revision here so generation has no dependency on the runner's
# mutable registry or preinstalled ports. No GitHub write permission is used.
$vcpkgPin = 'c424a39c3297a88fd83c6c797fcc3be932afed2a'
$vcpkg = Join-Path $Stage 'vcpkg-source'
if (Test-Path $vcpkg) { throw 'vcpkg checkout and install must start empty' }
git init --quiet $vcpkg
if ($LASTEXITCODE) { throw 'vcpkg git init failed' }
git -C $vcpkg fetch --quiet --no-tags --depth 1 https://github.com/microsoft/vcpkg.git $vcpkgPin
if ($LASTEXITCODE) { throw 'vcpkg fetch failed' }
git -C $vcpkg checkout --quiet --detach FETCH_HEAD
if ($LASTEXITCODE) { throw 'vcpkg checkout failed' }
$vcpkgCommit = git -C $vcpkg rev-parse HEAD
if ($LASTEXITCODE -or $vcpkgCommit -cne $vcpkgPin) { throw 'vcpkg commit mismatch' }
Set-Content -Path (Join-Path $Stage 'vcpkg-commit.txt') -Encoding ascii -Value $vcpkgCommit
& "$vcpkg\bootstrap-vcpkg.bat" -disableMetrics
if ($LASTEXITCODE) { throw 'vcpkg bootstrap failed' }
$env:VCPKG_INSTALLATION_ROOT = $vcpkg
$env:VCPKG_ROOT = $vcpkg
$env:VCPKG_BINARY_SOURCES = 'clear'
$env:VCPKG_DISABLE_METRICS = '1'
$triplet = 'x64-windows'
# Dynamic deps; no Berkeley DB / Windows credential extras beyond what Subversion enables by default.
& "$vcpkg\vcpkg.exe" install --triplet $triplet apr apr-util expat zlib sqlite3 openssl serf
if ($LASTEXITCODE) { throw 'vcpkg install failed' }
$tool = "$vcpkg\scripts\buildsystems\vcpkg.cmake"
$prefix = "$vcpkg\installed\$triplet"
Write-Host "vcpkg prefix: $prefix"
Get-ChildItem -Recurse $prefix -Include apr.h, *apr-1*.lib, *apr-1*.dll | ForEach-Object { Write-Host $_.FullName }

# 1. libsvn_* via Subversion's own CMake build.
$out = Join-Path $Stage 'svn-out'
cmake -S $Src -B $out -A x64 "-DCMAKE_TOOLCHAIN_FILE=$tool" -DVCPKG_TARGET_TRIPLET=$triplet "-DCMAKE_PREFIX_PATH=$prefix" `
    -DBUILD_SHARED_LIBS=ON -DSVN_ENABLE_TESTS=OFF -DSVN_ENABLE_SVNXX=OFF -DSVN_ENABLE_AUTH_KWALLET=OFF
if ($LASTEXITCODE) { throw 'svn cmake configure failed' }
cmake --build $out --config Release --parallel
if ($LASTEXITCODE) { throw 'svn cmake build failed' }

# 2. Java API classes, JNI headers, jar.
$jsrc = Join-Path $Src 'subversion\bindings\javahl\src'
$classes = Join-Path $Stage 'classes'; $hdr = Join-Path $Src 'subversion\bindings\javahl\include'  # native/*.cpp include ../include/*.h
New-Item -ItemType Directory -Force $classes, $hdr | Out-Null
$files = Get-ChildItem -Recurse -Filter *.java $jsrc | ForEach-Object FullName
javac --release 21 -encoding UTF-8 -h $hdr -d $classes $files
if ($LASTEXITCODE) { throw 'javac failed' }
$manifest = Join-Path $Stage 'javahl-manifest.mf'
@"
Manifest-Version: 1.0
Bundle-ManifestVersion: 2
Bundle-SymbolicName: org.apache.subversion.javahl
Bundle-Version: $Version

"@ | Set-Content -Path $manifest -Encoding ascii
jar --create --file (Join-Path $Stage 'svn-javahl.jar') --manifest $manifest -C $classes .
if ($LASTEXITCODE) { throw 'jar failed' }

# 3. JNI DLL.
$jni = Join-Path $Stage 'jni-out'
cmake -S (Join-Path $PSScriptRoot '..\windows\jni') -B $jni -A x64 "-DCMAKE_TOOLCHAIN_FILE=$tool" `
    -DVCPKG_TARGET_TRIPLET=$triplet "-DCMAKE_PREFIX_PATH=$prefix" "-DSVN_SRC=$Src" "-DSVN_OUT=$out" "-DJNI_HEADERS_DIR=$hdr"
if ($LASTEXITCODE) { throw 'jni cmake configure failed' }
cmake --build $jni --config Release
if ($LASTEXITCODE) { throw 'jni build failed' }

# 4. Collect DLLs. Never copy the VC++ runtime or anything from System32 (see PROVENANCE).
Get-ChildItem -Recurse $out, $jni -Filter *.dll | Where-Object { $_.Name -match '^(libsvn|svn)' } |
    ForEach-Object { Copy-Item $_.FullName $native -Force }
$vbin = "$vcpkg\installed\$triplet\bin"
# Check the file ownership and collect the port copyright files before copying.
python "$PSScriptRoot\windows_notices.py" "$vcpkg\installed" $Stage
if ($LASTEXITCODE) { throw 'vcpkg dependency inventory failed' }
Get-ChildItem $vbin -Filter *.dll | ForEach-Object {
    if (Test-Path (Join-Path $native $_.Name)) { throw "duplicate staged DLL: $($_.Name)" }
    Copy-Item $_.FullName $native
}
if (-not (Test-Path (Join-Path $native 'libsvnjavahl-1.dll'))) { throw 'libsvnjavahl-1.dll missing' }
Get-ChildItem $native | Format-Table Name, Length
