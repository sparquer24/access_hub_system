/**
 * Multi-angle face enrollment ("3D" enrollment).
 *
 * A person is photographed looking straight at the camera, then with the head turned to
 * each side and the chin up and down. Each photo becomes its own face vector, so the
 * cameras can match a turned or walking face against the closest view instead of
 * against one straight photo.
 *
 * The backend measures each photo (POST /api/v1/face/check): yaw is 0 for a straight
 * face and changes sign with the direction of the turn; pitch is about 0.5 straight and
 * moves one way for chin up and the other for chin down. Faces differ, so each angle is
 * judged against the person's own straight photo, and the two sides of a pair (left /
 * right, up / down) must move in opposite directions. Which sign means "left" is never
 * assumed, so a mirrored or unmirrored webcam both work.
 */

export const FRONT_STEP = {
  key: 'front',
  title: 'Straight',
  instruction: 'Look straight at the camera',
  hint: 'Keep the head level and the whole face inside the oval.',
};

export const ANGLE_STEPS = [
  {
    key: 'left', axis: 'yaw', pair: 'right', title: 'Turn left',
    instruction: 'Slowly turn your head to your left',
    hint: 'Keep the shoulders still and turn only the head, a little, as if glancing to the side.',
  },
  {
    key: 'right', axis: 'yaw', pair: 'left', title: 'Turn right',
    instruction: 'Now slowly turn your head to your right',
    hint: 'Turn past the middle to the other side. Shoulders stay still.',
  },
  {
    key: 'up', axis: 'pitch', pair: 'down', title: 'Chin up',
    instruction: 'Lift your chin up a little',
    hint: 'Keep looking at the screen and tip the head back slightly.',
  },
  {
    key: 'down', axis: 'pitch', pair: 'up', title: 'Chin down',
    instruction: 'Lower your chin a little',
    hint: 'Keep looking at the screen and nod down slightly.',
  },
];

/** Every photo of a guided capture, in the order they are taken. */
export const CAPTURE_STEPS = [FRONT_STEP, ...ANGLE_STEPS];

// About 13 degrees of turn. Cameras use faces turned up to ~35 degrees; the backend
// rejects views turned so far they would never be compared with anything.
export const MIN_TURN = 0.15;
// Change of the nose position between eyes and mouth for a small nod
export const MIN_TILT = 0.06;
// The backend enrolls a face turned this much as a turned view (face_pose.TURNED_YAW),
// so a "straight" photo must stay under it
export const MAX_STRAIGHT_YAW = 0.12;
// Taken automatically only when clearly straight; the button accepts up to MAX_STRAIGHT_YAW
export const AUTO_STRAIGHT_YAW = 0.08;
export const AUTO_STRAIGHT_PITCH = [0.3, 0.7];

const faceProblem = (check) => {
  if (!check || !check.usable) {
    return check?.message || 'No clear face found. Try again.';
  }
  if (check.faces > 1) {
    return 'More than one face in view. Only the person being added should be in the photo.';
  }
  return null;
};

/**
 * Is this photo a good straight (main) photo?
 *   strict: the tighter test used for taking the photo automatically
 * Returns { ok, message }.
 */
export const judgeFront = (check, { strict = false } = {}) => {
  const problem = faceProblem(check);
  if (problem) return { ok: false, message: problem };
  if (check.yaw == null) return { ok: false, message: 'Could not measure the head position. Try again.' };
  const maxYaw = strict ? AUTO_STRAIGHT_YAW : MAX_STRAIGHT_YAW;
  if (Math.abs(check.yaw) > maxYaw) {
    return { ok: false, message: 'Look straight at the camera, not to the side.' };
  }
  if (strict && check.pitch != null) {
    const [lo, hi] = AUTO_STRAIGHT_PITCH;
    if (check.pitch < lo || check.pitch > hi) {
      return { ok: false, message: 'Keep your head level and look at the camera.' };
    }
  }
  return { ok: true, message: null };
};

/**
 * Is this photo a good view for `step`?
 *   check:    the /face/check result for the photo
 *   baseline: the /face/check result for the straight photo
 *   taken:    { [stepKey]: check } of the angles already accepted
 * Returns { ok, message }.
 */
export const judgeAngle = (step, check, baseline, taken = {}) => {
  const problem = faceProblem(check);
  if (problem) return { ok: false, message: problem };
  if (!baseline || baseline[step.axis] == null || check[step.axis] == null) {
    return { ok: false, message: 'Could not measure the head position. Try again.' };
  }

  const delta = check[step.axis] - baseline[step.axis];
  const needed = step.axis === 'yaw' ? MIN_TURN : MIN_TILT;
  if (Math.abs(delta) < needed) {
    return {
      ok: false,
      message: step.axis === 'yaw'
        ? 'This still looks straight. Turn your head a bit more.'
        : 'This still looks straight. Move your chin a bit more.',
    };
  }

  const other = taken[step.pair];
  if (other && other[step.axis] != null) {
    const otherDelta = other[step.axis] - baseline[step.axis];
    if (Math.sign(otherDelta) === Math.sign(delta)) {
      return {
        ok: false,
        message: step.axis === 'yaw'
          ? 'That is the same side as before. Turn your head the other way.'
          : 'That is the same as before. Move your chin the other way.',
      };
    }
  }
  return { ok: true, message: null };
};

/**
 * judgeAngle for taking the photo automatically, with one more rule: a chin up / down
 * photo must not also be turned to the side. Right after "Turn right" the head is often
 * still turned, and a turned face measures a different pitch.
 */
export const judgeAuto = (step, check, baseline, taken = {}) => {
  const verdict = judgeAngle(step, check, baseline, taken);
  if (!verdict.ok || step.axis !== 'pitch') return verdict;
  if (check.yaw == null || baseline.yaw == null || Math.abs(check.yaw - baseline.yaw) >= MAX_STRAIGHT_YAW) {
    return { ok: false, message: 'Face the camera, then move only your chin.' };
  }
  return verdict;
};

/**
 * How far the head has moved towards what `step` needs, for the live guide:
 * 0 (still straight, or moving the same way as the other side of the pair) to 1
 * (enough). Null when it can't be measured.
 */
export const poseProgress = (step, check, baseline, taken = {}) => {
  if (!step.axis || !check?.usable || !baseline) return null;
  if (baseline[step.axis] == null || check[step.axis] == null) return null;
  const delta = check[step.axis] - baseline[step.axis];
  const other = taken[step.pair];
  if (other && other[step.axis] != null) {
    const otherDelta = other[step.axis] - baseline[step.axis];
    if (Math.abs(delta) > 0.02 && Math.sign(otherDelta) === Math.sign(delta)) return 0;
  }
  const needed = step.axis === 'yaw' ? MIN_TURN : MIN_TILT;
  return Math.min(1, Math.abs(delta) / needed);
};

/** Ensure a base64 photo string has a data URL prefix for <img src>. */
export const toDataUrl = (img) => {
  if (!img || typeof img !== 'string') return null;
  return img.startsWith('data:') ? img : `data:image/jpeg;base64,${img}`;
};

/** Strip the data URL prefix so raw base64 bodies can be compared cleanly. */
export const stripDataUrlPrefix = (img) => {
  if (!img || typeof img !== 'string') return '';
  const commaIdx = img.indexOf(',');
  return img.startsWith('data:') && commaIdx !== -1 ? img.slice(commaIdx + 1) : img;
};

/** Convert API { left: b64, ... } into FaceAngleCapture state { left: { image, check: null } }. */
export const prefillFaceAngles = (rawAngles) => {
  if (!rawAngles || typeof rawAngles !== 'object') return {};
  const result = {};
  ANGLE_STEPS.forEach(({ key }) => {
    const dataUrl = toDataUrl(rawAngles[key]);
    if (dataUrl) {
      result[key] = { image: dataUrl, check: null };
    }
  });
  return result;
};

/** Convert FaceAngleCapture state { left: { image, check } } into API { left: image }. */
export const serializeFaceAngles = (faceAngles) => {
  if (!faceAngles || typeof faceAngles !== 'object') return {};
  const result = {};
  ANGLE_STEPS.forEach(({ key }) => {
    const img = faceAngles[key]?.image;
    if (img) {
      result[key] = img;
    }
  });
  return result;
};

/** Compare two FaceAngleCapture states ignoring data URL prefix differences. */
export const faceAnglesEqual = (a = {}, b = {}) =>
  ANGLE_STEPS.every(
    ({ key }) => stripDataUrlPrefix(a?.[key]?.image) === stripDataUrlPrefix(b?.[key]?.image)
  );
