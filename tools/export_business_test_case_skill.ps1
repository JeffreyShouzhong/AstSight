[CmdletBinding()]
param(
  [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Stop"
$repo = [IO.Path]::GetFullPath($RepoRoot)
$source = Join-Path $repo "skills\business-test-case-design"
if (-not (Test-Path -LiteralPath $source -PathType Container)) {
  throw "Skill source directory not found: $source"
}

$skillName = "business-test-case-design"
$distRoot = [IO.Path]::GetFullPath((Join-Path $repo "dist"))
$destination = [IO.Path]::GetFullPath((Join-Path $distRoot $skillName))

if (-not $destination.StartsWith($distRoot + [IO.Path]::DirectorySeparatorChar)) {
  throw "Refusing to write outside dist: $destination"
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
