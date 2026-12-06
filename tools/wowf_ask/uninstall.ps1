# WowAsk / WowAskSlot* junction 제거. 옛 이름의 연결(WowfAsk, WowfAskSlot*)과 남아 있는 데이터 폴더 연결(WowfAskData)이 있으면 그것도 지운다. repo 원본은 지우지 않는다(`cmd /c rmdir` 로 연결만 제거).
param([string]$GameRoot = $(if ($env:WOWF_GAME_ROOT) { $env:WOWF_GAME_ROOT } else { 'C:\World of Warcraft\_forever_' }))
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$addons = Join-Path $GameRoot 'Interface\AddOns'
if (Get-Process -Name 'Wow' -ErrorAction SilentlyContinue) { throw 'Wow.exe 가 실행 중입니다. 종료 후 제거하세요.' }
$names = @('WowAsk', 'WowfAsk', 'WowfAskData') + (1..256 | ForEach-Object { 'WowAskSlot{0:D3}' -f $_; 'WowfAskSlot{0:D3}' -f $_ })
$removed = 0
foreach ($name in $names) {
  $link = Join-Path $addons $name
  $item = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue   # 대상이 없는 연결도 찾는다(Test-Path 는 놓친다)
  if (-not $item) { continue }
  if ($item.LinkType -ne 'Junction') { Write-Warning "junction 이 아니라 건너뜀: $link"; continue }
  $t = @($item.Target)[0]
  if (-not $t.StartsWith($repo, [System.StringComparison]::OrdinalIgnoreCase)) { Write-Warning "repo 밖을 가리켜 건너뜀: $link -> $t"; continue }
  cmd /c rmdir "`"$link`"" | Out-Null
  $removed++
}
Write-Host "제거: $removed 개"
