package store

import "testing"

func TestNormalizeRepoVisibility(t *testing.T) {
	cases := map[string]string{
		"public":    "public",
		" PUBLIC ":  "public",
		"private":   "private",
		"":          "private",
		"internal":  "private",
	}
	for in, want := range cases {
		if got := normalizeRepoVisibility(in); got != want {
			t.Fatalf("normalizeRepoVisibility(%q) = %q, want %q", in, got, want)
		}
	}
}
