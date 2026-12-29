export function introspectEngineManifest(): Record<string, unknown> {
  return {
    engine: 'smitharness',
    package: '@smitharness/engine',
    version: '0.1.0',
    spaces: ['2d', '3d', '2.5d'],
    files: {
      config: 'game/engine.config.json',
      assets: 'game/assets.manifest.json',
      worlds: 'game/worlds/*.world.json',
      prefabs: 'game/prefabs/*.prefab.json',
      ui: 'game/ui/*.ui.json',
      qa_script: '.smitharness/qa_script.json',
    },
    components: {
      transform: '{ position: [x,y,z], rotationDeg: [rx,ry,rz], scale: [sx,sy,sz] }',
      transform2d: '{ x, y, rotDeg, sx, sy, layer, zOrder }',
      visual: [
        'sprite (spriteId, size, color, flipX, flipY, billboard)',
        'spriteAnimator (atlasId, clip, size, color, flipX, billboard)',
        'shape2d (rect|circle, size, color)',
        'tilemap (tileSize, width, height, tiles[], palette, solidTiles[])',
        'mesh (modelId, clip?, loop, castShadow, receiveShadow)',
        'primitive3d (box|sphere|capsule|cylinder|plane, size, color, roughness, metalness)',
      ],
      physics: {
        bodyType: ['static', 'dynamic', 'kinematic'],
        collider: ['box', 'sphere', 'capsule', 'box2d', 'circle2d'],
        fields: ['sensor', 'friction', 'restitution', 'lockRotation', 'offset', 'ignoreBoundsMismatch'],
      },
    },
    uiNodes: ['panel', 'row', 'column', 'label', 'button', 'bar', 'spacer'],
    inspectorAPI: {
      global: 'window.__SMITHARNESS_ENGINE__',
      methods: ['snapshot()', 'setDebugMode(mode)', 'stepFrames(count)', 'injectState(patch)', 'clickUi(uiId)'],
    },
    qaActions: [
      'wait',
      'click_rel',
      'click_ui',
      'key_tap',
      'key_hold',
      'step_frames',
      'inject_state',
      'assert_state',
      'screenshot',
      'debug_screenshot',
    ],
    cli: [
      'smitharness-engine check --repo .',
      'smitharness-engine test --repo .',
      'smitharness-engine build --repo . --out .smitharness-verify',
      'smitharness-engine introspect',
    ],
  };
}
