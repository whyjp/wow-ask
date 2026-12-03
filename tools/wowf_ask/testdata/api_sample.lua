-- 테스트용 샘플 (실제 Blizzard_APIDocumentationGenerated 문서 모양을 손으로 흉내냄)
local QuestLog =
{
	Name = "QuestLog",
	Type = "System",
	Namespace = "C_QuestLog",
	Environment = "All",

	Functions =
	{
		{
			Name = "AbandonQuest",
			Type = "Function",
		},
		{
			Name = "AddQuestWatch",
			Type = "Function",
			SecretArguments = "AllowedWhenUntainted",

			Arguments =
			{
				{ Name = "questID", Type = "number", Nilable = false },
			},

			Returns =
			{
				{ Name = "wasWatched", Type = "bool", Nilable = false },
			},
		},
		{
			Name = "GetInfo",
			Type = "Function",
			MayReturnNothing = true,
			Documentation = { "Returns info for the quest at the given log index. Second sentence is dropped." },

			Arguments =
			{
				{ Name = "questLogIndex", Type = "luaIndex", Nilable = false },
			},

			Returns =
			{
				{ Name = "info", Type = "QuestInfo", Nilable = true },
			},
		},
		{
			Name = "GetNumQuestLogEntries",
			Type = "Function",

			Returns =
			{
				{ Name = "numShownEntries", Type = "number", Nilable = false },
				{ Name = "numQuests", Type = "number", Nilable = false },
			},
		},
		{
			Name = "GetSecretThing",
			Type = "Function",
			HasRestrictions = true,
			SecretReturns = true,

			Returns =
			{
				{ Name = "value", Type = "number", Nilable = false },
			},
		},
		{
			Name = "IsOnQuest",
			Type = "Function",
			--[[ 긴 주석: { 중괄호 } 와 "따옴표" 가 들어 있어도 무시돼야 한다 ]]
			Arguments =
			{
				{ Name = "questID", Type = "number", Nilable = false, Default = 0 },
			},

			Returns =
			{
				{ Name = "isOnQuest", Type = "bool", Nilable = false },
			},
		},
	},

	Events =
	{
		{
			Name = "QuestLogUpdate",
			Type = "Event",
			LiteralName = "QUEST_LOG_UPDATE",
		},
		{
			Name = "QuestAccepted",
			Type = "Event",
			LiteralName = "QUEST_ACCEPTED",
			Payload =
			{
				{ Name = "questId", Type = "number", Nilable = false },
			},
		},
	},

	Tables =
	{
		{
			Name = "QuestInfo",
			Type = "Structure",
			Fields =
			{
				{ Name = "title", Type = "cstring", Nilable = false },
				{ Name = "questID", Type = "number", Nilable = false },
				{ Name = "level", Type = "number", Nilable = false, Default = -1 },
				{ Name = "frequency", Type = "QuestFrequency", Nilable = true, Default = Enum.QuestFrequency.Default },
			},
		},
		{
			Name = "QuestFrequency",
			Type = "Enumeration",
			NumValues = 3,
			MinValue = 0,
			MaxValue = 0x2,
			Fields =
			{
				{ Name = "Default", Type = "QuestFrequency", EnumValue = 0 },
				{ Name = "Daily", Type = "QuestFrequency", EnumValue = 1 },
			},
		},
	},
};

APIDocumentation:AddDocumentationTable(QuestLog);
