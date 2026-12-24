package statemachine

import (
	"testing"

	"github.com/PhongFeng/Smitharness/server/internal/domain"
)

func TestTaskTransitions(t *testing.T) {
	cases := []struct {
		from  domain.TaskStatus
		to    domain.TaskStatus
		valid bool
	}{
		{domain.TaskPending, domain.TaskQueued, true},
		{domain.TaskPending, domain.TaskRunning, false},
		{domain.TaskQueued, domain.TaskClaimed, true},
		{domain.TaskClaimed, domain.TaskRunning, true},
		{domain.TaskClaimed, domain.TaskQueued, true},
		{domain.TaskRunning, domain.TaskVerifying, true},
		{domain.TaskVerifying, domain.TaskMerged, true},
		{domain.TaskVerifying, domain.TaskFailed, true},
		{domain.TaskFailed, domain.TaskQueued, true},
		{domain.TaskMerged, domain.TaskRunning, false},
		{domain.TaskMerged, domain.TaskQueued, false},
		{domain.TaskSucceeded, domain.TaskFailed, false},
		{domain.TaskBlocked, domain.TaskQueued, true},
		{domain.TaskCancelled, domain.TaskQueued, true},
	}
	for _, tc := range cases {
		got := CanTransitionTask(tc.from, tc.to)
		if got != tc.valid {
			t.Errorf("CanTransitionTask(%s -> %s) = %v, want %v", tc.from, tc.to, got, tc.valid)
		}
		err := ValidateTaskTransition(tc.from, tc.to)
		if (err == nil) != tc.valid {
			t.Errorf("ValidateTaskTransition(%s -> %s) err = %v, want valid=%v", tc.from, tc.to, err, tc.valid)
		}
	}
}

func TestMilestoneTransitions(t *testing.T) {
	cases := []struct {
		from  domain.MilestoneStatus
		to    domain.MilestoneStatus
		valid bool
	}{
		{domain.MilestoneDraft, domain.MilestonePlanning, true},
		{domain.MilestonePlanning, domain.MilestoneAwaitingApproval, true},
		{domain.MilestoneAwaitingApproval, domain.MilestoneActive, true},
		{domain.MilestoneActive, domain.MilestoneVerifying, true},
		{domain.MilestoneVerifying, domain.MilestoneReadyForReview, true},
		{domain.MilestoneReadyForReview, domain.MilestoneCompleted, true},
		{domain.MilestoneCompleted, domain.MilestoneActive, false},
		{domain.MilestoneArchived, domain.MilestoneActive, false},
		{domain.MilestoneDraft, domain.MilestoneCompleted, false},
	}
	for _, tc := range cases {
		if got := CanTransitionMilestone(tc.from, tc.to); got != tc.valid {
			t.Errorf("CanTransitionMilestone(%s -> %s) = %v, want %v", tc.from, tc.to, got, tc.valid)
		}
	}
}
