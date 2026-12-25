package domain

import "testing"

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
