extends Node

signal score_changed(new_score: int)
signal state_changed(new_state: String)

const SAVE_PATH := "user://smitharness_save.json"

var state: String = "MENU" # MENU | PLAYING | PAUSED | WON
var score: int = 0
var best_score: int = 0
var master_volume: float = 0.85

func _ready() -> void:
	load_save()

func set_state(next_state: String) -> void:
	state = next_state
	state_changed.emit(state)

func add_score(delta: int) -> void:
	score += delta
	if score > best_score:
		best_score = score
		save_data()
	score_changed.emit(score)

func reset_run() -> void:
	score = 0
	score_changed.emit(score)
	set_state("PLAYING")

func save_data() -> void:
	var payload := {
		"best_score": best_score,
		"master_volume": master_volume,
	}
	var f := FileAccess.open(SAVE_PATH, FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify(payload))

func load_save() -> void:
	if not FileAccess.file_exists(SAVE_PATH):
		return
	var f := FileAccess.open(SAVE_PATH, FileAccess.READ)
	if not f:
		return
	var parsed = JSON.parse_string(f.get_as_text())
	if typeof(parsed) == TYPE_DICTIONARY:
		best_score = int(parsed.get("best_score", 0))
		master_volume = clampf(float(parsed.get("master_volume", 0.85)), 0.0, 1.0)
