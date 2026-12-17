# Security review

- Passwords use Argon2. Session cookies are opaque, HTTP-only, SameSite Strict, and backed by expiring token hashes. Use `TALLYVRO_SECURE_COOKIES=1` behind HTTPS. Local Compose uses HTTP and loopback bindings.
- Login attempts use a database-backed IP bucket. The bundled demo login is intended for one local operator. Provisioning, account lifecycle, shared membership, and distributed per-user rate limits require further work before broader deployment.
- Queries bind values, and merchant scope is checked again on direct run, case, job, evidence, conversation and passage IDs. Integration tests exercise access from a separate user. PostgreSQL ownership is enforced at the application layer.
- Uploads store data under generated names. CSV and document size limits, canonical field checks, and safe frontend rendering keep source content separated from execution. The Compose reverse proxy limits request body size. Native FastAPI multipart parsing can spool request content before the endpoint's file-size check.
- Mutating browser requests check their Origin. Production deployments should explicitly configure origins, HTTPS, firewall rules, storage access, backup/restore, monitoring and secret management. Keep local defaults off public interfaces.
- Evidence export guards common spreadsheet formula prefixes. Uploaded files and notes can retain confidential information, so restrict filesystem and DB access and set a retention policy.
- The review covered application design and selected automated behavior. Network configuration, live credentials, a formal penetration test, and full deployment hardening remain outside this verification.
