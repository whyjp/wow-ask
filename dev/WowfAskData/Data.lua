-- WowfAskData 로더(정적, 커밋 대상). 데이터 파일(Data_*.lua)이 채운 애드온 표 T 를 전역 WowfAskData 에 합친다.
-- 데이터 파일은 리터럴 표 하나씩만 담는다. 필드 순서는 docs/14-local-db.md 참고.
local _, T = ...
local D = WowfAskData or { q = {}, n = {}, o = {}, i = {}, s = {}, parts = {} }
D.s = D.s or {}
WowfAskData = D
for name, part in pairs(T) do
  local kind = type(part) == "table" and string.match(name, "^([qnois])%d+$")
  if kind then
    local dst = D[kind]
    for id, row in pairs(part) do dst[id] = row end
    T[name] = nil
  end
end
if T.meta then D.parts[#D.parts + 1] = T.meta; D.meta = D.meta or T.meta end
