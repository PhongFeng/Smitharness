import type { Transform2D, Transform3D, Vec3 } from '../schema/index.js';

export interface CanonicalTransform {
  position: Vec3;
  rotationDeg: Vec3;
  scale: Vec3;
  layer: number;
  zOrder: number;
}

export function normalizeTransform(
  t3?: Transform3D,
  t2?: Transform2D,
): CanonicalTransform {
  if (t2) {
    const zPlane = t2.layer * 0.1 + t2.zOrder * 0.001;
    return {
      position: [t2.x, t2.y, zPlane],
      rotationDeg: [0, 0, t2.rotDeg],
      scale: [t2.sx, t2.sy, 1],
      layer: t2.layer,
      zOrder: t2.zOrder,
    };
  }
  if (t3) {
    return {
      position: [t3.position[0], t3.position[1], t3.position[2]],
      rotationDeg: [t3.rotationDeg[0], t3.rotationDeg[1], t3.rotationDeg[2]],
      scale: [t3.scale[0], t3.scale[1], t3.scale[2]],
      layer: 0,
      zOrder: 0,
    };
  }
  return {
    position: [0, 0, 0],
    rotationDeg: [0, 0, 0],
    scale: [1, 1, 1],
    layer: 0,
    zOrder: 0,
  };
}

export function assertFiniteTransform(entityId: string, tr: CanonicalTransform): void {
  const nums = [...tr.position, ...tr.rotationDeg, ...tr.scale];
  for (const n of nums) {
    if (!Number.isFinite(n)) {
      throw new Error(`Non-finite transform detected on entity "${entityId}"`);
    }
  }
}

export function degToRad(deg: number): number {
  return (deg * Math.PI) / 180;
}

export function radToDeg(rad: number): number {
  return (rad * 180) / Math.PI;
}

export function vec3Distance(a: Vec3, b: Vec3): number {
  const dx = a[0] - b[0];
  const dy = a[1] - b[1];
  const dz = a[2] - b[2];
  return Math.hypot(dx, dy, dz);
}
