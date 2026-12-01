# The original Windows editor

*the t.racks DSP 206 Processor Editor V1.05*, installer
`435192_the_t.racks_dsp_206_processor_editor_v1.05_setup.exe`
(SHA-256 `49a10abe0395d6268f813157ae4a02cecb0125e4ed29dec618d1c1b10693fcc2`).

## 1. Packaging

- Inno Setup 5.2.3 installer with a single payload:
  `app/the t.racks DSP 206 Processor Editor V1.05.exe` (15.2 MB, PE32 i386,
  linked 2022-10-11).
- Built with Embarcadero C++Builder (VCL). Third-party VCL libraries: TMS
  (`TAdv*`, `TCurvyEdit`), Raize (`TRz*`), IOComp (`TiPlot`), JEDI
  (`TJvHidDeviceController`), Indy (`TIdUDPClient`), Borland ScktComp
  (`TClientSocket`).
- 40 forms are stored as binary DFM resources (`RT_RCDATA`, `TPF0`).

## 2. Forms

| Form | Purpose |
|---|---|
| `TfmMain` | Main window. All channel pages, matrix, meters, menus. |
| `TfmNetwork` | Scan and connect (COM / USB / NET), demo mode. |
| `TfmNetworkSetup` | Device ID (1–254) and IP (default 192.168.1.101) setup. |
| `TfmLinkSel` | Link groups for outputs. |
| `TfmCopy` | Channel copy. |
| `TfmStorePreset`, `TfmRecallPreset`, `TfmStoreName` | Presets. |
| `TfmChannelName`, `TfmChNameList` | Channel names. |
| `TfmLockSetup`, `TfmLockPassword`, `TfmPtsSetup`, `TfmPtsPassword` | Locks. |
| `TfmTest` | Test tone source (analog, pink, white, sine). |
| `TfmFactory` | Factory reset. |
| `TfmPeqRst`, `TfmExit`, `TfmInformation`, `TfmProcess`, `TfmAbout` | Dialogs. |
| `TfmRs232Code`, `TfmRs232CodeEnglish` | Help for the third-party RS-232 protocol. |
| `TfmHidData`, `TfmMemo` | Hidden debug views. |

## 3. Main menu (English string table)

File (Open preset `.prs`, Save preset, Upload unit to PC, Download unit from PC,
Factory Default, Exit) · Link · Copy · Lock · Setting ID/IP · Test Tone ·
Channel Name · Help (RS232 Code Table) · About.

## 4. Communication internals

- The transport thread class has one request slot, a queue with
  same-command coalescing, an 800 ms default timeout and a retry counter
  (`0x40be44` thread loop, `0x40c708` enqueue).
- Frames are built by `0x412d34` and parsed by `0x40d0dc` (byte state machine)
  then `0x412920` (frame → message).
- Received frames are posted to the main window as `WM_USER+0x150`. They are
  dispatched by `0x422bac`, a switch on the command byte.
- `TClientSocket` gets port 9761 and default IP octets `192.168.1.101` in
  `FormCreate` (`0x431b0f`).
- The main form keeps one pointer per link: COM at `+0x2254`, USB at
  `+0x2250`, NET at `+0x225c`. The HID device chosen at enumeration is at
  `+0x224c`. `0x422910` sends through whichever link is set.

### 4.1 Network link (re-read on 2026-11-27) [code]

- **Socket.** `TClientSocket` in `ctNonBlocking` mode, Nagle left on. In manual
  mode `0x421c48` just sets `Active`; in auto mode it first sends the UDP
  discovery string and takes the address from the reply. `ClientSocketConnect`
  (`0x45cd7c`) only logs; nothing is written to the socket before `0x10`.
- **Connect.** The scan form's timer sees the socket connected, arms a 2 s
  watchdog and, 100 ms later, `0x423e3c` creates the NET link object
  (`0x40c114`, vtable `0x7684f0`), sets the reply timeout to 4000 ms and 3
  retries, and sends `0x10`. The `0x10` reply handler (`0x4244ec`) sends
  `0x13` and sets 5000 ms and 1 retry. The identity handler sets 1000 ms.
- **Link object.** A thread (`0x40be44`) waits on three events (bytes
  received, frame to send, stop) with the reply timeout. A frame goes out
  through `0x422070`, which writes exactly the frame (`SendBuf`, length =
  frame length) and keeps a copy for resends. The same frame builder
  (`0x412d34`) serves every link: `10 02 00 dev len cmd data 10 03 xor`.
  The receive path (`0x40bdbc`) copies the bytes of one socket read, the
  parser ends the request in flight on any complete frame and sends the next
  queued one at once (`0x40ce7c`). The dispatcher has no case for `0x02`.
- **Queue** (`0x40ccc0`). With nothing in flight a frame is sent at once.
  Otherwise it is appended, or replaces the last queued frame when that one
  has the same command byte (unless the caller asks to always append, as
  the handshake does).
- **Idle keepalive** (`0x40c428`): a 2000 ms `TTimer` restarted on every
  send. When it fires with nothing queued or in flight, it sends `0x12` and
  sets the reply timeout to 5000 ms for good.
- **Lost reply.** After the retries the thread posts `WM_USER+0x151` with the
  command byte. Its handler (`0x422a7c`) closes the link, sets the socket
  inactive (`0x424014`) and shows the scan dialog again: *Link Broken*. The
  editor never carries on without a reply.
- **Short reads.** A socket read of 5 bytes or fewer makes `ClientSocketRead`
  (`0x45ce78`) send the last frame again (`NET RW` in the log).
- *Setting ID/IP* (`0x409cd0`) changes the device ID and the address **the
  editor** connects to (it reopens the socket). It sends nothing that would
  configure the Ethernet module.

## 5. Function address map (for further reverse engineering)

| Address | Role |
|---|---|
| `0x412d34` | Build frame (DLE/STX, XOR) |
| `0x422910` | Send message via the active link (COM/USB/NET) |
| `0x422070` | NET write (`ClientSocket->SendBuf`) |
| `0x4216ac` | USB write: report ID 0 + frame, `OutputReportByteLength` bytes |
| `0x4224cc` | `HidCtlDeviceData`: cuts `report[4] + 8` bytes and feeds the USB link |
| `0x42284c` | `HidCtlEnumerate`: matches VID `0x168` / PID `0x821` |
| `0x423c64` | USB connect: creates the USB link and sends `0x10` |
| `0x41cd98` | USB link thread (send, 800 ms timeout, retries) |
| `0x41d824` | USB link enqueue (coalescing) |
| `0x45ce78` | `ClientSocketRead` |
| `0x422bac` | Reply dispatcher. Case `0x01` (ACK) drives the preset state machine (`+0x22c4`) |
| `0x426c28` | Store preset: name the program, send `0x26`, state 2 (then `0x21`, `0x12` on ACKs) |
| `0x426f8c` | Recall preset: send `0x20 [n]`, state 1 (then reads the 19 pages) |
| `0x425068` | `0x29` reply: name `i` goes to U(`i`+1) via `0x416798`, then asks `0x29 [i+1]` up to 20 |
| `0x416374` | `0x22` reply: byte `i` = `0xFF` marks U(`i`+1) as used |
| `0x47bf68` | `TfmStoreName.btnOKClick`: pads the name with spaces, store or recall |
| `0x419cd8` | Parse 19 program pages into the program struct |
| `0x41aacc` | Parse stored-preset pages (upload flow) |
| `0x417a14` | Send a whole program (download flow) |
| `0x4214d0` / `0x421448` | Frequency index ↔ Hz |
| `0x425f18` | Level meter reply decoder |
| `0x403444` / `0x423730` / `0x416084` | Generic message with 0 / 1 / 2 data bytes |
| `0x413f3c` … `0x416590` | Typed message constructors (one per setter command) |

Published VCL event handlers and their addresses are listed by
`tools/re/methods.py` (348 names).
