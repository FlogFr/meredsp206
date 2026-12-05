# Connection behaviour and quirks

What we observed when talking to a real DSP 206 (Ethernet module MAC
`00:04:a3:c1:ab:85`, IP `192.168.1.101`, firmware `DSP206 V0105P`) on
2026-11-15, and what the Linux client must do about it.

## 1. Observations

1. **Single TCP client.** While a TCP session to port 9761 is open, a second
   `connect()` times out (the SYN is never answered).
2. **The first session after a long idle period works well.** In the first test,
   `0x10`, `0x13` and `0x11` all got correct replies. In a later session about 35
   requests in a row were answered at about 50 ms each (connect, identify, lock
   state, preset table, 21 preset names, 8 program pages).
3. **Then replies stop.** After the burst (about 1.8 s in), most requests got no
   reply at all. TCP itself was healthy: no retransmissions, every segment
   acknowledged, 256-byte window. The bytes reach the module, but the DSP's
   answer never comes back. From then on, roughly one request every 4–5 s was
   answered.
4. **Reconnecting does not reset it.** New sessions opened a few seconds after
   closing the previous one (with FIN or with RST) usually got only the first
   reply, or none. After about 45–90 s of silence, the next session again got at
   least its first reply.
5. Sending `0x11` (disconnect) before closing did not visibly change the outcome.
6. A `0x02` reply (no payload) appeared once, right after a request sent while
   the device was apparently still busy.

Section 4 (2026-11-27) found what goes with the silence: from about 1–2 s
after every TCP connect, **the module itself sends about 24 packets per second
to another destination**, and the DSP's replies stop. It is not the pacing,
not the frames (they match the original editor byte for byte, section 4.1) and
not a state left by earlier sessions.

### 1.1 USB

Everything above concerns the Ethernet module. Over USB (protocol.md §1.2) the
PC talks to the DSP without that bridge, and the Linux app holds the `hidraw`
node for the whole session. **Over USB the DSP never went silent** (sessions
U1–U4 in section 3.2): every request was answered within about 20 ms. This
points at the Ethernet module, or the DSP's UART link to it, as the cause of
the network silences [guess]. Prefer USB, or a direct network cable (section 5),
when the unit is within reach.

## 2. Rules for the Linux client

On a LAN behind a router these rules do not cure the silence: its cause is in
the module (section 4), and no client-side pacing helps. On a direct cable
(section 5) and over USB they give a reliable link.


- Open **one** TCP connection per device and keep it for the whole app session.
  Never open a second one, not even for discovery checks.
- Exactly **one request in flight**. Wait for the reply whose `cmd` matches the
  expected reply code (for example `0x27` → `0x24`), or for an 800 ms timeout.
- On timeout, retry up to 3 times with the same frame, then report the link as
  degraded in the UI. Do not tear down the socket.
- Coalesce queued setters by `(cmd, ch[, band])` so a dragged fader sends only the
  latest value.
- When the socket must be closed, close it once and wait at least **60 s** before
  reconnecting automatically. Show a countdown instead of hammering the device.
- Poll levels with `0x40` no faster than every 300 ms, and only while a view that
  shows meters is visible.
- When nothing else has been sent for 2 s, send `0x12`, as the original editor
  does (protocol.md §3.2). The DSP drops a session after 5–8 s without a
  frame and then answers nothing but `0x10` (section 5).
- When a request stays unanswered after its retries, send `0x10` before the
  next one, once per silence: it opens a dropped session again.
- Use UDP discovery (port 30303) to find devices. Take the IP from the reply's
  source address, not from its text.

## 3. Test log

All sessions ran on 2026-11-15, in this order, with gaps of a few seconds to a few
minutes between them.

| # | Session | Result |
|---|---|---|
| 1 | `10 13 11` | all answered |
| 2 | `10 13 2c 22 14 29×3 11` | `10` ok, `13` none, `22` → `0x02`, rest none |
| 3–5 | several short sessions | first reply at most |
| 6 | full dump with 1 s timeout | 35 replies in a row, then 1 reply every ~4 s |
| 7 | same with 0.6 s timeout and 4 retries | only `10`, `13`, `14` |
| 8 | gentle pacing (150 ms gaps, 2 s timeout) | `10`, `13`, `2c`, then nothing |
| 9 | `0x13` every 2.5 s for 30 s | every other request answered (~5 s period) |
| 10 | `0x40` every 300 ms after connect | only the connect reply |
| 11 | three parallel TCP sessions | the second `connect()` timed out |
| 12 | `tools/probe/dsp206_dump.py`, >10 min after #11 | 18 replies in 1.0 s (connect, identify, lock, slots, preset, names 0–12), then silence. One more reply at 6.7 s, none for the next 25 s |

Runs 6 and 12 both stop after a clean burst, at 1.8 s and 1.0 s after the connect
and after about 335 and 175 bytes sent. Neither the elapsed time nor the byte
count gives a consistent threshold.

### 3.1 Packet captures (afternoon of 2026-11-15)

Each session below started at least 85 s after the previous one ended, with a
packet capture (`dumpcap`) running. Raw logs: `tools/re/captures/link-*.json`.

| # | Session | Result |
|---|---|---|
| 13 | original-app sequence (`10 13 2c 22 14 29×21 27×19 12`), back to back | 17 replies in 0.92 s, one more at 1.77 s, then one `0x02` at 17.9 s and nothing else |
| 14 | `10 13`, then `0x40` every 300 ms for 25 s | 8 replies until 1.70 s, then 6 isolated replies in 23 s |
| 15 | TCP connect, **3 s idle**, then `10 13` and `0x40` every 300 ms | **no reply at all** |
| 16 | same as #14, as a control for #15 | 7 replies until 1.40 s, then silence |

What the captures show [live]:

- **TCP stays healthy.** The module acknowledges every request 7–12 ms after it
  arrives and its receive window stays at 256 bytes, in the good phase and in the
  silent phase alike. The bytes reach the module and leave its TCP buffer.
- **Replies are all or nothing.** Every reply that arrives is a complete frame with
  a valid checksum. No stray or partial bytes were ever received.
- **The responsive window is tied to the TCP connection, not to the requests.**
  It lasts 0.9–1.8 s after the TCP handshake, whatever the request rate. Waiting
  3 s before the first request (#15) loses it completely, `0x10` included.
- In the silent phase, a request sent 0.3 s after an answered one was never
  answered. Requests 0.8 s apart were answered about one time in four.
- The occasional `0x02` reply suggests that the DSP sometimes receives a damaged
  frame [guess].
- The module ARPs for the gateway (`192.168.1.1`) twice right after each TCP
  connect. The replies still go straight to the PC's MAC address.

Later sessions, still at least 90 s apart (captures `link-17` to `link-23`):

| # | Session | Result |
|---|---|---|
| 17 | as #13, right after a **power cycle** of the DSP | 37 replies until 1.96 s, then 2 isolated replies. The power cycle changes nothing |
| 18 | `10`, mute Out6 on, mute Out6 off, read page 17 (user-approved) | `0x10` and the first mute answered (`0x01` ACK after 66 ms), then silence from 0.15 s. The Out6 MUTE LED lit |
| 19 | `10`, read page 17, mute Out6 off, read page 17 | all answered: `0x382` read `0x20`, then `0` after the unmute. The LED went off |
| 20 | as #13 with a **200 ms pause** after each reply | answered in bursts until 10.85 s (21 replies), with gaps of 1.1, 1.9 and 3.5 s, then one `0x02` at 21.6 s and nothing else |
| 21 | repeat of #15 (3 s idle after the TCP connect) | no reply at all, again |
| 22 | `10`, then 60 s idle **while connected**, then requests | only the `0x10` reply, then one `0x02` 125 s in. Staying connected and quiet does not bring the DSP back |
| 23 | six **short sessions** (`10 13 40 11`, close) 2 s apart | the first got its 3 replies in 0.19 s, the next five nothing (one `0x02`) |

So far:

- A session gets a working window only when it opens at least ~90 s after the
  previous one, and only if it talks right away. Neither a power cycle, nor
  pacing, nor reconnecting, nor staying quiet restores the link.
- Inside the window, setters work and are acknowledged.
- Long silences often end with a `0x02` reply. This fits a DSP that lost the
  start of a frame and waits for the rest of a long phantom frame, swallowing
  the next requests [guess].

### 3.2 USB sessions (evening of 2026-11-15)

Same unit, plugged into the PC over USB (`/dev/hidraw5`), sessions about 60 s
apart, the network cable unused. Captures `tools/re/captures/usb-*.json`.

| # | Session | Result |
|---|---|---|
| U1 | `dsp206 --usb info`: `10 13`, `27`×19, `12`, `14`, `29`×21, `2c`, `22` | all 45 answered in 0.55 s, 6–21 ms each. The 19 pages equal the factory default program |
| U2 | `dsp206 --usb meters 100`: `10`, then `40` every 300 ms for 30 s | 101 replies to 101 requests, about 10 ms each |
| U3 | `10`, page 17, mute Out6 on, 1 s, page 17, mute Out6 off, page 17, `11` (user-approved) | all answered; `0x382` read `0`, `0x20`, `0`. `0x11` gets no reply, as over the network |
| U4 | GTK app, `meredsp206 --usb`: full read, then meters every 300 ms for about 30 s | identity, preset and program shown; closed by killing the process |
| U5 | Read-only after the user's "store U01" with the swapped codes: `10`, `14`, `29` 0–3, `11` | current preset 1 (was 0 in U1), U01 still "Default Preset": the unit had loaded U01 (protocol.md §4.2) |
| U6 | Read-only after stores with the fixed `0x21`: `10`, `14`, `22`, `29` 0–20, `11` | current preset 19; table bytes 0, 1, 18, 19 = `ff`, the same `0x29` indexes hold the stored names: `0x29 [i]` is U(i+1) |
| U7 | Read-only: `10`, `14`, page 0, `29` 19–20, `11` | `0x29 [20]` equals the program name in page 0 |

## 4. The module's own traffic (2026-11-27)

Same unit and LAN. The PC (`192.168.1.86` on `enp42s0`, also `192.168.1.48` on
Wi-Fi) and the unit hang off the ISP box `192.168.1.1`. Captures with
`dumpcap` on both PC interfaces; sessions at least 60 s apart, read-only.

### 4.1 The protocol is not the cause [code]

The original editor's network link was re-read instruction by instruction
(original-app.md §4.1). It sends the same bytes as our client, one request in
flight, the next one as soon as any frame arrives, and nothing else on the
socket: no greeting, no padding, no TCP option. The only differences are
longer timeouts (4 s for `0x10`, 5 s for `0x13`, then 1 s), a `0x12` sent
after 2 s of idle, and its reaction to a lost reply: after the retries it
shows *Link Broken*, drops the connection and goes back to the scan dialog.
So the editor needs a link that never loses a reply. It cannot work with
this unit's network link either [guess, not tried: the user never used the
editor over the LAN].

### 4.2 What the captures show [live]

- **Microchip TCP/IP stack.** The module's packets carry TTL 100, its SYN-ACK
  only MSS 536 (no timestamps, SACK or window scaling), it sends a 1-byte
  keep-alive (sequence number minus one) after 10 s without data, and the
  discovery probe is Microchip's Announce service. Port 9761 is the default
  port of Microchip's UART-to-TCP bridge demo.
- **One IP identification counter.** The Microchip stack numbers every IP
  packet it sends with one global counter. The gaps between the IDs of the
  packets it sends *us* count the packets it sent elsewhere. UDP discovery
  replies (allowed by the safety rules) give extra samples without a TCP
  session. `tools/probe/module_watch.py` does this measurement.
- **Without a TCP client the module is quiet.** 150 s of discovery samples,
  no TCP session: no hidden packet at all. It only ARPs for the gateway
  `192.168.1.1` every 51 s.
- **With a TCP client, the module talks to someone else.** Right after the
  handshake it ARPs for the gateway (two or four requests within 0.2 s) and
  sends about 5 hidden packets. From 0.8–2.0 s after the handshake it sends
  **about 24 hidden packets per second**, very regularly (one per ~42 ms),
  **even when we send nothing** (`link-25`: 20 s without a request).
- **One burst lasts about 45 s and outlives the connection.** In `link-25`
  it ran from 2.0 s to 47.4 s after the connect, 7 s past our close at
  40.1 s. In a 16 s session it was still running 19 s after the close, when
  the samples stopped. While a client stays connected the bursts follow each
  other: in the capture of the user's app the traffic paused for about 1 s
  right after the module's periodic gateway ARP, then went on. After a
  close, the next periodic ARP was followed by 4 hidden packets and no burst.
- **The DSP stops answering when that traffic starts.** In `link-24` the
  module's IDs are consecutive for the first 0.8 s (15 replies: identity,
  current preset, slot table, 10 names), then about 20 go missing between
  every two requests and only one more reply comes in 80 s. A capture of the
  user's own app, connected for 15 minutes, showed the same: 23 hidden
  packets per second, one `0x02` reply in 80 s, nothing else.
- **TCP to us stays healthy**: every request is acknowledged in 7–12 ms with
  a full 256-byte window, so the module reads our bytes. Nothing from the
  module reaches the PC's Wi-Fi interface. The hidden packets go to the
  gateway's MAC or another unicast address that the PC cannot see.
- The module does not bridge UDP: a `0x10` frame sent over UDP to port 9761
  got no answer. It has no web page on port 80 (the SYN gets no answer).

This explains every earlier observation: the window of 0.9–1.8 s after the
connect whatever the request rate, the loss of the whole window when the
client waits 3 s (sessions #15 and #21), the rare isolated replies and `0x02`
replies while the hidden traffic runs, and the 45–90 s wait before a new
session works (a burst runs for about 45 s after it starts, whether the
client is still there or not) [live].

What the hidden traffic is, and why it breaks the UART bridge, is not known.
The regular 42 ms period and the gateway ARP at each connect fit a second
TCP connection that the module opens through the gateway when a client
connects (a "remote server" or relay setting of the bridge), receiving a
stream into a 256-byte window and acknowledging it [guess]. A bridge that
serves that second connection would also send its data to the DSP's UART,
which fits the `0x02` replies [guess].

### 4.3 What to try next

Both tests stop the module from reaching its gateway. After each one, run
`python3 -I tools/probe/module_watch.py` (at least 60 s after any other
session): the hidden rate while connected must drop to 0 and every `0x13`
must be answered.

1. **Block the unit's Internet access** in the ISP box (parental control or
   device filter on MAC `00:04:a3:c1:ab:85`). Works if the hidden traffic goes
   to the Internet.
2. **Take the box out of the path**: plug the unit straight into the PC (or a
   switch with only the PC and the unit) and give the PC's Ethernet port a
   fixed `192.168.1.86/24` with no gateway (Internet stays on Wi-Fi). Works in
   every case if the gateway is the trigger.

Test 2 was done on 2026-12-01 and works: no hidden traffic, every request
answered (section 5). Test 1 is still open; it would make the LAN usable too.

If neither helps, the module's own settings (remote server, work mode,
gateway) are the next suspect. No tool that changes them is known yet: the
editor's *Setting ID/IP* dialog only changes the address the PC connects to
(original-app.md §4.1).

### 4.4 Test log

| # | Session | Result |
|---|---|---|
| 24 | full read (`0x10 13 14 22`, `0x29` 0–20, `0x27` 0–18), then `0x13` every 300 ms; capture `link-24` | 15 replies until 0.80 s, one more at 2.46 s, none in the next 78 s. IDs consecutive until 0.8 s, then ~20 hidden per 0.8 s |
| — | UDP discovery every 3 s for 150 s, no TCP session | no hidden packet; gateway ARP every 51 s |
| 25 | discovery every 0.5 s; connect, `0x10 13`, 20 s idle, `0x13` every 2 s, close at 40.1 s; capture `link-25` | `0x10` and `0x13` answered; hidden traffic from 2.0 s to 47.4 s at 24/s, also while idle; nothing else answered |
| — | `0x10` over UDP to port 9761, HTTP to port 80 | no answer |
| 26 | `module_watch.py --idle 10 --tail 6 --after 20` | 2 of 5 requests answered; 23.6 hidden/s while connected, still 24/s 19 s after the close |

## 5. Direct cable (2026-12-01)

The same unit plugged straight into the PC's Ethernet port `enp42s0`, with no
switch or router on the cable. The ISP box stays reachable over Wi-Fi only.

### 5.1 Setting up the PC [live]

- Nobody answers DHCP on the cable, so NetworkManager's DHCP profile gave up
  and the port had no IPv4 address: nothing could reach the unit.
- The port now has the profile *DSP 206 direct*: `192.168.1.86/32`, one route
  `192.168.1.101/32`, no gateway, IPv6 off, autoconnect with priority 10 (the
  commands are in the README, *Direct network cable*). The Wi-Fi keeps
  `192.168.1.0/24` and the default route, so the rest of the LAN still works.
- Linux sends a limited broadcast from an unbound socket out of the default
  route's interface only (Wi-Fi here). From a socket bound to a local address
  it goes out of the interface that owns that address. Discovery therefore
  sends its probe from every local address; the probe from `.86` left on the
  cable and the unit answered.

### 5.2 What the sessions show [live]

- Without a gateway, the module ARPs for `192.168.1.1` once per second, with
  or without a client (every 51 s on the LAN, where the box answers).
- **No hidden traffic.** The IP IDs of the module's packets were consecutive
  in every session: with no gateway it sends nothing anywhere else.
- **Sessions that keep talking are answered completely**: a full read gets 48
  of 48 replies in 3.4 s, `0x40` every 300 ms for 30 s gets 101 of 101, and
  the feature session `link-27` gets 419 of 419 in 40 s, like USB.
- **The DSP drops an idle session.** A request after 3 or 5 s of silence is
  answered; after 8 or 12 s it is not, and neither is any later request,
  until a `0x10` (`link-26`). After that `0x10` everything is answered again.
  TCP stays healthy meanwhile (every request acknowledged), so this is the DSP,
  not the module [guess: the same should happen over USB, not tried].
- **The original editor's keepalive prevents it.** With `0x12` every 2 s,
  a request after 12 s without any other frame was answered (`link-27`).
  `0x12` gets the `0x01` ACK over TCP as over USB.
- Sessions #22 and #26 (section 4.4) and D1 below waited 20 s or more, then
  sent requests other than `0x10`: they lost the session to idle on top of
  the module's traffic.
- In `link-27`, 15 setters on the muted Out5 and Out6 (mute, gain, polarity,
  delay, name, PEQ band and bypass, high-pass, low-pass, compressor, limiter,
  routing, mix gain, delay unit, copy Out6 to Out5) each read back exactly as
  `Program::apply` predicts, and the 22 restoring setters brought the program
  back byte for byte. The read also confirmed the preset names fix
  (`0x29 [i]` is U(i+1)): U01–U04, U19 and U20 carry the names the user
  stored.

So the hidden traffic of section 4 needs the gateway. On a direct cable the
network link is as reliable as USB, provided the client keeps the session
alive.

### 5.3 Test log

Sessions at least 60 s apart unless noted.

| # | Session | Result |
|---|---|---|
| D1 | `module_watch.py` (discovery every 0.5 s, `0x10 13`, 20 s idle, `0x13` every 2 s) | 0 hidden packets; `0x10` and `0x13` answered, nothing after the idle |
| D2 | `dsp206_dump.py`: full read, then 3 meter readings | 48 of 48 answered in 3.4 s |
| D3 | `dsp206 meters 100` | 101 of 101 |
| D4 | `0x10 13`, 20 s idle, `0x13` every 2 s (only 23 s after D3) | 2 of 7 |
| D5 | `0x10 13`, 20 s idle, `0x10 13`, `0x13` every 2 s | 7 of 7 |
| D6 | `0x13` after 3, 5, 8 and 12 s of idle, then `0x10 13` (`link-26`) | answered after 3 and 5 s, not after 8 and 12 s; `0x10` opened the session again |
| D7 | user-approved feature session through the link worker (`link-27`) | 419 of 419; every setter read back as predicted; restore exact |

## 6. Wi-Fi through a Netgear Nighthawk M1 (2026-12-01)

The user ran the Android app on their phone over Wi-Fi, with the phone and the
unit on a Netgear Nighthawk M1 router instead of the ISP box, and filmed it
(the demo video, android.md §4.1). No capture was taken.

- [live] Discovery found the unit at `192.168.1.101`, Connect read the
  program, and the session kept working: mutes tapped on the Mixer screen 6 to
  14 s after connecting changed the red LEDs of the unit's front panel, then
  the channel editor opened on InA.
- [guess] Either the M1 had no Internet access, or the module's hidden traffic
  (section 4) does not start behind it. Not measured: `module_watch.py` from a
  PC on the M1 would tell.
