# Checking crowded entrances in Access Hub

## Offline rehearsal on Windows

With the backend and vision test dependencies installed in the same Python environment, double-click
`demo.bat` or run `python tools/onboard_demo.py` from the repository root. The launcher prefers
the repository's .venv, then the user's Anaconda installation, then Python on PATH.
Open `demo-results/index.html` for the latest report. Each run keeps its own test reports
and a local SQLite snapshot after successful onboarding. The snapshot includes synthetic
accounts and two fixture organizations for isolation checks. Keep it local and separate from deployment.
The admin sign-in is tested automatically. No running server, real camera or external account is required.

For live testing, print one copy of the [walkthrough sheet](camera-walkthrough.html) per pass.

Deploy the updated backend, frontend, frame extractor, detector and recognizer together. Apply the `add_task_sessions` migration before starting the updated backend. Keep the existing camera URLs and per-camera controls.

## Camera setup

Open the organization’s Cameras tab, edit the relevant camera and expand Advanced.

| Setting | Effect |
| --- | --- |
| High-mounted camera | Uses the main stream and increases inference resolution. This costs bandwidth and processing time. |
| Crowded entrance | Checks all eligible faces in each processed frame and increases inference resolution. The normal face budget still applies on other cameras. |
| Person evidence | Shows unverified people in live view and saves a boxed snapshot for persistent observations. Defaults on for visitor-tracking cameras. |

Enable detection and recognition for recording. For person evidence, use the person detector in `auto` or `true` mode, enable Visitor Management or Access Control, and check the zone’s unknown-person alert policy. The camera notification switch controls the bell and push. Browser push also requires a configured server and browser permission.

Person evidence requires at least two observations of a track and at least one second since it first appeared. A brief appearance, occlusion, missing body detection or lost track can prevent a snapshot. A new track may generate another observation of the same person. A matching face can produce a separate confirmed record later. Never use an unverified observation to assign a name or mark attendance.

## Site acceptance check

1. Use a controlled group of at least 20 consenting participants. Record the expected entries, directions and times independently. Include registered visitors, employees and people without an enrolled face.
2. Run one pass with visible faces, one with people walking together and crossing, and one with some people facing away. Repeat at the actual mounting height and under the site’s normal lighting.
3. Compare live boxes, the entry log, visitor records and attendance against the independent count. Check for missing entries, duplicates and wrong identities separately. Review unclear-face snapshots for the correct boxed person, camera and time.
4. Review an alert with another dashboard open. Verify that its status changes there and that a different organization cannot see the alert or photo.
5. Check the camera logs for inference errors, frame drops or lag. If the device falls behind, reduce the input rate or allocate more processing capacity and repeat the same test.

Keep a staffed check-in option for missed sightings. A camera observation alone cannot establish who was absent.
