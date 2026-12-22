# Employee onboarding for AccessHub

[Open the responsive walkthrough](index.html) in a browser. Select **Invite employee → Create link → Preview as employee**. Complete the seven steps, switch back to **Admin**, then open the submitted application. Try requesting a new proof of identity, switching to **Employee** to replace it, and approving the resubmission.

The role switch is only for the walkthrough. It uses fictional examples in tab memory, including prefilled answers to make testing quick. Refreshing resets it. Verification, email, files, camera, approval and account creation are simulations. The sample link is intentionally inactive. The production design below also covers features outside this preview.

## One queue, two entry points

Add **Employees → Onboarding** for organization admins and **My team → Onboarding** for managers. Keep **Add employee** for assisted entry. Reuse one queue and review screen. Show the user's allowed actions for the current organization, department and application.

1. **Invite.** Require a destination and team. Recommend email first. Prefill name and job assignment if known, with department defaults for shifts, designation and document requirements. Check for an existing employee or open application before creating another. Let the sender email or copy an individual link. Show expiry and delivery status.
2. **Verify.** The first page shows the organization, what to prepare, how to get help and a privacy notice. Verify the invited contact before exposing employee details. Use a code sent to that contact. Someone who received a forwarded link should not see the draft. An email code and link in the same inbox count as one channel.
3. **Complete.** Save to the server after edits and on Continue. Show Saving, Saved or Retry, and wait for confirmation on Save & exit. Offer a fresh verification link to resume on another device. Keep unsent edits available on a network error and prevent conflicting updates from overwriting each other.
4. **Review.** Freeze the submitted version. Notify an authorized reviewer. Show missing or disputed items first. Allow a reviewer to select specific fields or files and add a short reason for each. Return employees directly to the first flagged item. Preserve accepted answers and show reviewers what changed.
5. **Approve.** Resolve job corrections and verify required files first. Record the reviewer, timestamp and approved version. Create or explicitly link the employee once. Send confirmation and track attendance setup separately. Keep login permissions and physical access under their existing controls.

## Employee experience

| Step | What the employee does | How to reduce effort |
| --- | --- | --- |
| 1. Personal | Confirm full name and enter required personal details. | Prefill known values. Ask for birth date and gender only when needed. |
| 2. Contact & address | Confirm the verified contact, add phone and address. | Use mobile keyboards, autofill and an explicit way to correct an invitation sent to the wrong address. |
| 3. Photo & documents | Add a portrait and the organization's required files. | Show one row per item with accepted formats, size, progress, preview, replace and retry. Keep completed uploads on failure. |
| 4. Face capture | Read why images are needed and choose capture or assistance. | Ask for camera access on a tap. Guide one pose at a time, accept good shots and retry the failed pose. Offer another attendance option if unavailable or declined. |
| 5. Emergency contact | Enter a name, relationship and phone. | Keep the fields together. Never ask twice for the employee's own phone. |
| 6. Job details | Confirm or propose department, designation, shift, joining date and employment type. | Allow entry of missing details as suggestions. Staff own final assignments, employee code, roles and permissions. Hide shifts when irrelevant. |
| 7. Review | Check labeled sections, edit an answer, confirm accuracy and submit once. | Return from edits to review. Link errors to their fields. Show a receipt with next steps. |

## Reviewer actions

| Status | Queue shows | Next action |
| --- | --- | --- |
| Invited | Delivery, expiry, last reminder | Remind, reissue or revoke |
| In progress | Last completed step, last save, missing item names | Offer help without showing draft answers |
| Submitted | Submission date and unresolved checks | Review documents, resolve discrepancies, approve or request changes |
| Needs changes | Flagged items, owner and return date | Wait for resubmission or remind |
| Approved | Employee record and enrollment result | Follow up on failed or assisted attendance setup |
| Expired or revoked | Reason and timestamp | Reverify and reissue when appropriate |

Default to submissions needing action. Support search and filters for status, department and joining date. Use a separate indicator for face setup such as **Processing**, **Enrolled**, **Retry needed** or **Assistance requested**. Do not treat capture as proof of identity or successful enrollment.

## Small and large screens

- **Up to 620 CSS pixels** — use a full page, single column, visible labels, 16 px inputs, and buttons at least 44 px high. Keep Back and Continue within reach. Release the sticky footer on short displays or when it obstructs the keyboard. Never require horizontal scrolling to review or approve.
- **621–950 pixels** — keep the form centered, pair short related fields and retain stacked application cards. Use a compact step number and progress bar.
- **Above 950 pixels** — show a checklist beside a form capped at 686 px. Use a wider queue with name, team, status, next step and action. In production, use spare review width for a protected document preview beside its decision controls.
- Use text with status colors, visible focus, accessible inline errors and an announced save state. Keep zoom enabled. Give repeated actions contextual accessible names. Use [W3C reflow guidance](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) to check narrow layouts.

## Integration and safeguards

- Add the subtab to [OrganizationDetail](../../access_hub/frontend/src/components/organizations/OrganizationDetail.jsx) and [OrganizationEmployees](../../access_hub/frontend/src/components/organizations/tabs/OrganizationEmployees.jsx). Reuse the queue in [ManagerTeam](../../access_hub/frontend/src/pages/ManagerTeam.jsx). Respect Employee Management settings. Do not expose sensitive onboarding data through the access-control directory.
- Store invitations, versioned applications, document checks and review decisions separately from active employees. [EmployeeService](../../access_hub/backend/app/services/employee_service.py) can create an active user and commits internally. Refactor the approval path into one transaction with a unique application-to-employee link. Generate identifiers on the server, verify organization membership and handle duplicate approvals safely. Reuse [existing employee fields](../../access_hub/backend/app/models/employee.py), including emergency contact.
- Use a random expiring token per recipient, store a digest and exchange it after verification for a restricted session. A link preview must never consume the invitation. Invalidate old tokens and sessions on replacement or revocation. Rate-limit verification attempts and keep tokens out of logs, analytics and referrers. See [OWASP token guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).
- Authorize every request on the server. Give managers explicit invite, review and approval permissions within assigned departments. Deny access if scope is missing. Separate permission to view sensitive documents from approval authority. Show a verification result to managers lacking document access. Audit views and decisions without recording private contents. See [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
- Keep uploads private and encrypted. Restrict size, allowlisted formats and verified file content. Quarantine and scan before preview. Use short-lived authorized access. Define deletion schedules for abandoned drafts, replaced files and biometric data. Confirm the applicable notice, lawful basis, consent and alternative attendance process before rollout. See [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).
- Reuse the [pose guidance](../../access_hub/frontend/src/utils/faceAngles.js) with a session-scoped quality check. Keep the [existing enrollment endpoints](../../access_hub/backend/app/api/embedding_gen/routes.py) protected. The current [face storage helpers](../../access_hub/backend/app/utils/face_index.py) use the primary image for recognition and retries. Separate the directory portrait from approved attendance captures, including during retries. Never use identity documents as recognition inputs. Queue enrollment only after approval and applicable authorization.

## Verification and rollout

The standalone walkthrough passed 200 screen checks in headless Chromium at 320×568, 375×667, 390×844, 667×375, 768×1024, 950×800, 951×680, 1024×768, 1440×900 and 1920×1080. Checks covered horizontal overflow, control heights, search, filtering, invitation, all seven steps, invalid phone input, pause and resume, missing files, simulated poses, the assistance option, editing, a targeted ID replacement, approval and revocation. No browser errors were reported in the final run.

Before release, test real Android and iOS keyboards and cameras, blocked permissions, assistive technology, zoom, interrupted uploads, expired invitations, unauthorized access across organizations and teams, and concurrent approval attempts. Pilot with one department. Track completion time, drop-off by step, correction frequency and time to approval without collecting answers in analytics.
