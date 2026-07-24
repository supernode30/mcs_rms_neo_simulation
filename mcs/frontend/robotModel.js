import * as THREE from "three";

// 참고 이미지(모바일 베이스 + 스크린 + 사이드 슬롯 + 협동로봇팔+그리퍼)를 기본 도형으로
// 단순화해서 재현한다 — 실제 CAD 모델 파일이 없어 정확한 복제는 아니고, 형태만 근사한다.
export const ROBOT_COLOR = {
  base: 0x1c2027,
  body: 0xe9ecec,
  screen: 0x16202b,
  screenGlow: 0x1f6fa8,
  screenMoving: 0xe8a93c,
  slot: 0x9aa3ab,
  joint: 0x3d434a,
  accent: 0x2f6f9e,
  arm: 0xc7cbce,
  gripper: 0x2c2f33,
  package: 0xcaa06a,
};

/**
 * 로봇 3D 모델 생성. 로컬 +Z 방향이 "정면"(스크린이 보이는 쪽)이다.
 * 반환된 group.userData.screenMat 으로 이동중/대기중 색상을 바꿀 수 있다.
 */
export function buildRobotModel() {
  const group = new THREE.Group();

  const base = new THREE.Mesh(
    new THREE.BoxGeometry(0.5, 0.26, 0.5),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.base, roughness: 0.6 }),
  );
  base.position.y = 0.13;
  group.add(base);

  const body = new THREE.Mesh(
    new THREE.BoxGeometry(0.46, 0.24, 0.46),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.body, roughness: 0.35 }),
  );
  body.position.y = 0.38;
  group.add(body);

  const screen = new THREE.Mesh(
    new THREE.BoxGeometry(0.15, 0.11, 0.012),
    new THREE.MeshStandardMaterial({
      color: ROBOT_COLOR.screen, emissive: ROBOT_COLOR.screenGlow, emissiveIntensity: 0.35, roughness: 0.3,
    }),
  );
  screen.position.set(-0.13, 0.34, 0.235);
  group.add(screen);

  for (let i = 0; i < 4; i++) {
    const slot = new THREE.Mesh(
      new THREE.BoxGeometry(0.058, 0.16, 0.32),
      new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.slot, roughness: 0.5 }),
    );
    slot.position.set(0.06 + i * 0.072, 0.475, 0);
    group.add(slot);
  }

  const mount = new THREE.Mesh(
    new THREE.CylinderGeometry(0.065, 0.075, 0.09, 24),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.joint, roughness: 0.4 }),
  );
  mount.position.set(-0.06, 0.545, -0.06);
  group.add(mount);

  const accentRing = (radius, y, parent) => {
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(radius, 0.012, 8, 24),
      new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.accent, roughness: 0.3 }),
    );
    ring.rotation.x = Math.PI / 2;
    ring.position.y = y;
    parent.add(ring);
  };
  accentRing(0.072, 0.05, mount);

  const shoulder = new THREE.Group();
  shoulder.position.set(-0.06, 0.6, -0.06);
  shoulder.rotation.z = 0.15;
  group.add(shoulder);

  const upperArmLen = 0.26;
  const upperArm = new THREE.Mesh(
    new THREE.CapsuleGeometry(0.032, upperArmLen - 0.064, 4, 12),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.arm, roughness: 0.35 }),
  );
  upperArm.position.y = upperArmLen / 2;
  shoulder.add(upperArm);
  accentRing(0.045, 0.02, shoulder);

  const elbow = new THREE.Group();
  elbow.position.y = upperArmLen;
  elbow.rotation.z = -1.15;
  shoulder.add(elbow);
  accentRing(0.038, 0, elbow);

  const foreArmLen = 0.22;
  const foreArm = new THREE.Mesh(
    new THREE.CapsuleGeometry(0.026, foreArmLen - 0.052, 4, 12),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.arm, roughness: 0.35 }),
  );
  foreArm.position.y = foreArmLen / 2;
  elbow.add(foreArm);

  const wrist = new THREE.Group();
  wrist.position.y = foreArmLen;
  wrist.rotation.z = -0.5;
  elbow.add(wrist);
  accentRing(0.028, 0, wrist);

  const gripper = new THREE.Mesh(
    new THREE.BoxGeometry(0.05, 0.05, 0.09),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.gripper, roughness: 0.4 }),
  );
  gripper.position.y = 0.06;
  wrist.add(gripper);

  const pkg = new THREE.Mesh(
    new THREE.BoxGeometry(0.09, 0.07, 0.12),
    new THREE.MeshStandardMaterial({ color: ROBOT_COLOR.package, roughness: 0.6 }),
  );
  pkg.position.set(0, 0.02, 0.1);
  gripper.add(pkg);

  group.userData.screenMat = screen.material;
  return group;
}
