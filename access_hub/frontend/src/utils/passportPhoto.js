/**
 * Passport-style framing of enrollment photos: head and top of the shoulders, portrait
 * 7:9 (35 x 45 mm), instead of the whole webcam frame with the room on both sides.
 *
 * Recognition is unaffected: the backend finds the face again in the cropped photo and
 * aligns it exactly as before (tested on stored photos: same face found, same head pose,
 * embedding similarity 0.993-0.996 between full frame and crop). Background people are cut
 * out, and the stored photo and thumbnails show the person instead of the room.
 *
 * The face box comes from POST /api/v1/face/check ({ box: [x1, y1, x2, y2] } as fractions
 * of the photo's width and height).
 */

export const PASSPORT_ASPECT = 7 / 9;
// Share of the photo's height taken by the detected face box (forehead to chin)
export const FACE_HEIGHT = 0.5;
// Space above the face box (hair, top of the head), as a share of the photo's height
export const FACE_TOP = 0.2;
// Faces smaller than this (pixels) are left uncropped; the photo check rejects them anyway
const MIN_FACE_PX = 24;

/**
 * Crop rectangle { x, y, width, height } in pixels for a photo of imageWidth x imageHeight,
 * framed on the face box (fractions). Null when the box is missing or unusable.
 * Near the photo's edge the frame is shifted to stay inside it; when the face is too
 * large for the full frame the crop is shrunk, keeping the 7:9 shape.
 */
export const passportCropRect = (box, imageWidth, imageHeight) => {
  if (!Array.isArray(box) || box.length !== 4 || !imageWidth || !imageHeight) return null;
  const [x1, y1, x2, y2] = box.map(Number);
  if (![x1, y1, x2, y2].every(Number.isFinite)) return null;
  const faceW = (x2 - x1) * imageWidth;
  const faceH = (y2 - y1) * imageHeight;
  if (faceW < MIN_FACE_PX || faceH < MIN_FACE_PX) return null;

  let height = faceH / FACE_HEIGHT;
  let width = height * PASSPORT_ASPECT;
  const scale = Math.min(1, imageWidth / width, imageHeight / height);
  height *= scale;
  width *= scale;

  const centerX = ((x1 + x2) / 2) * imageWidth;
  const left = Math.min(Math.max(centerX - width / 2, 0), imageWidth - width);
  const top = Math.min(Math.max(y1 * imageHeight - FACE_TOP * height, 0), imageHeight - height);
  return {
    x: Math.round(left),
    y: Math.round(top),
    width: Math.max(1, Math.floor(width)),
    height: Math.max(1, Math.floor(height)),
  };
};

/**
 * The centre 7:9 part of a frame: what the portrait camera preview shows. Used when the
 * face couldn't be located, so the saved photo still matches what the person saw.
 */
export const centerPortraitRect = (imageWidth, imageHeight) => {
  if (!imageWidth || !imageHeight) return null;
  let width = imageWidth;
  let height = width / PASSPORT_ASPECT;
  if (height > imageHeight) {
    height = imageHeight;
    width = height * PASSPORT_ASPECT;
  }
  return {
    x: Math.round((imageWidth - width) / 2),
    y: Math.round((imageHeight - height) / 2),
    width: Math.floor(width),
    height: Math.floor(height),
  };
};

/** Copy rect of a canvas, video or image element into a JPEG data URL. */
export const cropToDataUrl = (source, rect, quality = 0.95) => {
  const canvas = document.createElement('canvas');
  canvas.width = rect.width;
  canvas.height = rect.height;
  canvas
    .getContext('2d')
    .drawImage(source, rect.x, rect.y, rect.width, rect.height, 0, 0, rect.width, rect.height);
  return canvas.toDataURL('image/jpeg', quality);
};

/**
 * Passport crop of a full frame drawn on `canvas`, framed on the photo check's face box.
 * Returns the full frame unchanged when the box is missing.
 */
export const passportPhotoFromCanvas = (canvas, check, quality = 0.95) => {
  const rect = passportCropRect(check?.box, canvas.width, canvas.height);
  return rect ? cropToDataUrl(canvas, rect, quality) : canvas.toDataURL('image/jpeg', quality);
};
