package domain

import (
	"reflect"
	"testing"
)

func TestValidAgentID(t *testing.T) {
	valid := []AgentID{AgentCodex, AgentQoderCN, AgentAntigravity, AgentClaudeCode}
	for _, id := range valid {
		if !ValidAgentID(id) {
			t.Fatalf("expected %q to be valid", id)
		}
	}
	for _, bad := range []AgentID{"", "unknown", "claude", "agy"} {
		if ValidAgentID(bad) {
			t.Fatalf("expected %q to be invalid", bad)
		}
	}
}

func TestEngineIDAndDisciplines(t *testing.T) {
	for _, e := range []EngineID{EngineGodot, EngineSmitharness, EngineUnreal} {
		if !ValidEngineID(e) {
			t.Fatalf("expected engine %q to be valid", e)
		}
	}
	if ValidEngineID("unity") {
		t.Fatalf("unity should not be enabled")
	}
	if NormalizeEngineID("") != EngineGodot {
		t.Fatalf("empty engine should normalize to godot")
	}
	if NormalizeEngineID("smitharness") != EngineSmitharness {
		t.Fatalf("smitharness should normalize to smitharness")
	}
	if !ValidDiscipline(DisciplineEngineDev) || !ValidDiscipline(DisciplineGodotDev) {
		t.Fatalf("both engine_dev and legacy godot_dev must be valid")
	}
	if !TaskRequiresEngine(TaskBootstrap, DisciplineTech) || !TaskRequiresEngine(TaskVerify, DisciplineQA) {
		t.Fatalf("bootstrap and verify must require engine capability")
	}
	if TaskRequiresEngine(TaskPlan, DisciplineProduct) || TaskRequiresEngine(TaskExecute, DisciplineAudio) {
		t.Fatalf("plan and audio execute should not require engine binary")
	}
}

func TestNodeSupportsEngineAndLegacyFallback(t *testing.T) {
	empty := NodeCapabilities{}
	if NodeSupportsEngine(empty, EngineGodot) || len(SupportedEngines(empty)) != 0 || len(SupportedEnginePlatforms(empty)) != 0 {
		t.Fatalf("uninitialized node with empty capabilities must not claim engine tasks")
	}

	legacy := NodeCapabilities{GodotVersion: "4.8.0"}
	if !NodeSupportsEngine(legacy, EngineGodot) {
		t.Fatalf("legacy node should support godot")
	}
	if NodeSupportsEngine(legacy, EngineSmitharness) {
		t.Fatalf("legacy node without engines map must not claim smitharness tasks")
	}
	if !reflect.DeepEqual(SupportedEngines(legacy), []string{"godot"}) {
		t.Fatalf("unexpected legacy supported engines: %v", SupportedEngines(legacy))
	}

	multi := NodeCapabilities{
		Engines: map[string]EngineCapability{
			"godot":       {Available: true, Version: "4.8.0"},
			"smitharness": {Available: true, Version: "0.1.0"},
			"unreal":      {Available: false},
		},
	}
	if !NodeSupportsEngine(multi, EngineGodot) || !NodeSupportsEngine(multi, EngineSmitharness) {
		t.Fatalf("multi node should support godot and smitharness")
	}
	if NodeSupportsEngine(multi, EngineUnreal) {
		t.Fatalf("multi node with unreal available=false must not claim unreal")
	}
	if !reflect.DeepEqual(SupportedEngines(multi), []string{"godot", "smitharness"}) {
		t.Fatalf("unexpected supported engines: %v", SupportedEngines(multi))
	}

	ueWin := NodeCapabilities{
		Engines: map[string]EngineCapability{
			"unreal": {Available: true, Version: "UE_5.9", Platforms: []string{"win64", "android"}, MCPReady: true},
		},
	}
	if !NodeSupportsEnginePlatform(ueWin, EngineUnreal, "win64") {
		t.Fatalf("expected UE Win64 node to support win64")
	}
	if NodeSupportsEnginePlatform(ueWin, EngineUnreal, "macos") {
		t.Fatalf("UE Win64 node must not claim macos packaging tasks")
	}
}
