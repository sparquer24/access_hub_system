document.addEventListener('DOMContentLoaded', () => {
    const video = document.getElementById('video');
    const captureBtn = document.getElementById('captureBtn');
    let stream = null;
    let mediaRecorder = null;
    let recordedChunks = [];

    async function startWebcam() {
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                video: { width: 640, height: 480, facingMode: 'user' },
                audio: false
            });
            video.srcObject = stream;
        } catch (err) {
            console.error('Error accessing webcam:', err);
            alert('Unable to access webcam. Please grant camera permissions.');
        }
    }

    startWebcam();

    captureBtn.addEventListener('click', () => {
        if (!stream) return;

        recordedChunks = [];
        mediaRecorder = new MediaRecorder(stream, { mimeType: 'video/webm' });

        mediaRecorder.ondataavailable = function (e) {
            if (e.data.size > 0) {
                recordedChunks.push(e.data);
            }
        };

        mediaRecorder.onstop = async () => {
            const blob = new Blob(recordedChunks, { type: 'video/webm' });
            const formData = new FormData();
            formData.append('video', blob, 'capture.webm');

            try {
                const response = await fetch('/capture_video', {
                    method: 'POST',
                    body: formData
                });

                if (response.redirected) {
                    window.location.href = response.url;
                } else {
                    const result = await response.json();
                    alert(result?.error || 'Unknown error');
                }
            } catch (err) {
                console.error('Error uploading video:', err);
                alert('Failed to upload video. Please try again.');
            }

            captureBtn.textContent = 'Retake';
        };

        mediaRecorder.start();
        captureBtn.textContent = 'Recording...';
        captureBtn.disabled = true;

        setTimeout(() => {
            mediaRecorder.stop();
            captureBtn.disabled = false;
        }, 1000);
    });

    window.addEventListener('beforeunload', () => {
        if (stream) {
            stream.getTracks().forEach(track => track.stop());
        }
    });
});