---
name: secure-coding-and-appsec
description: Application security principles, vulnerability mitigation, and secure coding standards adhering to OWASP Top 10, CWE, and NIST guidelines. Use whenever designing, implementing, refactoring, or reviewing authentication, authorization, cryptography, input validation, API security, secrets management, CORS, CSP, or security-critical code.
---

# Secure Coding & Application Security Rules

## 0. Precedence & Core Principles
1. Compliance and security constraints supersede convenience and performance optimizations.
2. **Core Tenets**:
   - **Defense in Depth**: Implement validation and access control at multiple independent layers (edge, gateway, application service, database).
   - **Least Privilege**: Grant only the minimal permissions required for a service, database role, or user token to perform its task.
   - **Fail Secure / Fail Closed**: When an error, timeout, or ambiguity occurs, deny access and terminate the operation safely.
   - **Zero Trust**: Validate every request, token, and parameter explicitly, regardless of whether it originates internally or externally.

## 1. Broken Access Control & IDOR Prevention (OWASP #1)
- **Every Endpoint Requires Authorization**: Never rely on obscurity, hidden endpoints, or UI concealment. Enforce authorization checks in the application and database query.
- **Insecure Direct Object References (IDOR)**:
  - Never trust resource IDs passed in URLs (`/api/documents/{doc_id}`) or payload bodies without verifying ownership.
  - Always enforce tenant/user scoping directly in the SQL/ORM query:
    ```sql
    -- Correct: Scoped by authenticated user/tenant
    SELECT * FROM documents WHERE id = :doc_id AND organization_id = :current_user_org_id;
    ```
  - If a resource does not belong to the requesting tenant, return `404 Not Found` (to avoid leaking resource existence) or `403 Forbidden`.
- **Role-Based & Attribute-Based Access Control (RBAC/ABAC)**:
  - Check permissions explicitly in backend middleware, dependencies, or service methods:
    `check_permission(user=current_user, permission="invoices:delete", resource=invoice)`.

## 2. Authentication, Tokens & Credential Hygiene
- **Password Storage**:
  - Use **Argon2id** (preferred) or **bcrypt** (work factor $\ge 12$).
  - Never use MD5, SHA-1, SHA-256, or plain unsalted hashes for password storage.
- **Token Lifecycle (JWT / OAuth2)**:
  - Keep access tokens short-lived (5 to 15 minutes).
  - Use cryptographically signed tokens (`RS256`, `ES256`, or `EdDSA` using asymmetric keypairs, or `HS256` with high-entropy $\ge 256$-bit secrets).
  - Always validate `exp`, `iss`, `aud`, and `nbf` claims. Reject `alg: "none"`.
  - Refresh tokens must be stored securely (hashed in database or Redis) and rotated on every single use (refresh token rotation with reuse detection).
- **Session & Cookie Security**:
  - Always set cookie flags: `HttpOnly; Secure; SameSite=Lax` (or `SameSite=Strict`).
- **Timing Attack Defense**:
  - Use constant-time comparison when verifying secrets, tokens, or webhook signatures:
    ```python
    import secrets

    is_valid = secrets.compare_digest(provided_signature, expected_signature)
    ```

## 3. Injection Prevention (SQL, Command, Template)
- **SQL / NoSQL Injection**:
  - Use parameterized queries or ORM abstractions 100% of the time.
  - **Forbidden**: `f"SELECT * FROM users WHERE email = '{email}'"` or `cursor.execute("... %s" % val)`.
  - **Required**: `cursor.execute("SELECT * FROM users WHERE email = %s", [email])`.
- **Command Injection**:
  - Avoid spawning OS shell processes.
  - When subprocesses are unavoidable, pass arguments as a list and disable shell interpolation:
    ```python
    # Secure: shell=False with argument array
    subprocess.run(["tar", "-xzf", safe_filename, "-C", target_dir], shell=False, check=True)
    ```
  - Never use `os.system()`, `eval()`, `exec()`, or `subprocess.run(f"...", shell=True)`.
- **Unsafe Deserialization**:
  - Never deserialize untrusted data with Python `pickle`, `marshal`, or `yaml.load(..., Loader=Loader)`. Use `yaml.safe_load()` or standard JSON parsers.

## 4. Input Validation & File System Safety
- **Strict Schema Validation**:
  - Validate all inputs using strict type schemas (Pydantic v2, Marshmallow, Zod). Reject extraneous unknown fields when receiving sensitive payloads.
- **Path Traversal Defense**:
  - When reading or writing user-specified filenames, resolve the absolute path and verify it remains contained within the designated base directory:
    ```python
    from pathlib import Path

    base_dir = Path("/var/app/uploads").resolve()
    target_path = (base_dir / filename).resolve()
    if not target_path.is_relative_to(base_dir):
        raise SecurityException("Path traversal attempt detected")
    ```

## 5. SSRF (Server-Side Request Forgery) Prevention
When fetching URLs provided by users or webhooks:
- Parse the URL and validate the scheme (`http`, `https` only).
- Resolve the target domain IP address via DNS.
- Reject requests resolving to:
  - Loopback addresses (`127.0.0.1`, `::1`, `localhost`)
  - RFC 1918 private network spaces (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`)
  - Cloud metadata services (`169.254.169.254`, `metadata.google.internal`)
  - Link-local addresses (`169.254.0.0/16`)

## 6. Cryptography & Secrets Management
- **Symmetric Encryption**: Use authenticated encryption algorithms: `AES-256-GCM` or `ChaCha20-Poly1305`. Never use `AES-ECB` or unauthenticated `AES-CBC`.
- **Secure Randomness**: Always use OS-backed cryptographically secure pseudo-random generators (`secrets.token_bytes(32)`, `secrets.token_urlsafe(32)`). Never use `random.random()`.
- **Secrets Hygiene**:
  - Zero hardcoded secrets, passwords, or encryption keys in source code.
  - Pass secrets via environment variables or secret vaults (AWS Secrets Manager, GCP Secret Manager, HashiCorp Vault).
  - Use `.dockerignore`, `.gitignore`, and secret scanners (`gitleaks`, `trufflehog`) in CI pipelines.

## 7. Security Headers & CORS Configuration
- **HTTP Security Headers**:
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload`
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Content-Security-Policy: default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none';`
  - `Referrer-Policy: strict-origin-when-cross-origin`
- **CORS (Cross-Origin Resource Sharing)**:
  - Whitelist specific, trusted origins (e.g. `https://app.example.com`).
  - Never allow wildcard `Access-Control-Allow-Origin: *` when `Access-Control-Allow-Credentials: true`.

## 8. Security Audit Checklist
- [ ] Every endpoint has authentication and explicit permission checks.
- [ ] Database queries enforce tenant/user boundary (`WHERE tenant_id = :id`).
- [ ] All database queries parameterized; zero string formatting in SQL.
- [ ] Passwords hashed with Argon2id or bcrypt.
- [ ] Tokens stored in `HttpOnly; Secure; SameSite` cookies or short-lived memory.
- [ ] `secrets.compare_digest()` used for secret/signature comparisons.
- [ ] Subprocesses use `shell=False` with argument lists.
- [ ] Path inputs validated against traversal via `.resolve().is_relative_to()`.
- [ ] SSRF defenses block private IP ranges and cloud metadata endpoints.
- [ ] Security headers and strict CORS configuration enabled.
- [ ] Zero hardcoded secrets; linters (`bandit`, `ruff check`, `trivy`) pass clean.
