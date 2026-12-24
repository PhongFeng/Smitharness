extends Node

var _sfx_player: AudioStreamPlayer

func _ready() -> void:
	_sfx_player = AudioStreamPlayer.new()
	add_child(_sfx_player)
	apply_master_volume(GameState.master_volume)

func apply_master_volume(linear: float) -> void:
	var clamped := clampf(linear, 0.0001, 1.0)
	GameState.master_volume = clamped
	var idx := AudioServer.get_bus_index("Master")
	if idx >= 0:
		AudioServer.set_bus_volume_db(idx, linear_to_db(clamped))

func play_sfx(stream: AudioStream) -> void:
	if stream == null:
		return
	_sfx_player.stream = stream
	_sfx_player.play()
