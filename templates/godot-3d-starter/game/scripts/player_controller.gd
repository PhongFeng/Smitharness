extends CharacterBody3D

@export var move_speed: float = 6.5
@export var jump_velocity: float = 6.2
@export var gravity: float = 18.0

func _physics_process(delta: float) -> void:
	if GameState.state != "PLAYING":
		return
	if not is_on_floor():
		velocity.y -= gravity * delta
	elif Input.is_action_just_pressed("jump"):
		velocity.y = jump_velocity

	var input_vec := Input.get_vector("move_left", "move_right", "move_forward", "move_back")
	var direction := Vector3(input_vec.x, 0.0, input_vec.y).normalized()
	if direction.length() > 0.01:
		velocity.x = direction.x * move_speed
		velocity.z = direction.z * move_speed
		look_at(global_position + direction, Vector3.UP)
	else:
		velocity.x = move_toward(velocity.x, 0.0, move_speed * 6.0 * delta)
		velocity.z = move_toward(velocity.z, 0.0, move_speed * 6.0 * delta)

	move_and_slide()
	global_position.x = clampf(global_position.x, -9.0, 9.0)
	global_position.z = clampf(global_position.z, -9.0, 9.0)
