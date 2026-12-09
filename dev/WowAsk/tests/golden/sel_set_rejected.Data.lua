WowAskSlotData = WowAskSlotData or {}
WowAskSlotData["009"] = {
  status = "sel",
  qid = "AbCd1234-s2",
  t = 1800000000,
  op = "set",
  res = "rejected",
  rev = 17,
  route = "claude.cli",
  routes = { { id = "claude.cli", tier = "light", level = "ok", name = "Claude", ok = true, pct = 42, tiers = { { id = "default", m = "Claude Sonnet 5.5" }, { id = "light", m = "Claude Haiku 5.5" }, { id = "medium", m = "Claude Sonnet 5.5" }, { id = "high", m = "Claude Opus 5.5" } } }, { id = "gemini.agy", tier = "default", name = "Gemini", tiers = { { id = "default" }, { id = "light", m = "Gemini Flash" }, { id = "medium" }, { id = "high" } }, why = "notice" }, { id = "codex.cli", tier = "default", level = "danger", lim = true, lr = 1800003600, name = "Codex", ok = true, pct = 100, tiers = { { id = "default", m = "GPT-5.5" }, { id = "light" }, { id = "medium" }, { id = "high", m = "GPT-5.5 Pro" } } } },
  tier = "light",
  usage = { tier = "light", as_of = 1799999880, binding = "5h", level = "ok", model = "Claude Haiku 5.5", pct = 42, provider = "Claude", route = "claude.cli", source = "event", state = "ok", tier_label = "라이트", windows = { { id = "5h", label = "5시간", pct = 42, resets = 1800005400, status = "ok" } } },
  v = 1,
  why = "not_linked",
}
