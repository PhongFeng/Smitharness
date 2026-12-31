package statemachine

import (
	"fmt"

	"github.com/PhongFeng/Smitharness/server/internal/domain"
)

var taskTransitions = map[domain.TaskStatus]map[domain.TaskStatus]bool{
	domain.TaskPending: {
		domain.TaskQueued:    true,
		domain.TaskCancelled: true,
	},
	domain.TaskQueued: {
		domain.TaskClaimed:   true,
		domain.TaskRunning:   true, // atomic ClaimNextTask transition
		domain.TaskCancelled: true,
	},
	domain.TaskClaimed: {
		domain.TaskRunning:   true,
		domain.TaskQueued:    true, // lease expired or requeued
		domain.TaskFailed:    true,
		domain.TaskCancelled: true,
	},
	domain.TaskRunning: {
		domain.TaskVerifying: true,
		domain.TaskSucceeded: true,
		domain.TaskMerged:    true,
		domain.TaskFailed:    true,
		domain.TaskBlocked:   true,
		domain.TaskQueued:    true, // lease expired -> automatic retry
		domain.TaskCancelled: true,
	},
	domain.TaskVerifying: {
		domain.TaskMerged:    true,
		domain.TaskSucceeded: true,
		domain.TaskFailed:    true,
		domain.TaskBlocked:   true,
		domain.TaskCancelled: true,
	},
	domain.TaskFailed: {
		domain.TaskQueued:    true, // retry
		domain.TaskBlocked:   true,
		domain.TaskCancelled: true,
	},
	domain.TaskBlocked: {
		domain.TaskQueued:    true, // unblocked by producer
		domain.TaskCancelled: true,
	},
	domain.TaskCancelled: {
		domain.TaskQueued: true, // manual rerun
	},
	domain.TaskMerged:    {},
	domain.TaskSucceeded: {},
}

var milestoneTransitions = map[domain.MilestoneStatus]map[domain.MilestoneStatus]bool{
	domain.MilestoneDraft: {
		domain.MilestonePlanning:         true,
		domain.MilestoneAwaitingApproval: true,
		domain.MilestoneArchived:         true,
	},
	domain.MilestonePlanning: {
		domain.MilestoneAwaitingApproval: true,
		domain.MilestoneDraft:            true,
		domain.MilestoneArchived:         true,
	},
	domain.MilestoneAwaitingApproval: {
		domain.MilestoneActive:   true,
		domain.MilestonePlanning: true, // replan
		domain.MilestoneArchived: true,
	},
	domain.MilestoneActive: {
		domain.MilestoneVerifying:      true,
		domain.MilestoneReadyForReview: true,
		domain.MilestoneArchived:       true,
	},
	domain.MilestoneVerifying: {
		domain.MilestoneReadyForReview: true,
		domain.MilestoneActive:         true, // rework
		domain.MilestoneArchived:       true,
	},
	domain.MilestoneReadyForReview: {
		domain.MilestoneCompleted: true,
		domain.MilestoneActive:    true, // extra iteration in same milestone
		domain.MilestoneArchived:  true,
	},
	domain.MilestoneCompleted: {
		domain.MilestoneArchived: true,
	},
	domain.MilestoneArchived: {},
}

// CanTransitionTask reports whether a Task can legally move from -> to.
func CanTransitionTask(from, to domain.TaskStatus) bool {
	if from == to {
		return true
	}
	next, ok := taskTransitions[from]
	return ok && next[to]
}

// ValidateTaskTransition returns a descriptive error on illegal task transitions.
func ValidateTaskTransition(from, to domain.TaskStatus) error {
	if !CanTransitionTask(from, to) {
		return fmt.Errorf("illegal task state transition: %s -> %s", from, to)
	}
	return nil
}

// IsTaskTerminalDone reports whether downstream dependencies can proceed.
func IsTaskTerminalDone(s domain.TaskStatus) bool {
	return s == domain.TaskMerged || s == domain.TaskSucceeded
}

// CanTransitionMilestone reports whether a Milestone can legally move from -> to.
func CanTransitionMilestone(from, to domain.MilestoneStatus) bool {
	if from == to {
		return true
	}
	next, ok := milestoneTransitions[from]
	return ok && next[to]
}

// ValidateMilestoneTransition returns a descriptive error on illegal milestone transitions.
func ValidateMilestoneTransition(from, to domain.MilestoneStatus) error {
	if !CanTransitionMilestone(from, to) {
		return fmt.Errorf("illegal milestone state transition: %s -> %s", from, to)
	}
	return nil
}
