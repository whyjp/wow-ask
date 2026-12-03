# WowfAsk 와 슬롯 256개를 AddOns 에 junction 으로 연결한다. 파일 복사 없음. GodJohnson* 은 건드리지 않는다.
# 사용: powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1 [-GameRoot <경로>] [-WhatIf]
param(
  [string]$GameRoot = 'C:\World of Warcraft\_forever_',
  [switch]$WhatIf
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$addons = Join-Path $GameRoot 'Interface\AddOns'
if (-not (Test-Path $addons)) { throw "AddOns 폴더가 없습니다: $addons" }
if (Get-Process -Name 'Wow' -ErrorAction SilentlyContinue) { throw 'Wow.exe 가 실행 중입니다. 새 애드온 폴더는 클라이언트 종료 상태에서만 설치합니다.' }

$links = @()
$links += ,@('WowfAsk', (Join-Path $repo 'dev\WowfAsk'))
$links += ,@('WowfAskData', (Join-Path $repo 'dev\WowfAskData'))
1..256 | ForEach-Object { $n = '{0:D3}' -f $_; $links += ,@("WowfAskSlot$n", (Join-Path $repo "dev\WowfAskSlots\WowfAskSlot$n")) }

$made = 0
foreach ($l in $links) {
  $name = $l[0]; $target = $l[1]; $link = Join-Path $addons $name
  if (-not (Test-Path $target)) { Write-Warning "원본이 없어 건너뜀: $target"; continue }
  if (Test-Path $link) {
    $item = Get-Item $link -Force
    if ($item.LinkType -eq 'Junction' -and (@($item.Target) -contains $target)) { continue }
    throw "이미 다른 것이 있습니다. 덮어쓰지 않습니다: $link"
  }
  if ($WhatIf) { Write-Host "[WhatIf] junction $link -> $target"; continue }
  New-Item -ItemType Junction -Path $link -Target $target | Out-Null
  $made++
}
Write-Host "연결 완료: 새로 $made 개 (대상 $($links.Count) 개)"
