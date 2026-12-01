//! Authentication.
//!
//! * Devices: `Authorization: Bearer <token>`. Tokens are 32 random bytes
//!   (base64url), shown once when created in the web app; only their SHA-256
//!   is stored (`device-tokens.json` in the data dir).
//! * People: a server-side session (random id in a `__Host-` HttpOnly,
//!   Secure, SameSite=Strict cookie; SHA-256 of the id stored with its owner
//!   and expiry). A session is created by either
//!   - login.east OIDC (authorization code + PKCE, exchanged by this server;
//!     the Ed25519 access token is verified against login's JWKS and its
//!     `sub` must be in the allowed-users list), when a client id is
//!     configured; or
//!   - an access key: created from a shell with `pacal-server access-key-add
//!     <label>`, printed once to that terminal, stored only as SHA-256.
//!     Entering it once on a phone creates a 30-day session. Rate-limited;
//!     revocable (`token-revoke <id>`). No plaintext secret is kept at rest.
//! * Browser requests that change state and WebSockets must carry an
//!   `Origin` equal to the public origin.

use base64::engine::general_purpose::URL_SAFE_NO_PAD as B64;
use base64::Engine;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub const COOKIE: &str = "__Host-pacal";
pub const PKCE_COOKIE: &str = "__Host-pacal-pkce";
pub const UI_SESSION_SECS: u64 = 30 * 24 * 3600;

pub fn now_s() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or(Duration::ZERO).as_secs()
}

pub fn random_token(bytes: usize) -> String {
    let mut b = vec![0u8; bytes];
    getrandom::fill(&mut b).expect("OS random source");
    B64.encode(b)
}

pub fn sha256_hex(s: &str) -> String {
    let d = Sha256::digest(s.as_bytes());
    d.iter().map(|b| format!("{b:02x}")).collect()
}

/// Constant-time equality for equal-length byte strings.
pub fn ct_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

fn write_private(path: &Path, data: &[u8]) -> std::io::Result<()> {
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, data)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(&tmp, std::fs::Permissions::from_mode(0o600));
    }
    std::fs::rename(&tmp, path)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DeviceToken {
    pub id: String,
    pub label: String,
    /// "device" (upload) or "access" (web app sign-in key).
    #[serde(default = "kind_device")]
    pub kind: String,
    pub sha256: String,
    pub created_s: u64,
    #[serde(default)]
    pub last_used_s: u64,
}

fn kind_device() -> String {
    "device".into()
}

#[derive(Clone, Debug, Serialize, Deserialize)]
struct UiSession {
    sha256: String,
    user: String,
    method: String,
    expires_s: u64,
}

pub struct Auth {
    dir: PathBuf,
    tokens: Mutex<Vec<DeviceToken>>,
    tokens_mtime: Mutex<Option<SystemTime>>,
    sessions: Mutex<Vec<UiSession>>,
    failures: Mutex<Vec<u64>>,
    pub dev_no_auth: bool,
    pub allowed_users: Vec<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct User {
    pub user: String,
    pub method: String,
}

impl Auth {
    pub fn load(dir: &Path, dev_no_auth: bool, allowed_users: Vec<String>) -> std::io::Result<Self> {
        std::fs::create_dir_all(dir)?;
        let tokens = std::fs::read(dir.join("device-tokens.json")).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default();
        let sessions: Vec<UiSession> = std::fs::read(dir.join("ui-sessions.json")).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default();
        let now = now_s();
        let sessions = sessions.into_iter().filter(|s| s.expires_s > now).collect();
        Ok(Self {
            dir: dir.to_path_buf(),
            tokens: Mutex::new(tokens),
            tokens_mtime: Mutex::new(std::fs::metadata(dir.join("device-tokens.json")).and_then(|m| m.modified()).ok()),
            sessions: Mutex::new(sessions),
            failures: Mutex::new(Vec::new()),
            dev_no_auth,
            allowed_users,
        })
    }

    fn save_tokens(&self, t: &[DeviceToken]) {
        let p = self.dir.join("device-tokens.json");
        if let Err(e) = write_private(&p, &serde_json::to_vec_pretty(t).unwrap()) {
            eprintln!("auth: saving device tokens failed: {e}");
        }
        *self.tokens_mtime.lock().unwrap() = std::fs::metadata(&p).and_then(|m| m.modified()).ok();
    }

    /// Pick up tokens added or revoked by `pacal-server token-add` / another instance.
    fn reload_tokens_if_changed(&self) {
        let p = self.dir.join("device-tokens.json");
        let m = std::fs::metadata(&p).and_then(|m| m.modified()).ok();
        let mut last = self.tokens_mtime.lock().unwrap();
        if m != *last {
            if let Some(t) = std::fs::read(&p).ok().and_then(|b| serde_json::from_slice::<Vec<DeviceToken>>(&b).ok()) {
                *self.tokens.lock().unwrap() = t;
            }
            *last = m;
        }
    }
    fn save_sessions(&self, s: &[UiSession]) {
        if let Err(e) = write_private(&self.dir.join("ui-sessions.json"), &serde_json::to_vec(s).unwrap()) {
            eprintln!("auth: saving ui sessions failed: {e}");
        }
    }

    /// Check a device bearer token; returns the token's label.
    pub fn device(&self, authorization: Option<&str>) -> Option<String> {
        let tok = authorization?.strip_prefix("Bearer ")?.trim();
        if tok.len() < 20 {
            return None;
        }
        let h = sha256_hex(tok);
        self.reload_tokens_if_changed();
        let mut ts = self.tokens.lock().unwrap();
        let now = now_s();
        let mut found = None;
        for t in ts.iter_mut() {
            if t.kind == "device" && ct_eq(t.sha256.as_bytes(), h.as_bytes()) {
                if now > t.last_used_s + 300 {
                    t.last_used_s = now;
                }
                found = Some(t.label.clone());
            }
        }
        found
    }

    pub fn create_token(&self, label: &str) -> (DeviceToken, String) {
        self.create(label, "device")
    }

    /// A web-app access key (sign-in secret), printed once by the CLI.
    pub fn create_access_key(&self, label: &str) -> (DeviceToken, String) {
        self.create(label, "access")
    }

    fn create(&self, label: &str, kind: &str) -> (DeviceToken, String) {
        self.reload_tokens_if_changed();
        let token = if kind == "access" {
            // Grouped for typing on a phone: 4 x 6 chars from an unambiguous alphabet (~118 bits).
            let alphabet = b"23456789abcdefghjkmnpqrstuvwxyz";
            let mut raw = [0u8; 24];
            getrandom::fill(&mut raw).expect("OS random source");
            let c: String = raw.iter().map(|b| alphabet[(*b as usize) % alphabet.len()] as char).collect();
            format!("{}-{}-{}-{}", &c[0..6], &c[6..12], &c[12..18], &c[18..24])
        } else {
            format!("pacal_{}", random_token(32))
        };
        let stored = if kind == "access" { normalize_code(&token) } else { token.clone() };
        let t = DeviceToken { id: random_token(6), label: label.chars().take(60).collect(), kind: kind.into(), sha256: sha256_hex(&stored), created_s: now_s(), last_used_s: 0 };
        let mut ts = self.tokens.lock().unwrap();
        ts.push(t.clone());
        self.save_tokens(&ts);
        (t, token)
    }

    pub fn list_tokens(&self) -> Vec<DeviceToken> {
        let ts = self.tokens.lock().unwrap();
        self.save_tokens(&ts); // persist last-used times
        ts.iter().map(|t| DeviceToken { sha256: String::new(), ..t.clone() }).collect()
    }

    pub fn revoke_token(&self, id: &str) -> bool {
        self.reload_tokens_if_changed();
        let mut ts = self.tokens.lock().unwrap();
        let n = ts.len();
        ts.retain(|t| t.id != id);
        let removed = ts.len() != n;
        if removed {
            self.save_tokens(&ts);
        }
        removed
    }

    pub fn user_from_cookie(&self, cookie_header: Option<&str>) -> Option<User> {
        if self.dev_no_auth {
            return Some(User { user: "dev".into(), method: "dev-no-auth".into() });
        }
        let id = cookie_value(cookie_header?, COOKIE)?;
        let h = sha256_hex(&id);
        let now = now_s();
        let user = {
            let ss = self.sessions.lock().unwrap();
            ss.iter().find(|s| s.expires_s > now && ct_eq(s.sha256.as_bytes(), h.as_bytes())).map(|s| User { user: s.user.clone(), method: s.method.clone() })?
        };
        // A session from an access key lives only as long as the key.
        if user.method == "access-key" {
            let key_id = user.user.strip_prefix("key:")?.split(':').next()?.to_string();
            self.reload_tokens_if_changed();
            if !self.tokens.lock().unwrap().iter().any(|t| t.kind == "access" && t.id == key_id) {
                return None;
            }
        }
        Some(user)
    }

    /// Create a UI session; returns the Set-Cookie value.
    pub fn new_session(&self, user: &str, method: &str) -> String {
        let id = random_token(32);
        let mut ss = self.sessions.lock().unwrap();
        let now = now_s();
        ss.retain(|s| s.expires_s > now);
        ss.push(UiSession { sha256: sha256_hex(&id), user: user.into(), method: method.into(), expires_s: now + UI_SESSION_SECS });
        self.save_sessions(&ss);
        format!("{COOKIE}={id}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={UI_SESSION_SECS}")
    }

    pub fn end_session(&self, cookie_header: Option<&str>) {
        if let Some(id) = cookie_header.and_then(|c| cookie_value(c, COOKIE)) {
            let h = sha256_hex(&id);
            let mut ss = self.sessions.lock().unwrap();
            ss.retain(|s| s.sha256 != h);
            self.save_sessions(&ss);
        }
    }

    /// Check a web-app access key (rate-limited: 10 failures per 10 minutes
    /// across all clients). Returns the key's label.
    pub fn check_access_key(&self, code: &str) -> Result<(String, String), &'static str> {
        let now = now_s();
        {
            let mut f = self.failures.lock().unwrap();
            f.retain(|&t| t + 600 > now);
            if f.len() >= 10 {
                return Err("too many attempts; wait 10 minutes");
            }
        }
        self.reload_tokens_if_changed();
        let h = sha256_hex(&normalize_code(code));
        let mut found = None;
        {
            let mut ts = self.tokens.lock().unwrap();
            for t in ts.iter_mut() {
                if t.kind == "access" && ct_eq(t.sha256.as_bytes(), h.as_bytes()) {
                    t.last_used_s = now;
                    found = Some((t.id.clone(), t.label.clone()));
                }
            }
            if found.is_some() {
                self.save_tokens(&ts);
            }
        }
        found.ok_or_else(|| {
            self.failures.lock().unwrap().push(now);
            "wrong access key"
        })
    }
}

fn normalize_code(c: &str) -> String {
    c.chars().filter(|ch| ch.is_ascii_alphanumeric()).map(|ch| ch.to_ascii_lowercase()).collect()
}

pub fn cookie_value(header: &str, name: &str) -> Option<String> {
    header.split(';').map(str::trim).find_map(|kv| kv.strip_prefix(name).and_then(|r| r.strip_prefix('=')).map(str::to_string))
}

// ---------------------------------------------------------------- OIDC

#[derive(Clone, Debug)]
pub struct Oidc {
    pub issuer: String,
    pub client_id: String,
    pub redirect_uri: String,
    pub audience: String,
}

pub struct Pkce {
    pub verifier: String,
    pub challenge: String,
    pub state: String,
}

pub fn new_pkce() -> Pkce {
    let verifier = random_token(32);
    let challenge = B64.encode(Sha256::digest(verifier.as_bytes()));
    Pkce { verifier, challenge, state: random_token(16) }
}

pub fn url_encode(s: &str) -> String {
    s.bytes()
        .map(|b| match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => (b as char).to_string(),
            _ => format!("%{b:02X}"),
        })
        .collect()
}

impl Oidc {
    pub fn authorize_url(&self, p: &Pkce) -> String {
        format!(
            "{}/authorize?response_type=code&client_id={}&redirect_uri={}&state={}&code_challenge={}&code_challenge_method=S256&scope=openid",
            self.issuer,
            url_encode(&self.client_id),
            url_encode(&self.redirect_uri),
            url_encode(&p.state),
            url_encode(&p.challenge)
        )
    }

    /// Exchange the code (blocking; call from spawn_blocking) and verify the
    /// access token. Returns the user's `sub`.
    pub fn exchange(&self, code: &str, verifier: &str) -> Result<String, String> {
        let agent: ureq::Agent = ureq::Agent::config_builder().timeout_global(Some(Duration::from_secs(10))).http_status_as_error(false).build().into();
        let mut resp = agent
            .post(&format!("{}/token", self.issuer))
            .send_form([
                ("grant_type", "authorization_code"),
                ("code", code),
                ("redirect_uri", self.redirect_uri.as_str()),
                ("client_id", self.client_id.as_str()),
                ("code_verifier", verifier),
            ])
            .map_err(|e| format!("token request: {e}"))?;
        let status = resp.status().as_u16();
        let body: serde_json::Value = resp.body_mut().read_json().map_err(|e| format!("token response ({status}): {e}"))?;
        let token = body.get("access_token").and_then(|v| v.as_str()).ok_or(format!("no access_token ({status})"))?;
        let mut jw = agent.get(&format!("{}/.well-known/jwks.json", self.issuer)).call().map_err(|e| format!("jwks: {e}"))?;
        let jwks: serde_json::Value = jw.body_mut().read_json().map_err(|e| format!("jwks: {e}"))?;
        verify_jwt(token, &jwks, &self.issuer, &self.audience)
    }
}

/// Verify an EdDSA (Ed25519) JWT against a JWKS; returns `sub`.
pub fn verify_jwt(token: &str, jwks: &serde_json::Value, issuer: &str, audience: &str) -> Result<String, String> {
    use ed25519_dalek::{Signature, Verifier, VerifyingKey};
    let parts: Vec<&str> = token.split('.').collect();
    if parts.len() != 3 {
        return Err("malformed token".into());
    }
    let header: serde_json::Value = serde_json::from_slice(&B64.decode(parts[0]).map_err(|_| "bad header")?).map_err(|_| "bad header")?;
    if header.get("alg").and_then(|v| v.as_str()) != Some("EdDSA") {
        return Err("unexpected alg".into());
    }
    let kid = header.get("kid").and_then(|v| v.as_str());
    let keys = jwks.get("keys").and_then(|k| k.as_array()).ok_or("no keys")?;
    let sig = Signature::from_slice(&B64.decode(parts[2]).map_err(|_| "bad signature")?).map_err(|_| "bad signature")?;
    let signed = format!("{}.{}", parts[0], parts[1]);
    let mut ok = false;
    for k in keys {
        if k.get("kty").and_then(|v| v.as_str()) != Some("OKP") || k.get("crv").and_then(|v| v.as_str()) != Some("Ed25519") {
            continue;
        }
        if let (Some(want), Some(have)) = (kid, k.get("kid").and_then(|v| v.as_str())) {
            if want != have {
                continue;
            }
        }
        let Some(x) = k.get("x").and_then(|v| v.as_str()).and_then(|x| B64.decode(x).ok()) else { continue };
        let Ok(bytes) = <[u8; 32]>::try_from(x.as_slice()) else { continue };
        let Ok(vk) = VerifyingKey::from_bytes(&bytes) else { continue };
        if vk.verify(signed.as_bytes(), &sig).is_ok() {
            ok = true;
            break;
        }
    }
    if !ok {
        return Err("signature not valid for any login key".into());
    }
    let claims: serde_json::Value = serde_json::from_slice(&B64.decode(parts[1]).map_err(|_| "bad claims")?).map_err(|_| "bad claims")?;
    let now = now_s() as i64;
    if claims.get("iss").and_then(|v| v.as_str()) != Some(issuer) {
        return Err("wrong issuer".into());
    }
    let aud_ok = match claims.get("aud") {
        Some(serde_json::Value::String(a)) => a == audience,
        Some(serde_json::Value::Array(a)) => a.iter().any(|v| v.as_str() == Some(audience)),
        _ => false,
    };
    if !aud_ok {
        return Err("wrong audience".into());
    }
    if claims.get("exp").and_then(|v| v.as_i64()).map_or(true, |e| e < now - 30) {
        return Err("token expired".into());
    }
    claims.get("sub").and_then(|v| v.as_str()).map(str::to_string).ok_or("no sub".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use ed25519_dalek::{Signer, SigningKey};

    #[test]
    fn jwt_verification() {
        let sk = SigningKey::from_bytes(&[7u8; 32]);
        let x = B64.encode(sk.verifying_key().to_bytes());
        let jwks = serde_json::json!({"keys":[{"kty":"OKP","crv":"Ed25519","x":x,"kid":"k1"}]});
        let mk = |claims: serde_json::Value| {
            let h = B64.encode(serde_json::to_vec(&serde_json::json!({"alg":"EdDSA","kid":"k1"})).unwrap());
            let c = B64.encode(serde_json::to_vec(&claims).unwrap());
            let sig = sk.sign(format!("{h}.{c}").as_bytes());
            format!("{h}.{c}.{}", B64.encode(sig.to_bytes()))
        };
        let good = mk(serde_json::json!({"iss":"https://login","aud":"app.east","sub":"u1","exp": now_s() + 600}));
        assert_eq!(verify_jwt(&good, &jwks, "https://login", "app.east").unwrap(), "u1");
        assert!(verify_jwt(&good, &jwks, "https://login", "other").is_err());
        let expired = mk(serde_json::json!({"iss":"https://login","aud":"app.east","sub":"u1","exp": 1}));
        assert!(verify_jwt(&expired, &jwks, "https://login", "app.east").is_err());
        let mut tampered = good.clone();
        tampered.insert(good.find('.').unwrap() + 3, 'A');
        assert!(verify_jwt(&tampered, &jwks, "https://login", "app.east").is_err());
    }

    #[test]
    fn tokens_and_access_keys() {
        let dir = std::env::temp_dir().join(format!("pacal-auth-test-{}", random_token(4)));
        let a = Auth::load(&dir, false, vec![]).unwrap();
        let (t, plain) = a.create_token("sim");
        assert_eq!(a.device(Some(&format!("Bearer {plain}"))).as_deref(), Some("sim"));
        assert!(a.device(Some("Bearer pacal_wrongwrongwrongwrongwrong")).is_none());
        assert!(a.device(None).is_none());
        assert!(a.revoke_token(&t.id));
        assert!(a.device(Some(&format!("Bearer {plain}"))).is_none());
        let (_k, key) = a.create_access_key("phone");
        assert!(a.device(Some(&format!("Bearer {key}"))).is_none(), "access key must not upload");
        assert!(a.check_access_key("nope").is_err());
        let (kid, label) = a.check_access_key(&key.to_uppercase().replace('-', " ")).unwrap();
        assert_eq!(label, "phone");
        let c = a.new_session(&format!("key:{kid}:{label}"), "access-key");
        let cid = c.split(';').next().unwrap().to_string();
        assert!(a.user_from_cookie(Some(&cid)).is_some());
        assert!(a.revoke_token(&kid));
        assert!(a.user_from_cookie(Some(&cid)).is_none(), "revoking the key ends its sessions");
        assert!(a.check_access_key(&plain).is_err(), "device token must not sign in");
        let cookie = a.new_session("owner", "test");
        let id = cookie.split(';').next().unwrap();
        assert_eq!(a.user_from_cookie(Some(&format!("x=1; {id}"))).unwrap().user, "owner");
        let _ = std::fs::remove_dir_all(&dir);
    }
}
