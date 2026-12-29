import type { GameSystem, World } from '@smitharness/engine';

export function createPlayerControllerSystem(): GameSystem {
  return {
    name: 'player_controller',
    init(world: World) {
      if (world.gameState['phase'] === undefined) {
        world.gameState['phase'] = 'title';
      }
      if (world.gameState['score'] === undefined) {
        world.gameState['score'] = 0;
      }
      world.events.on('ui:action', (ev) => {
        if (ev.payload?.['action'] === 'game:start') {
          world.gameState['phase'] = 'playing';
        }
      });
    },
    update(world: World, dt: number) {
      if (world.gameState['phase'] !== 'playing') {
        if (world.input.wasKeyPressed('Enter') || world.input.wasKeyPressed('Space')) {
          world.gameState['phase'] = 'playing';
        }
        return;
      }

      const player = world.getEntity('player');
      if (!player) return;

      const speed = Number(player.state['moveSpeed'] ?? 6);
      let vx = 0;
      let vz = 0;
      let vy = player.velocity[1];

      if (world.input.isKeyDown('KeyA') || world.input.isKeyDown('ArrowLeft')) vx -= speed;
      if (world.input.isKeyDown('KeyD') || world.input.isKeyDown('ArrowRight')) vx += speed;

      if (world.physicsSpace === '2d') {
        if (world.input.wasKeyPressed('Space') || world.input.wasKeyPressed('KeyW')) {
          vy = 8.5;
        }
        world.setVelocity('player', [vx, vy, 0]);
      } else {
        if (world.input.isKeyDown('KeyW') || world.input.isKeyDown('ArrowUp')) vz -= speed;
        if (world.input.isKeyDown('KeyS') || world.input.isKeyDown('ArrowDown')) vz += speed;
        if (world.input.wasKeyPressed('Space') && Math.abs(vy) < 0.2) {
          vy = 6.5;
        }
        world.setVelocity('player', [vx, vy, vz]);
      }

      if (Math.abs(vx) > 0.1 || Math.abs(vz) > 0.1) {
        world.gameState['score'] = Number((Number(world.gameState['score'] ?? 0) + dt * 10).toFixed(1));
      }
    },
  };
}
