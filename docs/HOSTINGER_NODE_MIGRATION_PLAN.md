# Hostinger Node.js Migration Plan

## Target deployment

- Hosting: existing Hostinger Web Hosting subscription (50 website slots; 50 GB disk; 3 GB RAM; 2 CPU cores).
- Runtime: Node.js 22 LTS (supported by the supplied Hostinger plan details).
- Backend: Express.js.
- Database: Hostinger MySQL.
- Source/deployment: GitHub branch `production-readiness` connected through Hostinger Git deployment.
- Domain: `shrikrishnaudhavmemorialtrust.org`.

## Current repository assessment

The existing application is a FastAPI + SQLAlchemy + SQLite application. It is not directly executable as a Node.js Web App. A GitHub connection only transfers source code; it does not translate or run Python code.

### Existing functionality identified

- Public pages: home, about, mission, objectives, donate, contact, privacy, terms, refund, disclaimer, child protection, financial transparency.
- Dynamic content: events, projects, gallery, news and team members.
- Forms: contact submission and volunteer registration.
- Admin: login, password reset, dashboard, donations, contacts, volunteers, documents, events, team members and audit records.
- Payments: Razorpay order creation and payment verification.
- Receipts: PDF receipt generation and QR image generation.
- Data entities: events, projects, gallery images, news, contacts, donations, team members, volunteers, documents, audit logs and admin users.

## Required migration work

1. Build an Express application with explicit route modules and server-side session handling.
2. Create a MySQL schema and versioned migrations for all current SQLAlchemy entities.
3. Port public routes and server-rendered templates while preserving the current design and URLs.
4. Port admin authentication, role checks, rate limiting, password reset, audit logging, uploads and CRUD operations.
5. Port Razorpay order creation and payment verification using server-side credentials.
6. Add payment idempotency and verify the Razorpay order/payment amount and currency against the server-created order before recording a donation.
7. Port PDF receipt generation and QR verification. Keep receipts outside the public web root and expose them only through an authorized download route.
8. Add production configuration, secure cookies, CSRF protection, upload validation, security headers, logging and health checks.
9. Add automated tests and a deployment guide for Hostinger.

## Critical issues discovered in the current Python implementation

- Donation email and PDF templates make unconditional Section 80G claims and contain PAN/80G registration values that appear to be placeholders. Remove these claims and identifiers unless the Trust supplies documentary proof of valid approval and correct details. Issue a generic donation acknowledgement meanwhile.
- The payment verification flow trusts the amount supplied by the browser after signature verification; the server must fetch/validate the Razorpay payment and compare it with the stored order amount/currency.
- The payment result returns a `receipt` property, while the email code reads `receipt_url`, so the receipt link is inconsistent.
- The admin creation route logs credentials. Passwords and temporary credentials must never be written to logs.
- Existing SQLite migration logic is SQLite-specific and cannot be reused as a MySQL migration.
- Uploaded documents and generated receipts must not be committed to Git or placed in a publicly browsable directory.
- Admin state-changing actions should use POST + CSRF protection, not state-changing GET links.

## Deployment safety

- Work only on `production-readiness`; do not modify `main` during migration.
- Do not change DNS, remove WordPress, or replace the current live document root during development.
- Keep production secrets in Hostinger environment variables; never commit `.env`, Razorpay secrets, database passwords, session secrets or real donor data.
- Back up the current website and database before cutover.
- Test on a temporary Hostinger URL/subdomain before connecting the root domain.
- Do not enable live Razorpay payments until test-mode payment verification and receipt tests pass.

## Release acceptance criteria

- All existing public routes render and navigation links resolve.
- Contact and volunteer forms persist data and provide safe feedback.
- Admin authentication, reset flow, authorization and audit logs work.
- All admin CRUD pages work with MySQL.
- Razorpay test payments are verified server-side, duplicate callbacks do not create duplicate donations, and the stored amount matches the verified payment.
- Receipts are accurate generic acknowledgements unless valid 80G documentation is supplied.
- Uploads are restricted by type and size and cannot execute as scripts.
- HTTPS, secure cookies, CSRF protection, rate limits, backups and health checks are verified.
- A staging deployment passes smoke tests before production cutover.

## Items requiring owner-provided confirmation before production

- Correct Trust PAN and registration details, if they are to appear publicly or on receipts.
- Whether the Trust currently holds a valid 80G approval; do not assume it does.
- Verified donation bank/UPI details.
- Correct official contact phone, postal PIN code and email.
- Razorpay live credentials must be entered privately in Hostinger, never in GitHub or chat.
