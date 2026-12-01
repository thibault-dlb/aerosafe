# Known issues

Register of issues not fixed by the defence date, with their severity and any workaround. It is annexed to the documentation (§IX.3). The register, the severity levels and the warranty come from the specifications and are not in the project sheet.

## Register

| ID | Description | Severity | Workaround |
| --- | --- | --- | --- |
| K-02 | Login throttling counters live in memory: they reset when the API restarts and are not shared between API processes | Minor | None needed while the API runs as one process |
| K-03 | A refresh token used twice is refused, but the newer token issued from it stays valid (no token family revocation) | Minor | The refresh cookie is `HttpOnly` and `SameSite=Strict`, which limits theft |
| K-04 | adsb.fi covers the ground of the airports poorly: on 2026-11-20, 1 aircraft on the ground in the Île-de-France box against 16 for OpenSky | Minor | Choose **OpenSky** in the top bar to see the aircraft on the ground; the rules ignore them anyway |
| K-05 | R1 and R2 say nothing about an aircraft last placed within 20 km of the edge of the area of its source, so a real loss of contact there raises no alert | Minor | Lower `RULES_EDGE_MARGIN_KM`; the other source may cover the aircraft further |
| K-06 | An access token issued in the same second as the end of the sessions of its account (a password change, a deactivation) stays valid until it expires, 15 minutes at most: the comparison is by the second, as the token holds it, so that the session opened right after the change keeps working | Minor | None needed: the window is a second wide |

## Severity levels

| Severity | Definition | Fix deadline |
| --- | --- | --- |
| Blocking | Prevents use of an essential feature or launching the application | Priority fix, before the defence |
| Major | Strongly degrades a feature without preventing its use; a workaround is possible | As availability allows, before the defence |
| Minor | Usability, display or wording defect with no functional impact | Recorded in the [change requests](change-requests.md) |

## Warranty

The warranty period runs from submission of the deliverable until the final defence, inclusive. During this period, the project group fixes issues according to the levels above.

The warranty does not cover:

- failures caused by the external data source being unavailable;
- failures caused by a change to its interface;
- use outside the scope defined in §II.

Any change requested after the deliverable is submitted belongs in the [change requests](change-requests.md), not the warranty.
