package store

import (
	"reflect"
	"testing"

	"github.com/PhongFeng/Smitharness/server/internal/domain"
)

func TestNormalizeRepoVisibility(t *testing.T) {
	cases := map[string]string{
		"public":   "public",
		" PUBLIC ": "public",
		"private":  "private",
		"":         "private",
		"internal": "private",
	}
	for in, want := range cases {
		if got := normalizeRepoVisibility(in); got != want {
			t.Fatalf("normalizeRepoVisibility(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestNormalizeTargetPlatforms(t *testing.T) {
	if got := normalizeTargetPlatforms(domain.EngineSmitharness, nil); !reflect.DeepEqual(got, []string{"web"}) {
		t.Fatalf("expected default web for smitharness, got %v", got)
	}
	if got := normalizeTargetPlatforms(domain.EngineUnreal, nil); !reflect.DeepEqual(got, []string{"win64"}) {
		t.Fatalf("expected default win64 for unreal, got %v", got)
	}
	if got := normalizeTargetPlatforms(domain.EngineUnreal, []string{" Win64 ", "macos", "win64", ""}); !reflect.DeepEqual(got, []string{"win64", "macos"}) {
		t.Fatalf("expected deduplicated platforms, got %v", got)
	}
}
