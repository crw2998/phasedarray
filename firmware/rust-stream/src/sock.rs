//! TCP socket options for the uplink (0.3.3): TCP_NODELAY, so small frames
//! go out at once instead of waiting for the peer's (delayed) ACK (Nagle).

use esp_idf_svc::sys;

fn get_nodelay(fd: i32) -> Option<bool> {
    let mut v: i32 = 0;
    let mut len = std::mem::size_of::<i32>() as sys::socklen_t;
    let r = unsafe { sys::lwip_getsockopt(fd, sys::IPPROTO_TCP as _, sys::TCP_NODELAY as _, &mut v as *mut i32 as *mut _, &mut len) };
    (r == 0).then_some(v != 0)
}

/// Set TCP_NODELAY on `fd` and read it back.
pub fn set_nodelay(fd: i32) -> Result<(), String> {
    if fd < 0 {
        return Err("no socket".into());
    }
    let one: i32 = 1;
    let r = unsafe {
        sys::lwip_setsockopt(fd, sys::IPPROTO_TCP as _, sys::TCP_NODELAY as _, &one as *const i32 as *const _, std::mem::size_of::<i32>() as _)
    };
    if r != 0 {
        return Err(format!("setsockopt failed (errno {})", unsafe { *sys::__errno() }));
    }
    match get_nodelay(fd) {
        Some(true) => Ok(()),
        Some(false) => Err("not set after setsockopt".into()),
        None => Err("getsockopt failed".into()),
    }
}

/// Set TCP_NODELAY on every open TCP socket that does not have it yet (the
/// HTTPS POST client keeps its socket private; the uplink's sockets are the
/// only TCP sockets in this firmware). Returns the sockets newly set.
pub fn nodelay_all_tcp() -> Vec<i32> {
    let mut set = Vec::new();
    let first = sys::LWIP_SOCKET_OFFSET as i32;
    for fd in first..first + 16 {
        let mut ty: i32 = 0;
        let mut len = std::mem::size_of::<i32>() as sys::socklen_t;
        let r = unsafe { sys::lwip_getsockopt(fd, sys::SOL_SOCKET as _, sys::SO_TYPE as _, &mut ty as *mut i32 as *mut _, &mut len) };
        if r != 0 || ty != sys::SOCK_STREAM as i32 {
            continue;
        }
        if get_nodelay(fd) == Some(false) && set_nodelay(fd).is_ok() {
            set.push(fd);
        }
    }
    set
}
