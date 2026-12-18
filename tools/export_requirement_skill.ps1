[CmdletBinding()]
param(
  [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Stop"
$repo = [IO.Path]::GetFullPath($RepoRoot)
$source = Join-Path $repo "skills\requirement-to-rules-v2"
if (-not (Test-Path -LiteralPath $source -PathType Container)) {
  throw "Skill source directory not found: $source"
}

$skillName = "requirement-refiner"
$previousChineseName = -join ([char[]](0x9700, 0x6C42, 0x62C6, 0x89E3, 0x5206, 0x6790))
$distRoot = [IO.Path]::GetFullPath((Join-Path $repo "dist"))
$destination = [IO.Path]::GetFullPath((Join-Path $distRoot $skillName))
$legacyDestination = [IO.Path]::GetFullPath(
  (Join-Path $distRoot "requirement-to-rules-v2")
)
$previousMixedDestination = [IO.Path]::GetFullPath(
  (Join-Path $distRoot "Requirement-Refiner")
)
$previousChineseDestination = [IO.Path]::GetFullPath(
  (Join-Path $distRoot $previousChineseName)
)
$legacyArchive = [IO.Path]::GetFullPath(
  (Join-Path $distRoot "requirement-to-rules-v2.zip")
)

if (-not $destination.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $destination"
}
if (-not $legacyArchive.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $legacyArchive"
}
if (-not $legacyDestination.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $legacyDestination"
}
if (-not $previousChineseDestination.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $previousChineseDestination"
}
if (-not $previousMixedDestination.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $previousMixedDestination"
}

$excludedDirectories = @(
  "__pycache__",
  ".git",
  ".github",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
  ".venv",
  "build",
  "dist",
  "tests"
)
$excludedFiles = @("pytest.ini")

if (Test-Path -LiteralPath $destination) {
  Remove-Item -LiteralPath $destination -Recurse -Force
}
if (Test-Path -LiteralPath $legacyDestination) {
  Remove-Item -LiteralPath $legacyDestination -Recurse -Force
}
if (Test-Path -LiteralPath $previousChineseDestination) {
  Remove-Item -LiteralPath $previousChineseDestination -Recurse -Force
}
if (
  $previousMixedDestination.ToLowerInvariant() -ne $destination.ToLowerInvariant() -and
  (Test-Path -LiteralPath $previousMixedDestination)
) {
  Remove-Item -LiteralPath $previousMixedDestination -Recurse -Force
}
if (Test-Path -LiteralPath $legacyArchive) {
  Remove-Item -LiteralPath $legacyArchive -Force
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null

function Copy-CleanTree {
  param(
    [string]$Source,
    [string]$Destination
  )

  foreach ($item in Get-ChildItem -LiteralPath $Source -Force) {
    if ($item.Name.StartsWith(".")) {
      continue
    }
    if ($item.PSIsContainer -and $item.Name -in $excludedDirectories) {
      continue
    }
    if (-not $item.PSIsContainer -and $item.Name -in $excludedFiles) {
      continue
    }

    $target = Join-Path $Destination $item.Name
    if ($item.PSIsContainer) {
      New-Item -ItemType Directory -Path $target -Force | Out-Null
      Copy-CleanTree -Source $item.FullName -Destination $target
    } else {
      Copy-Item -LiteralPath $item.FullName -Destination $target
    }
  }
}

Copy-CleanTree -Source $source -Destination $destination
Write-Host "Clean Skill package: $destination"
