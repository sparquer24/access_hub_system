/**
 * Every webcam stream the app opens goes through openCamera(), so a screen can turn the
 * camera off when a popup closes (stopAllCameras) even while the component that opened
 * it is still mounted.
 *
 * That happens with Ant Design's Modal: when it closes it keeps showing its old content
 * (frozen, so the closing animation looks right) instead of re-rendering it. A webcam
 * component inside is therefore not unmounted, its cleanup doesn't run, and the camera
 * stays on until the popup is opened again. Opening it again then stops the old stream
 * and starts a new one at the same moment, which many Windows webcam drivers refuse
 * ("camera in use" or a black preview).
 */
const openStreams = new Set();

const isLive = (stream) => stream.getTracks().some((track) => track.readyState === 'live');

/** navigator.mediaDevices.getUserMedia, remembered so stopAllCameras() can stop it. */
export const openCamera = async (constraints) => {
  const stream = await navigator.mediaDevices.getUserMedia(constraints);
  // Forget streams their owner already stopped
  openStreams.forEach((s) => { if (!isLive(s)) openStreams.delete(s); });
  openStreams.add(stream);
  return stream;
};

/** Stop one stream (the camera light goes off once no stream uses the camera). */
export const stopCamera = (stream) => {
  if (!stream) return;
  stream.getTracks().forEach((track) => track.stop());
  openStreams.delete(stream);
};

/** Stop every camera stream the app has open. */
export const stopAllCameras = () => {
  [...openStreams].forEach(stopCamera);
};
