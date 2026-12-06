# 이 저장소가 AddOns 에 놓은 것만 제거한다: WowAsk-dev(배포 폴더), WowAsk(정식 연결), WowAskDevSlot*·WowAskSlot*, 옛 이름(WowfAsk, WowfAskSlot*, WowfAskData).
# junction 은 대상이 이 저장소의 dev\ 또는 data\ 안일 때만 `cmd /c rmdir` 로 연결만 지운다(접두만 같은 형제 폴더는 아니다). 배포 폴더는 표시 파일(.wowask-deploy.json)의
# 소스가 그 안일 때만 안의 연결을 연결만 지운 뒤 폴더를 지운다. repo 원본은 지우지 않는다.
param([string]$GameRoot = $(if ($env:WOWF_GAME_ROOT) { $env:WOWF_GAME_ROOT } else { 'C:\World of Warcraft\_forever_' }))
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$addons = Join-Path $GameRoot 'Interface\AddOns'
if (Get-Process -Name 'Wow' -ErrorAction SilentlyContinue) { throw 'Wow.exe 가 실행 중입니다. 종료 후 제거하세요.' }
$names = @('WowAsk', 'WowAsk-dev', 'WowfAsk', 'WowfAskData') + (1..256 | ForEach-Object { 'WowAskSlot{0:D3}' -f $_; 'WowAskDevSlot{0:D3}' -f $_; 'WowfAskSlot{0:D3}' -f $_ })
$roots = @((Join-Path $repo 'dev').TrimEnd('\'), (Join-Path $repo 'data').TrimEnd('\'))
function Test-InRepo([string]$p) {
  $p = $p.TrimEnd('\')
  foreach ($r in $roots) {
    if ($p -ieq $r -or $p.StartsWith($r + '\', [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
  }
  return $false
}
$removed = 0
foreach ($name in $names) {
  $link = Join-Path $addons $name
  $item = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue   # 대상이 없는 연결도 찾는다(Test-Path 는 놓친다)
  if (-not $item) { continue }
  if ($item.LinkType -eq 'Junction') {
    $t = @($item.Target)[0]
    if (-not (Test-InRepo $t)) { Write-Warning "repo 밖을 가리켜 건너뜀: $link -> $t"; continue }
    cmd /c rmdir "`"$link`"" | Out-Null
    $removed++
    continue
  }
  # 배포 폴더(tools/addon_deploy.py 가 만든 것): 표시 파일의 소스가 이 저장소일 때만
  $mark = Join-Path $link '.wowask-deploy.json'
  $src = $null
  if ($item.PSIsContainer -and (Test-Path -LiteralPath $mark)) { try { $src = (Get-Content -LiteralPath $mark -Raw -Encoding UTF8 | ConvertFrom-Json).source } catch { $src = $null } }
  if (-not $src -or -not (Test-InRepo ([string]$src))) { Write-Warning "junction 도 이 저장소의 배포 폴더도 아니라 건너뜀: $link"; continue }
  foreach ($child in Get-ChildItem -LiteralPath $link -Force) {
    if ($child.LinkType) {   # 링크는 링크만 지운다(대상은 그대로)
      if ($child.PSIsContainer) { cmd /c rmdir "`"$($child.FullName)`"" | Out-Null } else { Remove-Item -LiteralPath $child.FullName -Force }
    } else { Remove-Item -LiteralPath $child.FullName -Recurse -Force }
  }
  Remove-Item -LiteralPath $link -Force
  $removed++
}
Write-Host "제거: $removed 개"
