import bpy


def _ensure_mcp_running():
    try:
        if "blender_mcp" not in bpy.context.preferences.addons:
            bpy.ops.preferences.addon_enable(module="blender_mcp")
        scene = bpy.context.scene
        if hasattr(scene, "blendermcp_port"):
            scene.blendermcp_port = 9876
        if not getattr(scene, "blendermcp_server_running", False):
            bpy.ops.blendermcp.start_server()
        print("SMITHARNESS_BLENDER_MCP_READY port=9876", flush=True)
    except Exception as e:
        print(f"SMITHARNESS_BLENDER_MCP_START_ERR: {e}", flush=True)
    return None


bpy.app.timers.register(_ensure_mcp_running, first_interval=1.0)
