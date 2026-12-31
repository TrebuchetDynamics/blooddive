"""A small X11 connection for tests. It shares no code with BloodDive, so it can check on it."""
import socket, struct


class X11:
    def __init__(self, path, timeout=None):
        self.s, self.events = socket.socket(socket.AF_UNIX), []
        self.s.settimeout(timeout)
        self.s.connect(str(path))
        self.s.sendall(struct.pack("<BxHHHHxx", ord("l"), 11, 0, 0, 0))
        ok, length = struct.unpack("<B5xH", self.read(8))
        b = self.read(length * 4)
        assert ok == 1, b
        self.base, vendor, formats, self.first, self.last = struct.unpack_from("<4xI8xH3xB4xBB", b)
        self.root = struct.unpack_from("<I", b, 32 + (vendor + 3) // 4 * 4 + formats * 8)[0]

    def read(self, n):
        out = self.s.recv(n, socket.MSG_WAITALL)
        if len(out) < n:
            raise EOFError("the X server closed the connection")
        return out

    def send(self, code, small=0, body=b""):
        body += b"\0" * (-len(body) % 4)
        self.s.sendall(struct.pack("<BBH", code, small, 1 + len(body) // 4) + body)

    def message(self):
        head = self.read(32)
        assert head[0], f"X error {head[1]}"
        return head + self.read(struct.unpack_from("<I", head, 4)[0] * 4) if head[0] == 1 else head

    def ask(self, *request):
        self.send(*request)
        while (got := self.message())[0] != 1:
            self.events.append(got)
        return got

    def event(self):
        return self.events.pop(0) if self.events else self.message()

    def extension(self, name):
        got = self.ask(98, 0, struct.pack("<Hxx", len(name)) + name)
        assert got[8], name
        return got[9]

    def fake(self, kind, detail):
        """XTEST: 2 and 3 press and release a key, 4 and 5 a button."""
        self.send(self.extension(b"XTEST"), 2, struct.pack("<BBxxII8xhh8x", kind, detail, 0, self.root, 0, 0))
        self.ask(43)

    def lock(self, modifiers=0, group=0):
        """Locks modifiers and the keyboard group, as Caps Lock and a layout switch do."""
        xkb = self.extension(b"XKEYBOARD")
        self.ask(xkb, 0, struct.pack("<HH", 1, 0))
        self.send(xkb, 5, struct.pack("<HBBBBxBH", 0x100, 0xFF, modifiers, 1, group, 0, 0) + b"\0\0")
        self.ask(43)

    def pressed(self):
        """Every key and button the X server says is down."""
        keys = self.ask(44)[8:40]
        mask = struct.unpack_from("<H", self.ask(38, 0, struct.pack("<I", self.root)), 24)[0]
        return {("key", n) for n in range(256) if keys[n // 8] >> n % 8 & 1} | {("button", n) for n in range(1, 6) if mask >> n + 7 & 1}

    def keyboard(self):
        """What each key means, alone and with Shift."""
        got = self.ask(101, 0, struct.pack("<BBxx", self.first, self.last - self.first + 1))
        syms, per = struct.unpack_from(f"<{(len(got) - 32) // 4}I", got, 32), got[1]
        return {self.first + i: (syms[i * per:(i + 1) * per] + (0,))[:2] for i in range(len(syms) // per)}
