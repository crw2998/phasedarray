//! Remote start/stop from the web app, piggybacked on the telemetry POST.
//!
//! The `/api/ingest/status` response is `{"ok":true,"server_us":...}`. If a
//! command is pending, it also carries `"cmd":{"id":<u64>,"name":"start"|"stop"}`,
//! where `id` is the server's wall-clock ms (monotonic across server restarts).
//! The device runs a command once, when its id is above the last id it ran this
//! boot, and reports `cmd_ack` (that id) and `cmd_result` in every telemetry
//! body. Only `start` and `stop` exist; anything else is acked as
//! "unknown command" and not run.
//!
//! The parser is a small, strict JSON reader with a depth limit. Malformed
//! input yields `None` and never panics.

/// A command from the server.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cmd {
    pub id: u64,
    pub name: String,
}

/// Largest response the firmware parses (bytes).
pub const MAX_RESPONSE: usize = 512;
const MAX_DEPTH: usize = 8;
const MAX_NAME: usize = 32;

#[derive(Debug, PartialEq)]
enum J {
    Null,
    Bool,
    /// Non-negative integer that fits u64.
    UInt(u64),
    /// Any other number (negative, fraction, exponent, too large).
    OtherNum,
    Str(String),
    Arr,
    Obj(Vec<(String, J)>),
}

struct P<'a> {
    b: &'a [u8],
    i: usize,
}

impl P<'_> {
    fn ws(&mut self) {
        while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\n' | b'\r') {
            self.i += 1;
        }
    }
    fn peek(&self) -> Option<u8> {
        self.b.get(self.i).copied()
    }
    fn eat(&mut self, c: u8) -> Option<()> {
        (self.peek()? == c).then(|| self.i += 1)
    }
    fn lit(&mut self, s: &[u8]) -> Option<()> {
        (self.b.get(self.i..self.i + s.len())? == s).then(|| self.i += s.len())
    }
    fn value(&mut self, depth: usize) -> Option<J> {
        if depth > MAX_DEPTH {
            return None;
        }
        self.ws();
        match self.peek()? {
            b'{' => {
                self.i += 1;
                let mut v = Vec::new();
                self.ws();
                if self.eat(b'}').is_some() {
                    return Some(J::Obj(v));
                }
                loop {
                    self.ws();
                    let k = self.string()?;
                    self.ws();
                    self.eat(b':')?;
                    let x = self.value(depth + 1)?;
                    v.push((k, x));
                    self.ws();
                    match self.peek()? {
                        b',' => self.i += 1,
                        b'}' => {
                            self.i += 1;
                            return Some(J::Obj(v));
                        }
                        _ => return None,
                    }
                }
            }
            b'[' => {
                self.i += 1;
                self.ws();
                if self.eat(b']').is_some() {
                    return Some(J::Arr);
                }
                loop {
                    self.value(depth + 1)?;
                    self.ws();
                    match self.peek()? {
                        b',' => self.i += 1,
                        b']' => {
                            self.i += 1;
                            return Some(J::Arr);
                        }
                        _ => return None,
                    }
                }
            }
            b'"' => self.string().map(J::Str),
            b't' => self.lit(b"true").map(|_| J::Bool),
            b'f' => self.lit(b"false").map(|_| J::Bool),
            b'n' => self.lit(b"null").map(|_| J::Null),
            b'-' | b'0'..=b'9' => self.number(),
            _ => None,
        }
    }
    fn number(&mut self) -> Option<J> {
        let start = self.i;
        let neg = self.eat(b'-').is_some();
        let int_start = self.i;
        while matches!(self.peek(), Some(b'0'..=b'9')) {
            self.i += 1;
        }
        let digits = &self.b[int_start..self.i];
        if digits.is_empty() || (digits.len() > 1 && digits[0] == b'0') {
            return None;
        }
        let mut other = neg;
        if self.eat(b'.').is_some() {
            other = true;
            let s = self.i;
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.i += 1;
            }
            if self.i == s {
                return None;
            }
        }
        if matches!(self.peek(), Some(b'e' | b'E')) {
            other = true;
            self.i += 1;
            if matches!(self.peek(), Some(b'+' | b'-')) {
                self.i += 1;
            }
            let s = self.i;
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.i += 1;
            }
            if self.i == s {
                return None;
            }
        }
        if other {
            return Some(J::OtherNum);
        }
        let text = std::str::from_utf8(&self.b[start..self.i]).ok()?;
        Some(text.parse::<u64>().map(J::UInt).unwrap_or(J::OtherNum))
    }
    fn string(&mut self) -> Option<String> {
        self.eat(b'"')?;
        let mut out = Vec::new();
        loop {
            let c = self.peek()?;
            self.i += 1;
            match c {
                b'"' => return String::from_utf8(out).ok(),
                b'\\' => {
                    let e = self.peek()?;
                    self.i += 1;
                    match e {
                        b'"' | b'\\' | b'/' => out.push(e),
                        b'b' => out.push(8),
                        b'f' => out.push(12),
                        b'n' => out.push(b'\n'),
                        b'r' => out.push(b'\r'),
                        b't' => out.push(b'\t'),
                        b'u' => {
                            let h = std::str::from_utf8(self.b.get(self.i..self.i + 4)?).ok()?;
                            let cp = u32::from_str_radix(h, 16).ok()?;
                            self.i += 4;
                            // Surrogates are not needed here: replace them.
                            let ch = char::from_u32(cp).unwrap_or('\u{fffd}');
                            let mut buf = [0u8; 4];
                            out.extend_from_slice(ch.encode_utf8(&mut buf).as_bytes());
                        }
                        _ => return None,
                    }
                }
                0..=0x1f => return None,
                _ => out.push(c),
            }
        }
    }
}

fn parse(body: &[u8]) -> Option<J> {
    if body.len() > MAX_RESPONSE {
        return None;
    }
    let mut p = P { b: body, i: 0 };
    let v = p.value(0)?;
    p.ws();
    (p.i == body.len()).then_some(v)
}

/// The pending command in a telemetry response, if any (None for no
/// command, or anything malformed).
pub fn parse_cmd(body: &[u8]) -> Option<Cmd> {
    let J::Obj(top) = parse(body)? else { return None };
    let (_, J::Obj(cmd)) = top.iter().find(|(k, _)| k == "cmd")? else { return None };
    let id = match cmd.iter().find(|(k, _)| k == "id")? {
        (_, J::UInt(id)) if *id > 0 => *id,
        _ => return None,
    };
    let name = match cmd.iter().find(|(k, _)| k == "name")? {
        (_, J::Str(s)) if !s.is_empty() && s.len() <= MAX_NAME => s.clone(),
        _ => return None,
    };
    Some(Cmd { id, name })
}

/// A text frame from the server on the WebSocket uplink (0.3.0).
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ServerMsg {
    /// The server holds `boot_id`/`epoch` up to `end_frame`: free those
    /// ring slots.
    Ack { boot_id: u32, epoch: u32, end_frame: u64 },
    /// Remote start/stop, as in the telemetry response.
    Cmd(Cmd),
    /// The server refused this packet: drop it, count it.
    Reject { boot_id: u32, epoch: u32, first_frame: u64, reason: String },
}

fn field<'a>(obj: &'a [(String, J)], k: &str) -> Option<&'a J> {
    obj.iter().find(|(key, _)| key == k).map(|(_, v)| v)
}

fn uint(obj: &[(String, J)], k: &str) -> Option<u64> {
    match field(obj, k)? {
        J::UInt(v) => Some(*v),
        _ => None,
    }
}

fn u32_field(obj: &[(String, J)], k: &str) -> Option<u32> {
    u32::try_from(uint(obj, k)?).ok()
}

/// Parse a server text frame (`{"t":"ack"|"cmd"|"reject",...}`); None for
/// anything else or malformed.
pub fn parse_server_msg(text: &[u8]) -> Option<ServerMsg> {
    let J::Obj(o) = parse(text)? else { return None };
    let J::Str(t) = field(&o, "t")? else { return None };
    match t.as_str() {
        "ack" => Some(ServerMsg::Ack { boot_id: u32_field(&o, "boot_id")?, epoch: u32_field(&o, "epoch")?, end_frame: uint(&o, "end_frame")? }),
        "cmd" => {
            let id = uint(&o, "id").filter(|&id| id > 0)?;
            let J::Str(name) = field(&o, "name")? else { return None };
            (!name.is_empty() && name.len() <= MAX_NAME).then(|| ServerMsg::Cmd(Cmd { id, name: name.clone() }))
        }
        "reject" => {
            let reason = match field(&o, "reason") {
                Some(J::Str(r)) => r.chars().take(120).collect(),
                _ => String::new(),
            };
            Some(ServerMsg::Reject { boot_id: u32_field(&o, "boot_id")?, epoch: u32_field(&o, "epoch")?, first_frame: uint(&o, "first_frame")?, reason })
        }
        _ => None,
    }
}

/// What the firmware does for a new command.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Start,
    Stop,
    /// Not run; acked with "unknown command".
    Unknown,
}

/// Dedupe state: the last command id run this boot (RAM only).
#[derive(Default, Debug)]
pub struct Remote {
    last_id: u64,
    result: Option<&'static str>,
}

impl Remote {
    /// The action to take for `cmd`, or None if it was already handled (id
    /// not above the last one). A new id is acked whether or not it is known.
    pub fn accept(&mut self, cmd: &Cmd) -> Option<Action> {
        if cmd.id <= self.last_id {
            return None;
        }
        self.last_id = cmd.id;
        let a = match cmd.name.as_str() {
            "start" => Action::Start,
            "stop" => Action::Stop,
            _ => Action::Unknown,
        };
        self.result = Some(if a == Action::Unknown { "unknown command" } else { "ok" });
        Some(a)
    }

    /// `cmd_ack` for telemetry: the last id run this boot, 0 if none.
    pub fn ack(&self) -> u64 {
        self.last_id
    }

    /// `cmd_result` for that command.
    pub fn result(&self) -> Option<&'static str> {
        self.result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cmd(s: &str) -> Option<Cmd> {
        parse_cmd(s.as_bytes())
    }

    #[test]
    fn parses_commands_and_ignores_the_rest() {
        assert_eq!(cmd(r#"{"ok":true,"server_us":1733100000000000}"#), None);
        assert_eq!(
            cmd(r#"{"ok":true,"server_us":1733100000000000,"cmd":{"id":1733100000123,"name":"start"}}"#),
            Some(Cmd { id: 1733100000123, name: "start".into() })
        );
        // Order, whitespace, extra fields, nested values, escapes.
        assert_eq!(
            cmd("{ \"cmd\" : { \"name\" : \"st\\u006fp\", \"x\":[1,{\"y\":null}], \"id\" : 42 } ,\n \"ok\":true, \"v\":-1.5e3 }"),
            Some(Cmd { id: 42, name: "stop".into() })
        );
        // Unknown names still parse (the firmware acks them, does not run them).
        assert_eq!(cmd(r#"{"cmd":{"id":7,"name":"reboot"}}"#).unwrap().name, "reboot");
    }

    #[test]
    fn malformed_input_is_ignored_without_panic() {
        let bad = [
            "",
            "{",
            "{\"cmd\":{\"id\":5,\"name\":\"start\"}",           // truncated
            "{\"cmd\":{\"id\":5,\"name\":\"start\"}} trailing", // trailing junk
            "[{\"cmd\":{\"id\":5,\"name\":\"start\"}}]",       // not an object
            "{\"cmd\":{\"id\":-5,\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":5.0,\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":0,\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":\"5\",\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":99999999999999999999999,\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":05,\"name\":\"start\"}}",
            "{\"cmd\":{\"name\":\"start\"}}",
            "{\"cmd\":{\"id\":5}}",
            "{\"cmd\":{\"id\":5,\"name\":\"\"}}",
            "{\"cmd\":{\"id\":5,\"name\":7}}",
            "{\"cmd\":\"start\"}",
            "{\"cmd\":{\"id\":5,\"name\":\"st\nart\"}}",
            "{\"cmd\":{\"id\":5,\"name\":\"\\x\"}}",
            "{\"cmd\":{\"id\":5,\"name\":\"\\u12\"}}",
            "{'cmd':{'id':5,'name':'start'}}",
        ];
        for b in bad {
            assert_eq!(cmd(b), None, "{b}");
        }
        // Deep nesting and oversize bodies.
        let deep = format!("{{\"a\":{}1{}, \"cmd\":{{\"id\":5,\"name\":\"start\"}}}}", "[".repeat(50), "]".repeat(50));
        assert_eq!(cmd(&deep), None);
        let big = format!("{{\"pad\":\"{}\",\"cmd\":{{\"id\":5,\"name\":\"start\"}}}}", "x".repeat(600));
        assert_eq!(cmd(&big), None);
        // Pseudo-random bytes and every truncation of a valid body.
        let good = br#"{"ok":true,"server_us":17,"cmd":{"id":9,"name":"stop"}}"#;
        for n in 0..good.len() {
            assert_eq!(parse_cmd(&good[..n]), None);
        }
        let alphabet: &[u8] = b"{}[]\":,0123456789-.eE+truefalsnul\\u cmdidnamestartop";
        let mut seed = 1u64;
        for _ in 0..20_000 {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            let len = ((seed >> 40) % 64) as usize;
            let mut v = Vec::with_capacity(len);
            for _ in 0..len {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                v.push(alphabet[(seed >> 33) as usize % alphabet.len()]);
            }
            let _ = parse_cmd(&v);
        }
    }

    #[test]
    fn websocket_server_messages() {
        let m = |s: &str| parse_server_msg(s.as_bytes());
        assert_eq!(
            m(r#"{"t":"ack","boot_id":3069832253,"epoch":0,"end_frame":123840}"#),
            Some(ServerMsg::Ack { boot_id: 3069832253, epoch: 0, end_frame: 123840 })
        );
        assert_eq!(m(r#"{"t":"cmd","id":1733200000000,"name":"stop"}"#), Some(ServerMsg::Cmd(Cmd { id: 1733200000000, name: "stop".into() })));
        assert_eq!(
            m(r#"{"t":"reject","boot_id":1,"epoch":2,"first_frame":960,"reason":"packet: Crc"}"#),
            Some(ServerMsg::Reject { boot_id: 1, epoch: 2, first_frame: 960, reason: "packet: Crc".into() })
        );
        // Reason optional; extra fields ignored.
        assert!(matches!(m(r#"{"t":"reject","boot_id":1,"epoch":2,"first_frame":0,"x":[1]}"#), Some(ServerMsg::Reject { .. })));
        for bad in [
            r#"{"t":"ack","boot_id":4294967296,"epoch":0,"end_frame":1}"#, // boot_id > u32
            r#"{"t":"ack","boot_id":1,"epoch":-1,"end_frame":1}"#,
            r#"{"t":"ack","boot_id":1,"epoch":0}"#,
            r#"{"t":"cmd","id":0,"name":"start"}"#,
            r#"{"t":"cmd","id":5}"#,
            r#"{"t":"hello"}"#,
            r#"{"ack":true}"#,
            r#"["t","ack"]"#,
            "",
            "{\"t\":\"ack\"",
        ] {
            assert_eq!(m(bad), None, "{bad}");
        }
    }

    #[test]
    fn runs_each_command_once_in_id_order() {
        let mut r = Remote::default();
        assert_eq!((r.ack(), r.result()), (0, None));
        let start = Cmd { id: 100, name: "start".into() };
        assert_eq!(r.accept(&start), Some(Action::Start));
        assert_eq!((r.ack(), r.result()), (100, Some("ok")));
        // The server repeats it until it sees the ack: run once only.
        assert_eq!(r.accept(&start), None);
        // An older id (e.g. a stale response) is ignored.
        assert_eq!(r.accept(&Cmd { id: 99, name: "stop".into() }), None);
        assert_eq!(r.accept(&Cmd { id: 101, name: "stop".into() }), Some(Action::Stop));
        // Unknown: acked, not run.
        assert_eq!(r.accept(&Cmd { id: 102, name: "erase".into() }), Some(Action::Unknown));
        assert_eq!((r.ack(), r.result()), (102, Some("unknown command")));
        assert_eq!(r.accept(&Cmd { id: 102, name: "erase".into() }), None);
        // After a reboot the state is fresh (RAM only): a still-pending
        // command runs once.
        let mut r = Remote::default();
        assert_eq!(r.accept(&start), Some(Action::Start));
    }
}
