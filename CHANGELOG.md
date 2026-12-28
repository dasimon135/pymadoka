# Changelog

## Unreleased

Covered by unit tests only so far: not yet run against a thermostat.

- **An answer cut short no longer cancels the next query.** The transport kept
  the chunks of an unfinished message for as long as the connection object
  lived. When the link dropped in the middle of a multi-chunk answer, or the
  query waiting for it timed out, the leftover stayed. The first chunk of the
  next answer then read as a message interrupting another, and the request
  cancelled for it was the oldest one pending for that command: the retry,
  whose own answer was arriving intact. The leftover is now dropped when the
  link is lost, when a connection is replaced, and when the query it answered
  gives up. A chunk other than the first, arriving with nothing being rebuilt,
  is ignored.

- **A request that was never sent is no longer left in the queue.** `send()`
  queued the response future before checking the link, and kept it queued when
  the write failed or was cancelled. A later answer for the same command could
  be matched to it instead of to the query actually waiting.

- **A query in flight fails as soon as the link is lost.** A disconnect was
  reported at once, but a query already sent kept waiting for its answer until
  its own ten-second timeout, holding the lock every other query waits on. The
  pending requests are now released with the link, and the query raises
  `ConnectionException` straight away.

- **`cleanup()` lets an orphaned link be closed.** A connect cancelled
  mid-flight hands its link to a background disconnect. `cleanup()` cancelled
  that task along with the others, which could leave the thermostat's single
  connection slot held by a link nobody owned. It now waits for it, up to ten
  seconds.

- **Standalone path: a link without notifications is no longer "connected".**
  The status was set before the notification subscription and stayed set when
  the subscription failed, so every query timed out on a link that looked
  healthy. The Home Assistant paths already subscribed first.

- **The command-line tool starts again on Python 3.14.** It asked for the
  current event loop before starting one, which Python 3.14 refuses: every
  command, and `python -m pymadoka.cli`, ended in a `RuntimeError`. `--verbose`
  also stopped every command before it ran, on any Python. Tested with the
  Bluetooth layer mocked, not against a thermostat.

- **Install hints name the right package.** The README and the messages asking
  for the `[cli]` / `[mqtt]` extras said `pip install pymadoka`, which installs
  the original project. This fork is `pymadoka-ng` on PyPI.

- CI: the workflow now asks for a read-only token, and installs the `[cli]`
  extra so the command-line tests run.

## v0.7.1

Two fixes, no API change. Before this release they ran on the maintainer's
Home Assistant (four BRC1H thermostats behind ESPHome proxies): all four came
back after a restart and read normally. No code 102 occurred during that run,
so the first fix is covered by the unit tests only.

- **A link that drops during pairing no longer convicts the bond on its own.**
  An ESPHome proxy reports a failed pairing as `Pairing failed due to error:
  N`, where N is the ESP-IDF reason code, and every such message was taken for
  an explicit refusal. Code 102 (`ESP_AUTH_SMP_CONN_TOUT`) means the link went
  away before pairing finished, so that path now gets the `timeout` verdict: it
  is not retained as proof against the proxy, and it takes
  `PAIRING_TIMEOUT_ROUNDS` rounds in a row to report a pairing problem.

  Seen on a Home Assistant installation on 2026-09-28: 2.6 minutes after a
  restart, while every proxy was busy reconnecting, a single 102 recorded a
  bonded proxy as having refused the bond. It is not ignored either, because a
  proxy that lost its key fails with the same code. Every other code is still a
  refusal, including 97 (encryption failed to start).

- **Multi-chunk answers of some lengths are no longer cut short.** The
  transport counted the chunks of an incoming message with the 20-byte chunk
  size, while each chunk carries 19 bytes of message after its sequence id. A
  message of 20, 39-40, 58-60, 77-80 or 96-100 bytes (and so on) was declared
  complete one chunk early, handed over truncated, and its last chunk was left
  in the buffer, where it was discarded at the start of the next message. The
  count now uses 19. Which lengths real answers take depends on the unit; the
  usual setpoint answer (61 bytes) was never affected.

## v0.7.0

Both changes are by [@andreaippo](https://github.com/andreaippo)
([#27](https://github.com/dasimon135/pymadoka/pull/27),
[#28](https://github.com/dasimon135/pymadoka/pull/28)), from
[#17](https://github.com/dasimon135/pymadoka/issues/17). Before this release
they ran on four more BRC1H thermostats, through the Home Assistant
integration: all four answered both whole-block queries, and the existing
integration kept working unchanged on top of the alias below.

- **The fan speeds a unit accepts are read from the device.** `FanSpeed` now
  queries function 0x0050 with no argument, the way the official app does, so
  the device answers the whole block instead of the two speeds the query used
  to carry. Arguments 0x12 (cooling) and 0x13 (heating) are a mask of the
  accepted speeds, exposed as `FanSpeedStatus.cooling_speeds` and
  `heating_speeds`; arguments not modelled are kept in `other`.

  Only bit 0 is mapped, and it means the automatic speed:
  `FanSpeedStatus.supports_auto` is false when either mask lacks it. Read off
  four indoor units: the three that take the automatic speed report 0x0d for
  heating, the one that refuses it (from the official app too) reports 0x0c.
  The cooling mask is 0x1d on all four. The other bits do not line up with
  low/mid/high in any obvious way, so nothing is claimed about them.

  Four more units confirm the rule: the two that refuse the automatic speed
  report 0x0c for heating, the two that accept it report 0x0d, and cooling is
  0x1d on all four.

  `supports_auto` stays true until the masks have been read, and `update()`
  carries the masks (and a speed it did not write) over from the last read,
  so a write does not bring the automatic speed back until the next poll.
  `FanSpeedStatus()` now takes both speeds as optional; positional calls are
  unchanged.

- **Display brightness and contrast, and the eye is the status ring.** A new
  `Display` feature (function 0x0302, write 0x4302) reads and writes the levels
  of the on-board display, each one byte on a 0-19 scale, as recovered from a
  Bluetooth HCI capture of the official app:
  - 0x32 `brightness`: the display
  - 0x31 `contrast`: the display
  - 0x33 `ring_brightness`: the status ring around the display

  0x33 is the parameter `EyeBrightness` wrote. It dims the ring, not the
  screen, so it now lives on `Display` under that name.

  A query carries no argument and the device answers the whole block; the
  arguments not modelled are kept in `DisplayStatus.other`. A write carries
  only the levels that are set, one at a time as the app does, and `update()`
  merges it into the cached status so the other two levels do not flap to
  unknown until the next poll.

  The controller polls `Display` instead of `EyeBrightness`, so the function
  is read once per poll. `Controller.eye_brightness` stays for one release as
  a deprecated alias of `display.status.ring_brightness`: its `status`,
  `query()` and `update(EyeBrightnessStatus(n))` work as before, but it is not
  polled on its own, and `refresh_status()` reports the levels under
  `display` instead of `eye_brightness`. `EyeBrightness` and
  `EyeBrightnessStatus` are still importable, deprecated.

- **The behaviour of the status ring can be read and written.** A new
  `RingMode` feature (function 0x0310, write 0x4310) carries Normal, Hotel 1
  and Hotel 2, as the official app lists them. The setting is entry 11 of a
  16-byte array, recovered from a Bluetooth HCI capture of the app. A write
  sends 0xff on every other entry so the settings whose meaning is unknown are
  left untouched; a read right after the captured write showed only entry 11
  changed.

  - `NORMAL` (0): the ring blinks on an error and keeps showing the status
    while the screen is dimmed.
  - `HOTEL_1` (1): no blinking on an error; the status still shows while the
    screen is dimmed.
  - `HOTEL_2` (2): no blinking on an error, and the ring goes dark once the
    screen dims.

  On a BRC1H, `HOTEL_2` was seen to dim and turn off the ring together with
  the screen. The error behaviour of the hotel modes is as the app describes
  it; it has not been observed.

  The device answers a read only inside an edit session (parameter 0xfe set to
  1, then back to 0), as the app does, so a read costs three round trips. A
  write follows the app's sequence in one session: open, read, write, read
  back, close, five round trips. Written without the read first, a BRC1H
  answered with a one-byte 0x30 and kept the old mode. The answer to the write
  is logged at debug level. The session is closed even when a step fails.
  `Feature.polled` (default true) lets `Controller.update()` skip a feature:
  `RingMode` sets it false, so it is not read on every poll and the caller
  queries it explicitly.

## v0.6.1

- **A thermistor no longer reads 16384 degrees or more.** Bit 14 of a reading
  is a flag, not part of the temperature: over three days, the reporter of
  [daikin_madoka#162](https://github.com/dasimon135/daikin_madoka/issues/162)
  got `0x4006`, `0x4002`, `0x4000` and `0x400C` on the liquid pipe and the
  outdoor heat exchanger, none during a defrost, and each matched the reads
  around it once the bit was cleared. `UnitThermistorsStatus` now clears it.
  Its meaning is unknown, and it is only cleared on readings above zero:
  below zero the encoding is still assumed to be two's complement, which has
  bit 14 set too, until a real negative reading confirms it.

## v0.6.0

- **The thermistor temperatures of the Unit status screen can be read.** A
  new `UnitThermistors` feature plays the sequence of the Madoka Assistant
  app: function `0x4111` starts thermistor monitoring, function `0x0111`
  returns the indoor page then the outdoor page, and `0x4111` stops it. Each
  page is asked again every 0.6 s while it still answers "acquiring" (length
  `0xFF`), at most six times. `UnitThermistorsStatus` carries indoor suction
  air, liquid pipe and gas pipe, and outdoor air, outdoor heat exchanger and
  compressor discharge, in whole degrees Celsius, `None` when the sensor is
  not fitted.
- `Controller` does not hold this feature: one read is about ten round trips,
  too many for every poll. The caller creates it and decides how often to run
  it.
- The sequence and its decoding come from an HCI capture of the app by the
  reporter of
  [daikin_madoka#162](https://github.com/dasimon135/daikin_madoka/issues/162),
  on a BRC1H with a ducted FBA100A, replayed from an ESP32. Not yet checked on
  other indoor units.

## v0.5.1

- **The error code no longer reports a fault that is long gone.** Argument
  `0x90` holds the last code the system recorded, not a fault in progress:
  four healthy BRC1H, with the error, warning and alarm flags of `0x50` all
  clear, answered `U0-00` and `A5-00`. `UnitStatusStatus.error_code` now
  carries the code only while one of those flags is set, and is `None`
  otherwise. The recorded code stays available as the new `last_error_code`.

## v0.5.0

- **The indoor unit status can be read: defrost / hot start, error, warning,
  alarm and the current error code.** A new `UnitStatus` feature, owned by the
  controller for thermostats only, asks function `0x0100` for arguments `0x41`
  (bit 2: defrost or hot start), `0x50` (bits 0, 1, 2: error, warning, alarm)
  and `0x90` (the code the thermostat shows, such as `U4-01`). Requested in
  [daikin_madoka#159](https://github.com/dasimon135/daikin_madoka/issues/159)
  to start underfloor heating while a ducted unit defrosts. The bit layout
  comes from the MIT-licensed
  [isakLevinson/madoka](https://github.com/isakLevinson/madoka) integration,
  whose defrost flag the reporter has used on a BRC1H with an FBA100A.

  It is a separate query from `CleanFilterIndicator`, which keeps the exact
  frame it has always sent for argument `0x62`. An argument the thermostat
  leaves out of its answer reads as `None`, never as "all clear". A VAM is not
  asked: nobody has seen one answer it, and an unanswered query would cost two
  10 s timeouts on every poll.

## v0.4.6

- **Notifications are no longer doubled by BlueZ after a reconnect.** v0.4.5
  did not fix [daikin_madoka#149](https://github.com/dasimon135/daikin_madoka/issues/149):
  the duplicates did not come from a replaced client's callback but from
  BlueZ itself. With bleak's default `StartNotify`, every notify session on
  the characteristic makes BlueZ emit its own `PropertiesChanged` signal, and
  bleak delivers each of them to the current client, so the per-client filter
  of v0.4.5 never saw them. @ismaelibanez480 measured it on a local adapter:
  14 notifications on the radio, 28 signals on D-Bus. The library now
  subscribes with `AcquireNotify` (`bluez={"use_start_notify": False}`), which
  gives each client its own file descriptor; on that setup two forced
  reconnects in a row gave 14 answers for 14 notifications and the setpoint
  was read on every poll. The option is BlueZ-only: through an ESPHome proxy
  nothing changes. Requires bleak 2.1 or later, where that option exists.

## v0.4.5

- **A replaced connection can no longer corrupt the answers of the current
  one.** Every client a `Connection` opened was subscribed with the same
  callback, so a client that had been replaced but was still subscribed kept
  feeding the transport. On a local BlueZ adapter one thermostat delivered
  every notification five times
  ([daikin_madoka#149](https://github.com/dasimon135/daikin_madoka/issues/149)).
  A repeated chunk reads as the start of a new message, so every multi-chunk
  answer was discarded and its query cancelled as "connection lost": the
  setpoint stayed unread, and Home Assistant refused to write one. Each
  subscription is now bound to its own client, and only the current client
  reaches the transport. A warning is logged once per connection when a
  replaced client is heard.
- **A client that is still connected is closed before another one is opened.**
  Reconnecting while the previous client still held the link left two
  subscriptions on the same thermostat. Why that client was still up on the
  reporter's installation is not established; the log line added here
  ("the previous connection is still connected") will say whether this is the
  path that produced the duplicates.

## v0.4.4

- **The filter reset now clears the filter sign.** `ResetCleanFilterTimer`
  sent argument 0xFE alone with command 0x4220. The BRC1H acknowledges that
  frame and keeps the sign on its screen
  ([daikin_madoka#74](https://github.com/dasimon135/daikin_madoka/issues/74),
  [#148](https://github.com/dasimon135/daikin_madoka/issues/148)). The frame
  now carries 0x51 = 1 before 0xFE = 1, byte for byte what the ESPHome
  component of daikin_madoka sends, which clears the sign on the same
  thermostats. Not yet confirmed from this library on a thermostat showing the
  sign. Version 0.4.3 is reserved for the pending pairing change (#16).

## v0.4.2

- **A negative outdoor temperature is no longer read as 128 or more.** The
  outdoor value (function 0x0110, argument 0x41) is one byte, and it was read
  as an unsigned integer: -5 C would have come out as 133 C. It is now decoded
  as sign and magnitude (bit 7 set means below zero, the low seven bits are the
  degrees), the way the protocol's reverse engineer decodes it in the OpenHAB
  binding. 0xFF still means the unit reports no outdoor sensor. No capture
  below 0 C has confirmed the rule yet; positive values are unchanged.

## v0.4.1

- **A round that ends connected no longer hides the paths that failed before
  it.** `Connection.last_round_evidence` exposes the per-path verdicts of the
  most recent candidates round, in the same shape and with the same
  attribution rule as `PairingRequiredError.evidence`, and it is set on every
  round, successful ones included. Until now those verdicts only left the
  library inside the error, so a path that timed out while pairing, followed
  by one that authenticated, was invisible to the caller.

  Seen on a Home Assistant installation on 2026-09-18: HA kept routing a
  thermostat through a proxy whose bond was dead. Every attempt there put a
  pairing prompt on the thermostat screen, and every round still ended
  connected through another proxy, so the caller never learnt which proxy had
  timed out and could never stop using it.

  The path that connected is not listed (read `connected_source`). A round
  that authenticates on its first path leaves the mapping empty. Nothing else
  changes: no verdict, streak or exception is computed differently.

## v0.4.0

- **VAM ventilation units are modelled by the library, not by its callers.**
  Function `0x0031` — how a VAM (Ventilation Air Management / HRV) keeps its
  ventilation mode and fan speed — now has a `Ventilation` feature, with
  `VentilationStatus` and `VentilationModeEnum` beside it. It was written and
  measured by @Frank802 on a VAM350J8VEB behind a BRC1H (firmware 1.10.3) and
  lived, until now, inside the Home Assistant integration, which had to reach
  into the controller to attach it. Protocol knowledge belongs here.

  A write serializes **only the argument it sets**, and `update()` merges the
  result back over the previous status rather than replacing it. Both matter
  for the same reason: the unit applies whatever it is sent and never reports a
  rejection, so a stale companion argument would silently overwrite a value the
  caller never meant to touch.

- **`Controller` takes a `device_type`, and a VAM stops polling function
  `0x0050`.** `DEVICE_TYPE_THERMOSTAT` (the default, and what every earlier
  release assumed) gives the controller `fan_speed`; `DEVICE_TYPE_VENTILATION`
  gives it `ventilation` instead. Never both.

  A VAM does answer `0x0050`, which is why this went unnoticed — but every
  argument comes back with length 0 and none of them ever change, so `FanSpeed`
  there could neither read nor write anything while still costing a query round
  trip on every poll. An unknown `device_type` is treated as a thermostat.

  **Not hardware-validated.** No VAM was available to the maintainer, then or
  since. What is verified is that a thermostat controller is unchanged.

- `Controller.update()` now documents that its walk over `vars(self)` is a
  supported extension point rather than an oversight: a caller may attach its
  own `Feature` and have it polled with the rest, and the Home Assistant
  integration relies on this for its energy-consumption feature. Replacing it
  with a fixed list of attribute names would silently stop polling that.

## v0.3.13

- **A path proven bondless keeps that verdict when it later merely times out.**
  The retained-refusal branch documents itself as applying "whatever it failed
  with this time", but it was tested one branch below `pair_timed_out` — and a
  keyless proxy's normal failure IS a timeout, because the prompt goes up on
  the thermostat and nobody answers it. So the branch could only ever see the
  rarer failures, and the proof was discarded on exactly the rounds it was
  written for.

  The verdict therefore decayed from `"rejected"` to `"timeout"` from the
  second round onward, and a consumer that acts only on proven refusals — as
  it must, since congestion times out on healthy bonds too — charged nobody.
  The proxy kept its place in the caller's bonded list, which is precisely the
  list the pairing veto trusts, so every reconnect put a fresh six-digit code
  on the thermostat screen with nothing able to conclude otherwise.

  Measured (2026-08-28): one proxy refused a thermostat's bond once with
  "Insufficient authentication", then timed out on every round for the next
  eleven hours. A second, independent tool had already named it as holding no
  key for that device; this library could not, and its own retained proof was
  sitting unused the whole time.

  Ordering is the entire fix: retained proof now sits directly below
  `_UnbondedPath` — a round that never called `pair()` still says nothing
  about any bond — and above every failure classifier. Nothing else changes:
  only a PROVEN refusal is ever retained, never a timeout, and a successful
  authenticated connect through that path still discards it.

  This also settles a latent hazard in the same round: per-path verdicts are
  collapsed with `dict(zip(...))`, where later duplicates win. That is safe
  only while "proven sources are unique per round", which HA's re-scoring
  breaks routinely — it elects whichever proxy is free, so several attempts in
  one round land on the same one. A refusal followed by a timeout on that path
  used to be recorded as a timeout; both are now `"rejected"`, so the collapse
  can no longer lose the stronger evidence.


## v0.3.12

- **Pairing is no longer attempted on a path the caller did not sanction.**
  New `allowed_sources_callback` on `Controller`/`Connection`: it returns the
  proxy sources the device may pair through, and it is checked against the
  path the backend *actually* used, read after `establish_connection` and
  before `pair()`. This closes the hole v0.3.11 could only report: filtering
  the candidate list cannot control where a connect lands, because habluetooth
  keeps just the address and re-scores every path itself. A connection routed
  somewhere unsanctioned is now dropped without pairing, so no
  numeric-comparison prompt ever appears on the thermostat screen — the
  failure mode that put eight prompts on one BRC1H in an hour, through a proxy
  that was not in its allowed list at all.

  Fails open at every step, deliberately: no callback, a callback that raises,
  an empty allowed set, or a path the backend cannot name all pair as before.
  The guard can only ever remove a pairing opportunity, so a broken policy
  must never be the reason a device cannot connect.

- **New `PairingRequiredError` reason: `"unbonded_path"`.** Raised when every
  path chosen was unsanctioned for `UNBONDED_PATH_ROUNDS` (3) consecutive
  rounds, with `evidence` naming the proxy the connection keeps landing on. It
  is a statement about ROUTING, not about a bond: nothing was refused and
  nothing timed out, because nothing was attempted. Consumers must not evict a
  bond on it — the remedy is to pair with the named proxy deliberately.
  `PathVerdict` gains the matching `"unbonded"` value.

## v0.3.11

- **`connected_source` and the per-path evidence now name the path Home
  Assistant actually used, not the candidate we offered.** habluetooth's
  `HaBleakClientWrapper` keeps only the *address* of the `BLEDevice` handed to
  `establish_connection` and re-picks a scanner by RSSI on every connect, so
  the candidate has always been an intention rather than a fact — and the two
  disagree in practice (a thermostat was observed pairing through a proxy that
  had been filtered out of its candidate list entirely). Recording the
  intention as fact is what let a proxy that never carried a session be marked
  as holding a bond, and a refusal be charged to a proxy that was never in the
  conversation. The wrapper publishes the winning scanner once the link is up,
  which is exactly when a bond rejection is raised — by `client.pair()`, after
  `establish_connection` has already returned — so the case that matters is
  attributable.

- **A failure to connect at all is now charged to nobody.** Before a link
  exists nothing names the path, so `PairingRequiredError.evidence` carries a
  `None` key for that attempt and `_rejected_sources` records nothing.
  `tried_sources` still lists what was aimed at, because that is the only thing
  worth telling a human. Consumers already skip falsy sources — but one that
  falls back to `tried_sources` when `evidence` names no proven path must stop
  doing so, or it will re-introduce the guess.

  Deliberate consequence: retained refusal proof can only be applied to a path
  that produced a link, so a device whose connections fail *before*
  establishing reaches a rejection verdict more slowly. Consumers are expected
  to carry a verdict-independent brake for that case.

## v0.3.10

- **`PairingRequiredError` now says WHY it was raised.** The same class was
  raised from two epistemically different places with the same attributes and
  a byte-identical message claiming the device *"refused the authenticated
  bond"*: a path that explicitly rejected the bond (proof — a human must
  re-pair), and every path merely timing out for `PAIRING_TIMEOUT_ROUNDS`
  rounds (an inference — on a bonded path a pairing timeout means congestion).
  Consumers could only tell them apart through an undocumented side channel.
  New attributes:
  - `reason`: `"rejected"` (default, so existing constructor calls keep their
    meaning) or `"timeout_streak"`.
  - `timeout_rounds`: consecutive all-timed-out rounds behind the verdict;
    `0` for a rejection.
  - `evidence`: per-source verdict (`"rejected"` / `"timeout"` /
    `"transient"`), so a consumer can attribute a refusal to a SPECIFIC proxy
    even when several paths were tried.

  The `"timeout_streak"` message no longer claims a refusal: it reports that
  pairing did not complete within the budget on any path and suggests a
  re-pair only if it persists.
- **The ambiguity streak is reset at the streak verdict too.** Only the
  rejection branch reset it, so after an accusation the counter stayed past
  the threshold and the very next classified-timeout round re-raised
  immediately (`4 >= 3`) — including the user-initiated retry that follows,
  which deserves a fresh budget.
- **The fallback single-device path forgives the streak on success.** Only the
  candidate loop did, so a device that recovered through the fallback kept a
  stale streak armed.
- **Proven rejections survive a mixed round.** `every_path_failed_auth` was
  computed from this round alone, so two proven rejections plus one
  transiently-failing third proxy took the transient branch and the proof was
  discarded — one flapping proxy could postpone a legitimate conclusion
  forever. A source that explicitly refused the bond is now remembered until
  it authenticates again. Conservative by construction: only PROVEN
  rejections are retained, never timeouts and never plain transient failures,
  so it never becomes easier to convict a healthy device.
- **Public streak API**, so consumers stop reaching for
  `_pairing_timeout_rounds`: `reset_pairing_timeout_rounds()`,
  `resume_pairing_timeout_rounds(rounds)` (restore a streak carried across
  Connection rebuilds, clamped to >= 0) alongside the existing
  `pairing_timeout_rounds` property, plus a `rejected_sources` view.

## v0.3.7

- **One path decision per connection attempt**: the candidate loop now calls
  `establish_connection` with `max_attempts=1`. Under Home Assistant, the
  bluetooth client wrapper rescores every available path (RSSI + failure
  counts) on each connect attempt, so a multi-attempt call could silently
  fail over to a stronger-signal — possibly unbonded — proxy mid-call
  (observed in the field: an unbonded proxy captured the BRC1H's single
  central slot through SMP auth timeouts, keeping the thermostat unreachable
  for over 20 minutes). Retries and the failover decision now stay with the
  candidate loop. Note: `bleak-retry-connector`'s `ble_device_callback`
  parameter is vestigial in 4.6.0 (declared but never read) and cannot pin
  the path.
- **`connected_source` is reset on disconnect and cleanup** so callers never
  read a stale path after the connection that used it is gone.

## v0.3.6

- **Typed errors**: new `MadokaError` base class; `PairingRequiredError`
  (carries the attempted proxy sources) raised when every path refuses the
  authenticated bond; `DeviceUnreachableError` when no BLE path sees the
  device. `ConnectionException` now subclasses `MadokaError`.
  `is_pairing_error()` classifies auth/bond failures from error text
  (ATT error 0x05 "Insufficient authentication", insufficient encryption,
  pairing failed, BlueZ authentication errors); a `pair()` timeout is treated
  as a pairing failure at the call site (unanswered prompt on the thermostat
  screen). Typed errors propagate out of `start()` so callers can react;
  background reconnects record them in `connection.last_error` instead of
  crashing.
- **Candidate-list connect API**: `Controller(..., candidates_callback=...)` —
  the caller supplies an ordered list of `BLEDevice` paths (preferred proxy
  first); each is tried in order with per-path pairing classification, and
  `connection.connected_source` reports the proxy that served the winning
  connection. Enables sticky-proxy behavior in Home Assistant. Without the
  callback, behavior is unchanged (legacy single-device path).
- **Connection robustness**: a failed candidate's late disconnect callback can
  no longer clobber a live connection or spawn a competing reconnect (the
  BRC1H accepts a single central); failed paths are disconnected before trying
  the next one; background tasks are tracked and quiesced by `cleanup()`
  (no reconnect racing an unload); `last_error` is cleared on any successful
  connect.
- **Explicit pairing-timeout message** (#3): a `pair()` timeout now says
  "confirm the pairing prompt on the thermostat screen (required once per
  Bluetooth proxy)".
- `ConnectionStatus` is now exported at package level.
- Test suite: 16 → 46 tests (error taxonomy, classifier, candidate loop,
  propagation, cleanup quiescing).

## v0.3.5

- Re-pair on every reconnect: `_paired` is reset on disconnect/cleanup so a
  dropped link (or the HA Reconnect button) recovers cleanly instead of
  failing with "Insufficient authentication" (the bond is stored per
  Bluetooth proxy). Validated on hardware.

## v0.3.4

- PyPI-ready metadata; first release published as `pymadoka-ng`.

## v0.3.0–0.3.3

- HA-native BLE path (bleak + bleak-retry-connector), explicit `pair()`,
  retries, cancellation fixes, lean packaging, first tests + CI.
  See release notes for details.
