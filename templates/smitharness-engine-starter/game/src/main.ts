import { mountGame } from '@smitharness/engine/runtime';
import config from '../engine.config.json';
import assets from '../assets.manifest.json';
import mainWorld from '../worlds/main.world.json';
import playerPrefab from '../prefabs/player.prefab.json';
import hudScreen from '../ui/hud.ui.json';
import { createPlayerControllerSystem } from './systems/player_controller.js';

async function bootstrap() {
  const container = document.getElementById('app');
  if (!container) throw new Error('#app root missing');

  const app = await mountGame({
    container,
    config,
    assets,
    world: mainWorld,
    prefabs: { player: playerPrefab },
    uiScreen: hudScreen,
    systems: [createPlayerControllerSystem()],
  });
  app.start();
}

void bootstrap();
