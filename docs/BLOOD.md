# Notes on Blood 0.0.28

BloodDive pins Blood 0.0.28 (`c3b7430`). What we met while building it:

| Limit | What we did | Remove when |
| --- | --- | --- |
| No call sends a file descriptor over a socket, which Wayland needs for shared memory | `desk/fdpass.blood` binds libc's `sendmsg`, about 30 lines | `std.sys.Unix` gains it |
| `std.sys.Unix` cannot be used from a second thread | Call `std.os.unix_connect_nonblocking`, which can | The service is marked shareable |
| A stored function cannot capture or declare effects | Pass a small struct (`Halt`) instead | Not a problem in practice |
| `std.sys.Thread` has no detach, and a read from stdin cannot be interrupted | The server ends its process instead of joining the reader | Either is added |

What went well: `caps: []` makes the compiler prove that the rules in `core` touch nothing; the MCP
package handled all three protocol versions; the image package matched `grim` pixel for pixel; linear
types caught several leaked locks and threads before they ran.

The program is one 3.2 MB executable and uses about 5 MB for `self-check`.
