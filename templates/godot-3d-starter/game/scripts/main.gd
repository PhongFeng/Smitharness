extends Node3D

@onready var score_label: Label = $UI/HUD/TopBar/ScoreLabel
@onready var menu_panel: Control = $UI/MenuOverlay
@onready var pause_panel: Control = $UI/PauseOverlay
@onready var volume_slider: HSlider = $UI/PauseOverlay/Card/VBox/VolumeSlider
@onready var beacon_mesh: MeshInstance3D = $World/Beacon

func _ready() -> void:
	GameState.score_changed.connect(_on_score_changed)
	GameState.state_changed.connect(_on_state_changed)
	volume_slider.value = GameState.master_volume
	volume_slider.value_changed.connect(_on_volume_changed)
	_on_score_changed(GameState.score)
	_on_state_changed(GameState.state)

func _process(delta: float) -> void:
	if beacon_mesh:
		beacon_mesh.rotate_y(delta * 1.1)
	if Input.is_action_just_pressed("pause_game"):
		if GameState.state == "PLAYING":
			GameState.set_state("PAUSED")
		elif GameState.state == "PAUSED":
			GameState.set_state("PLAYING")

func _on_score_changed(val: int) -> void:
	score_label.text = "SCORE: %d  |  BEST: %d" % [val, GameState.best_score]

func _on_state_changed(st: String) -> void:
	menu_panel.visible = (st == "MENU")
	pause_panel.visible = (st == "PAUSED")

func _on_start_pressed() -> void:
	GameState.reset_run()

func _on_resume_pressed() -> void:
	GameState.set_state("PLAYING")

func _on_restart_pressed() -> void:
	$Player.global_position = Vector3(0.0, 1.0, 3.0)
	GameState.reset_run()

func _on_volume_changed(v: float) -> void:
	AudioManager.apply_master_volume(v)
	GameState.save_data()
