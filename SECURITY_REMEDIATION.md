# Security remediation status

This branch contains proposed security fixes for review and testing. It has not been deployed.

## Changes made

- Added admin authentication to the volunteer status API and all identified admin management pages.
- Changed admin state-changing GET actions (event deletion and legacy volunteer decisions) to POST.
- Added same-origin Origin/Referer enforcement for admin POST/PUT/PATCH/DELETE requests.
- Configured signed session cookies with an eight-hour lifetime, HTTPS-only cookies in production, and SameSite=Lax.
- Added TrustedHostMiddleware for the Trust domain, the Render service, and localhost development.
- Added security response headers and disabled caching for admin pages.
- Rotated the session after successful login.
- Corrected login throttling so failed attempts are counted once; added in-process throttles to login, password reset, contact, volunteer, and Razorpay order creation.
- Replaced in-memory password-reset tokens with one-time, expiring, SHA-256-hashed tokens stored in the database; consumption is atomic with the password update.
- Removed silent bcrypt password truncation and enforced the bcrypt 72-byte limit and password complexity.
- Removed plaintext admin password output from production logs.
- Added server-side Razorpay payment, order, amount, currency, and captured-status verification. Donation amount is taken from Razorpay, not from the browser. Duplicate payment IDs are handled idempotently.
- Escaped user-submitted values in acknowledgement emails and PDF receipts.
- Replaced predictable public receipt filenames with random bearer-token URLs and removed the public static receipt mount.
- Added file-size, extension, basic file-signature validation, and safe upload filenames.
- Reduced public health endpoint information.
- Updated FastAPI, Starlette, python-multipart, Pillow, and other pinned dependencies.
- Added regression tests, a GitHub Actions test/dependency-audit workflow, and Dependabot configuration.

## Critical repository exposure still requiring owner action

The untouched public `main` branch still contains several generated donation receipt PDFs and associated QR images under `backend/receipts/`. These files may contain donor personal or financial information. They were removed only from this security branch to preserve the live `main` branch and its auto-deploy boundary.

Until the deletion PR is merged, the files remain in the current public `main` tree. Even after merging, old Git commits can still contain the original files; fully purging them requires a coordinated Git history rewrite/force-push and may affect existing clones. Do not assume the exposure is resolved merely because the current branch tip no longer contains the files.

## Required production configuration before deployment

Set and verify these Render environment variables before deploying this branch:

- `ENVIRONMENT=production`
- `SESSION_SECRET_KEY`: a unique cryptographically random secret of at least 32 bytes.
- `ADMIN_USERNAME` and `ADMIN_PASSWORD`: valid admin credentials; never put real values in Git.
- `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`: the correct Razorpay environment keys.
- `PUBLIC_BASE_URL=https://shrikrishnaudhavmemorialtrust.org`

Do not copy real secrets into this file or GitHub.

## Items that still require external verification

1. GitHub Actions validation passed on branch commit `1d227e4ddb164f90a6dfa860c2df927b796e56c6`: Python compilation, FastAPI app import/route registration, 12 regression/integration tests, and pip-audit (`No known vulnerabilities found, 1 ignored`; the ignored Pillow advisory is documented below).
2. Run the app locally against a copy of the database; test login, logout, reset, uploads, contact/volunteer forms, donation order creation, payment verification, receipt download, and admin CRUD.
3. Test Razorpay in test mode with a real test order before production payment use.
4. Confirm current Render environment variables without exposing their values.
5. Confirm the database and uploaded receipt files have durable storage and tested backups.
6. Perform a read-only production smoke test after deployment approval.

## Known operational limitations

- Render Free uses an ephemeral filesystem. The current SQLite database, uploaded files, and generated receipt PDFs are not durable across restarts/redeploys. This branch does not solve that hosting limitation. Do not treat the app as production-safe for collecting donations or volunteer applications until durable database/file storage and backups are in place.
- Request throttling is in-process memory. It resets on restart and is not shared across multiple workers/instances. A shared persistent rate-limit store is needed for stronger enforcement.
- Random receipt URLs are bearer links. Anyone who obtains a link can view that donor's receipt; protect links and avoid sharing them publicly.
- Older predictable receipt URLs are no longer served by the public static mount. Existing old receipt links may stop working.
- ReportLab currently installs Pillow 13.0.0 transitively. pip-audit reports CVE-2026-137940, which is limited to explicit ImageMath integer division/modulo operations on specially crafted images. The application no longer decodes uploaded images and does not use ImageMath; CI ignores only this advisory while no fixed PyPI release is available. Recheck the advisory on every dependency update and remove the exception once a fixed release exists.
- File signature checks are not malware scanning. Do not upload files from untrusted sources without further scanning.
- No live Razorpay transaction, production database migration, penetration test, or external vulnerability scan has been performed by this branch-only change.

## Deployment boundary

The changes are isolated to this branch. Do not merge into `main`, deploy to Render, change Hostinger/DNS, or touch any other website until tests pass and the owner explicitly approves.
