//! Microchip "announce" discovery on UDP 30303 (protocol.md §1.1).

use std::fs;
use std::io::{self, ErrorKind};
use std::net::{IpAddr, Ipv4Addr, SocketAddr, UdpSocket};
use std::path::Path;
use std::time::{Duration, Instant};

pub const DISCOVERY_PORT: u16 = 30303;
pub const PROBE: &[u8] = b"Discovery: Who is out there?\0";

/// The kernel's IPv4 routing tries, which list every local address.
const FIB_TRIE: &str = "/proc/net/fib_trie";
/// The kernel's IPv4 routes, one line per route with its interface.
const ROUTES: &str = "/proc/net/route";
/// Where the kernel lists network interfaces.
const SYS_NET: &str = "/sys/class/net";
/// `ARPHRD_ETHER` (linux/if_arp.h), the `type` of an Ethernet interface.
const ARPHRD_ETHER: &str = "1";
/// Sleep when no socket has a reply, so the wait does not spin.
const POLL: Duration = Duration::from_millis(10);

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Discovered {
    pub addr: IpAddr,
    /// First line of the reply (the module's host name, e.g. `EHTERNET_COM`).
    pub name: String,
    /// Remaining non-empty lines (partial MAC address, …).
    pub details: Vec<String>,
}

/// Parse one announce reply.
pub fn parse_reply(addr: IpAddr, data: &[u8]) -> Discovered {
    let text = String::from_utf8_lossy(data);
    let mut lines = text
        .split(['\r', '\n'])
        .map(str::trim)
        .filter(|l| !l.is_empty());
    Discovered {
        addr,
        name: lines.next().unwrap_or_default().to_string(),
        details: lines.map(str::to_string).collect(),
    }
}

/// The local IPv4 addresses (loopback excluded) in the text of
/// `/proc/net/fib_trie`: each `|-- a.b.c.d` line followed by `/32 host LOCAL`.
pub fn parse_local_addresses(fib_trie: &str) -> Vec<Ipv4Addr> {
    let mut out = Vec::new();
    let mut last = None;
    for line in fib_trie.lines().map(str::trim) {
        if let Some(a) = line.strip_prefix("|-- ") {
            last = a.parse::<Ipv4Addr>().ok();
        } else if line.starts_with("/32 host LOCAL") {
            if let Some(a) = last.filter(|a| !a.is_loopback() && !out.contains(a)) {
                out.push(a);
            }
        }
    }
    out
}

/// This computer's IPv4 addresses, empty if the kernel does not list them.
pub fn local_addresses() -> Vec<Ipv4Addr> {
    fs::read_to_string(FIB_TRIE)
        .map(|t| parse_local_addresses(&t))
        .unwrap_or_default()
}

/// Who sends what: one probe per `(bound address, target)`.
///
/// Linux sends a limited broadcast from an unbound socket out of the default
/// route's interface only. From a socket bound to a local address it goes
/// out of that address's interface, so the broadcast is sent from every
/// local address: a unit cabled straight to a second port answers too
/// (connection.md §5). `extra` addresses get a unicast probe, routed as
/// usual.
pub fn probe_plan(local: &[Ipv4Addr], extra: &[IpAddr], port: u16) -> Vec<(Ipv4Addr, SocketAddr)> {
    let broadcast = SocketAddr::from((Ipv4Addr::BROADCAST, port));
    let mut plan: Vec<(Ipv4Addr, SocketAddr)> = local.iter().map(|a| (*a, broadcast)).collect();
    if plan.is_empty() {
        plan.push((Ipv4Addr::UNSPECIFIED, broadcast));
    }
    plan.extend(
        extra
            .iter()
            .map(|t| (Ipv4Addr::UNSPECIFIED, SocketAddr::new(*t, port))),
    );
    plan
}

/// Broadcast the probe from every local address (and send it to `extra`
/// addresses) and collect replies for `wait`.
pub fn discover(wait: Duration, extra: &[IpAddr]) -> io::Result<Vec<Discovered>> {
    exchange(&probe_plan(&local_addresses(), extra, DISCOVERY_PORT), wait)
}

/// Send the probes of `plan`, one socket per bound address, and collect the
/// replies for `wait`.
pub fn exchange(plan: &[(Ipv4Addr, SocketAddr)], wait: Duration) -> io::Result<Vec<Discovered>> {
    let mut socks: Vec<(Ipv4Addr, UdpSocket)> = Vec::new();
    for (from, to) in plan {
        if !socks.iter().any(|(a, _)| a == from) {
            // An address that cannot be bound (just removed) is skipped.
            let Ok(s) = UdpSocket::bind((*from, 0)) else {
                continue;
            };
            s.set_broadcast(true)?;
            s.set_nonblocking(true)?;
            socks.push((*from, s));
        }
        if let Some((_, s)) = socks.iter().find(|(a, _)| a == from) {
            // A failing target (no route, interface down) must not stop the others.
            let _ = s.send_to(PROBE, to);
        }
    }
    let mut found: Vec<Discovered> = Vec::new();
    let end = Instant::now() + wait;
    let mut buf = [0u8; 512];
    while Instant::now() < end {
        let mut got = false;
        for (_, s) in &socks {
            match s.recv_from(&mut buf) {
                Ok((n, from)) => {
                    got = true;
                    let d = parse_reply(from.ip(), &buf[..n]);
                    if !found.iter().any(|f| f.addr == d.addr) && &buf[..n] != PROBE {
                        found.push(d);
                    }
                }
                Err(e) if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut) => {}
                // An ICMP error from one target (port unreachable) is not fatal.
                Err(e) if e.kind() == ErrorKind::ConnectionRefused => {}
                Err(e) => return Err(e),
            }
        }
        if !got {
            std::thread::sleep(POLL);
        }
    }
    Ok(found)
}

/// Interfaces that appear in the text of `/proc/net/route`.
pub fn parse_routed_interfaces(routes: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for name in routes
        .lines()
        .skip(1)
        .filter_map(|l| l.split_whitespace().next())
    {
        if !out.iter().any(|n| n == name) {
            out.push(name.to_string());
        }
    }
    out
}

/// Whether `/sys/class/net/<name>` is a physical wired port with a cable
/// plugged in: a `device` link, Ethernet type, no `wireless` dir, carrier on.
fn is_wired_with_link(dir: &Path) -> bool {
    let read = |f: &str| fs::read_to_string(dir.join(f)).unwrap_or_default();
    dir.join("device").exists()
        && !dir.join("wireless").exists()
        && read("type").trim() == ARPHRD_ETHER
        && read("carrier").trim() == "1"
}

/// Wired ports that have a cable plugged in but no IPv4 route, so nothing
/// can reach a unit behind them. A unit cabled straight to the PC shows up
/// like this until the port gets an address (no DHCP server on the cable,
/// connection.md §5).
pub fn unconfigured_wired_ports() -> Vec<String> {
    let routed = parse_routed_interfaces(&fs::read_to_string(ROUTES).unwrap_or_default());
    let Ok(dir) = fs::read_dir(SYS_NET) else {
        return Vec::new();
    };
    let mut out: Vec<String> = dir
        .flatten()
        .filter(|e| is_wired_with_link(&e.path()))
        .map(|e| e.file_name().to_string_lossy().into_owned())
        .filter(|n| !routed.contains(n))
        .collect();
    out.sort();
    out
}

/// What to tell the user when nobody answered and `ports` (from
/// [`unconfigured_wired_ports`]) have a cable but no address.
pub fn no_reply_hint(ports: &[String]) -> Option<String> {
    match ports {
        [] => None,
        [p] => Some(format!(
            "{p} has a cable but no IPv4 address: give it a fixed one (README, Direct cable)"
        )),
        _ => Some(format!(
            "{} have a cable but no IPv4 address: give the unit's port a fixed one (README, Direct cable)",
            ports.join(", ")
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::thread;

    #[test]
    fn parses_captured_announce() {
        // Reply captured from the real module (protocol.md §1.1).
        let ip: IpAddr = "192.168.1.101".parse().unwrap();
        let d = parse_reply(ip, b"EHTERNET_COM   \r\n00-04-A3-C1\r\n1F\r\n");
        assert_eq!(d.addr, ip);
        assert_eq!(d.name, "EHTERNET_COM");
        assert_eq!(d.details, vec!["00-04-A3-C1", "1F"]);
    }

    /// Excerpt of the dev PC's `/proc/net/fib_trie` with Wi-Fi (.48) and the
    /// direct cable (.86/32, route to the unit) both on 192.168.1.0/24.
    const FIB_TRIE_SAMPLE: &str = "\
Main:
  +-- 0.0.0.0/0 3 0 4
     |-- 0.0.0.0
        /0 universe UNICAST
     +-- 127.0.0.0/8 2 0 2
        +-- 127.0.0.0/31 1 0 0
           |-- 127.0.0.0
              /8 host LOCAL
           |-- 127.0.0.1
              /32 host LOCAL
        |-- 127.255.255.255
           /32 link BROADCAST
     +-- 192.168.0.0/17 2 0 2
        +-- 192.168.1.0/24 3 0 3
           |-- 192.168.1.0
              /24 link UNICAST
           |-- 192.168.1.48
              /32 host LOCAL
           |-- 192.168.1.86
              /32 host LOCAL
           |-- 192.168.1.101
              /32 link UNICAST
           |-- 192.168.1.255
              /32 link BROADCAST
Local:
  +-- 0.0.0.0/0 3 0 4
     +-- 192.168.0.0/17 2 0 2
           |-- 192.168.1.48
              /32 host LOCAL
";

    #[test]
    fn lists_local_addresses_once_without_loopback() {
        let ip = |s: &str| s.parse::<Ipv4Addr>().unwrap();
        assert_eq!(
            parse_local_addresses(FIB_TRIE_SAMPLE),
            vec![ip("192.168.1.48"), ip("192.168.1.86")]
        );
        assert!(parse_local_addresses("").is_empty());
    }

    #[test]
    fn broadcasts_from_every_local_address() {
        let wifi: Ipv4Addr = "192.168.1.48".parse().unwrap();
        let cable: Ipv4Addr = "192.168.1.86".parse().unwrap();
        let unit: IpAddr = "192.168.1.101".parse().unwrap();
        let bcast = SocketAddr::from((Ipv4Addr::BROADCAST, DISCOVERY_PORT));
        assert_eq!(
            probe_plan(&[wifi, cable], &[unit], DISCOVERY_PORT),
            vec![
                (wifi, bcast),
                (cable, bcast),
                (Ipv4Addr::UNSPECIFIED, SocketAddr::new(unit, DISCOVERY_PORT)),
            ]
        );
        // No address known: one broadcast from an unbound socket.
        assert_eq!(
            probe_plan(&[], &[], DISCOVERY_PORT),
            vec![(Ipv4Addr::UNSPECIFIED, bcast)]
        );
    }

    #[test]
    fn collects_replies_from_a_local_module() {
        // A fake module on the loopback answers the probe like the real one.
        let module = UdpSocket::bind("127.0.0.1:0").unwrap();
        let port = module.local_addr().unwrap().port();
        let responder = thread::spawn(move || {
            let mut buf = [0u8; 64];
            let (n, from) = module.recv_from(&mut buf).unwrap();
            assert_eq!(&buf[..n], PROBE);
            module
                .send_to(b"EHTERNET_COM   \r\n00-04-A3-C1\r\n1F\r\n", from)
                .unwrap();
        });
        let lo: IpAddr = Ipv4Addr::LOCALHOST.into();
        let plan = [(Ipv4Addr::LOCALHOST, SocketAddr::new(lo, port))];
        let found = exchange(&plan, Duration::from_millis(300)).unwrap();
        responder.join().unwrap();
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].addr, lo);
        assert_eq!(found[0].name, "EHTERNET_COM");
    }

    #[test]
    fn hints_at_unconfigured_ports() {
        assert_eq!(no_reply_hint(&[]), None);
        let one = no_reply_hint(&["enp42s0".into()]).unwrap();
        assert!(one.starts_with("enp42s0 has a cable but no IPv4 address"));
        let two = no_reply_hint(&["eno1".into(), "enp42s0".into()]).unwrap();
        assert!(two.starts_with("eno1, enp42s0 have a cable"));
    }

    #[test]
    fn lists_routed_interfaces() {
        let routes = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\n\
wlp36s0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\n\
wlp36s0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\n\
enp42s0\t6501A8C0\t00000000\t0005\t0\t0\t100\tFFFFFFFF\n";
        assert_eq!(parse_routed_interfaces(routes), vec!["wlp36s0", "enp42s0"]);
        assert!(parse_routed_interfaces("Iface\tDestination\n").is_empty());
    }
}
