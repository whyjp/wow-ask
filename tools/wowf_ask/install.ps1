# 체크아웃의 애드온을 AddOns 에 연결한다(junction, 파일 복사 없음. -Mode copy 는 복사). GodJohnson* 은 건드리지 않는다.
# 기본은 dev 변형: WowAsk-dev 와 WowAskDevSlot001~256 (서비스 WowAskService-dev, 프레임 WFD). 정식 이름 WowAsk 로 연결하려면 -Variant prod.
# 실제 일은 tools/addon_deploy.py 가 한다(docs/36c 14.4). 같은 이름의 다른 것이 있으면 덮어쓰지 않고 멈춘다.
# 사용: powershell -ExecutionPolicy Bypass -File tools\wowf_ask\install.ps1 [-GameRoot <경로>] [-Variant dev|prod] [-Mode link|copy] [-WhatIf]
param(
  [string]$GameRoot = $(if ($env:WOWF_GAME_ROOT) { $env:WOWF_GAME_ROOT } else { 'C:\World of Warcraft\_forever_' }),
  [ValidateSet('dev', 'prod')][string]$Variant = 'dev',
  [ValidateSet('link', 'copy')][string]$Mode = 'link',
  [switch]$WhatIf
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$addons = Join-Path $GameRoot 'Interface\AddOns'
if (-not (Test-Path $addons)) { throw "AddOns 폴더가 없습니다: $addons" }
if (Get-Process -Name 'Wow' -ErrorAction SilentlyContinue) { throw 'Wow.exe 가 실행 중입니다. 새 애드온 폴더는 클라이언트 종료 상태에서만 설치합니다.' }
$names = if ($Variant -eq 'dev') { 'WowAsk-dev, WowAskDevSlot001~256(원본 dev\WowAskDevSlots)' } else { 'WowAsk, WowAskSlot001~256(원본 dev\WowAskSlots)' }
if ($Variant -eq 'dev') {   # AddOns 에 정식 이름 항목이 있으면 정식·dev 애드온이 함께 로드된다(막지는 않는다). 이 저장소의 연결인지 CurseForge 설치인지는 구분하지 않는다
  $old = 'WowAsk', 'WowAskSlot001' | Where-Object { Get-Item -LiteralPath (Join-Path $addons $_) -Force -ErrorAction SilentlyContinue }
  if ($old) { Write-Warning "AddOns 에 정식 이름 항목이 있습니다($($old -join ', ')). 정식·dev 애드온이 함께 로드됩니다. 이 저장소가 만든 연결이면 tools\wowf_ask\uninstall.ps1 로 먼저 제거하고, CurseForge 로 설치한 정식 애드온이면 의도한 것인지 확인만 하세요." }
}
if ($WhatIf) { Write-Host "[WhatIf] $addons 에 $Variant 변형 연결($Mode): $names"; return }
& python -X utf8 (Join-Path $repo 'tools\addon_deploy.py') --variant $Variant --addons $addons --mode $Mode
if ($LASTEXITCODE -ne 0) { throw "addon_deploy 실패(종료 코드 $LASTEXITCODE)" }
$svc = if ($Variant -eq 'dev') { 'python -X utf8 -m wask serve' } else { 'python -X utf8 -m wask serve --variant prod' }
Write-Host "서비스(tools\wowf_ask 폴더에서): $svc"
