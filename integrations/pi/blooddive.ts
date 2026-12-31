/**
 * Gives each Pi session its own BloodDive desktop, which disappears with the session.
 *
 * This file only carries messages between Pi and `blooddive mcp`. What the agent may do is decided
 * there. docs/ORBI.md says how to load it. BLOODDIVE names the program; the default is `blooddive`.
 */
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import { realpathSync } from "node:fs";
import { homedir } from "node:os";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

const START_MS = 10_000;
/** Longer than any action BloodDive accepts. */
const CALL_MS = 120_000;
const TOOLS = ["desktop_observe", "desktop_act", "session_status", "session_stop"];

/**
 * Starts the sandbox, waits until Pi's end of the pipe closes, and ends the sandbox. Pi's death closes
 * the pipe too. The part in brackets outlives the `sh` that starts it, so it is not a descendant of Pi
 * and nothing that clears away Pi's processes takes it along. Doing both here, in order, means that a
 * Pi killed during the start leaves nothing behind either. The pipe is number 3, because Node closes
 * a child's standard input as soon as that child ends.
 */
const KEEPER = `
program=$1 name=$2
shift 2
(
  said=$("$program" sandbox start --name "$name" "$@" 2>&1) || { echo "$said"; exit; }
  trap '' HUP INT TERM PIPE
  echo ready
  exec >/dev/null 2>&1
  read -r _ <&3
  "$program" sandbox stop --name "$name"
) &
`;

type Tool = { name: string; description: string; inputSchema: Record<string, unknown> };
type Reply = { result?: any; error?: { message: string } };

/** What BloodDive's processes get. They need none of Pi's keys. */
function environment() {
  const { PATH, HOME, XDG_RUNTIME_DIR } = process.env;
  return { PATH, HOME, XDG_RUNTIME_DIR };
}

/** Resolves once the sandbox runs. Rejects with BloodDive's reason if it does not start. */
function ready(keeper: ChildProcess): Promise<void> {
  return new Promise((done, fail) => {
    const said: string[] = [];
    keeper.on("error", fail);
    createInterface({ input: keeper.stdout! })
      .on("line", (line) => (line === "ready" ? done() : said.push(line)))
      .on("close", () => fail(new Error(said.join("\n") || "the sandbox did not start")));
  });
}

/** The few parts of MCP that are needed to list and call tools. */
class Server {
  private next = 0;
  private ended?: Error;
  private waiting = new Map<number, { done: (reply: Reply) => void; fail: (why: Error) => void }>();

  constructor(private child: ChildProcess) {
    child.stdin!.on("error", () => {}); // "close" below reports it.
    child.on("error", (e) => this.end(e.message));
    child.on("close", () => this.end("its server ended"));
    createInterface({ input: child.stdout! }).on("line", (line) => {
      let reply;
      try {
        reply = JSON.parse(line);
      } catch {
        return this.end("it sent something that is not MCP");
      }
      this.waiting.get(reply.id)?.done(reply);
      this.waiting.delete(reply.id);
    });
  }

  private end(why: string) {
    this.ended ??= new Error(`BloodDive is gone: ${why}. An action that was running may have happened in part. Nothing is repeated, and this session gets no other desktop.`);
    for (const w of this.waiting.values()) w.fail(this.ended);
    this.waiting.clear();
  }

  send(message: object) {
    this.child.stdin!.write(`${JSON.stringify({ jsonrpc: "2.0", ...message })}\n`);
  }

  async ask(method: string, params: object, signal: AbortSignal): Promise<any> {
    if (this.ended) throw this.ended;
    signal.throwIfAborted();
    const id = ++this.next;
    let cancel = () => {};
    try {
      const reply = await new Promise<Reply>((done, fail) => {
        this.waiting.set(id, { done, fail });
        cancel = () => {
          this.waiting.delete(id);
          this.send({ method: "notifications/cancelled", params: { requestId: id } });
          fail(new Error("Cancelled. An action that was running stopped, and may have happened in part."));
        };
        signal.addEventListener("abort", cancel, { once: true });
        this.send({ id, method, params });
      });
      if (reply.error) throw new Error(reply.error.message);
      return reply.result;
    } finally {
      signal.removeEventListener("abort", cancel);
    }
  }
}

/** The directory to show the sandbox: the session's, unless that would show it the person's whole home. */
function shared(cwd: string): string | undefined {
  const dir = realpathSync(cwd);
  const inside = `${realpathSync(homedir())}/`;
  return inside.startsWith(dir === "/" ? dir : `${dir}/`) ? undefined : dir;
}

const quote = (word: string) => (/^[\w./-]+$/.test(word) ? word : `'${word.replaceAll("'", `'\\''`)}'`);

export default function (pi: ExtensionAPI) {
  let children: ChildProcess[] = [];

  /** Closing the pipes ends the server and makes the keeper end the sandbox. Pi does not wait for them. */
  function close() {
    for (const child of children) {
      for (const pipe of child.stdio) pipe?.destroy();
      child.unref();
    }
    children = [];
  }

  async function open(cwd: string) {
    const limit = AbortSignal.timeout(START_MS);
    const late = new Promise<never>((_, fail) =>
      limit.addEventListener("abort", () => fail(new Error(`no desktop was ready within ${START_MS / 1000} seconds`))),
    );
    late.catch(() => {}); // It also fires after a good start, when nobody waits for it.
    const named = process.env.BLOODDIVE || "blooddive";
    const program = named.includes("/") ? resolve(cwd, named) : named;
    const name = `pi-${randomBytes(6).toString("hex")}`;
    const dir = shared(cwd);

    const env = environment();
    const keeper = spawn("/bin/sh", ["-c", KEEPER, "sh", program, name, ...(dir ? ["--share", dir] : [])], {
      cwd: "/", env, stdio: ["ignore", "pipe", "ignore", "pipe"], detached: true,
    });
    children.push(keeper);
    await Promise.race([ready(keeper), late]);
    const child = spawn(program, ["mcp", "--sandbox", name, "--allow-input"], { cwd: "/", env, stdio: ["pipe", "pipe", "ignore"] });
    children.push(child);
    const server = new Server(child);
    const hello = await Promise.race([
      server.ask("initialize", { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "blooddive-pi", version: "1" } }, limit),
      late,
    ]);
    server.send({ method: "notifications/initialized" });
    const { tools } = (await Promise.race([server.ask("tools/list", {}, limit), late])) as { tools: Tool[] };

    // Orbi replaces Pi's system prompt, so everything the agent must know goes into a description.
    const about = [
      hello.instructions,
      `The desktop is a sandbox named ${name}, without network.`,
      dir ? `It sees ${dir} read-only, and none of your other files.` : "It sees none of your files.",
      `To start a program in it, run this in your shell, with PROGRAM as an absolute path: ${quote(program)} sandbox run --name ${name} -- PROGRAM`,
    ].join(" ");
    return { server, tools: tools.map((t) => (t.name === "desktop_observe" ? { ...t, description: `${t.description} ${about}` } : t)) };
  }

  function register(tool: Tool, call: (args: object, signal?: AbortSignal) => Promise<any>) {
    pi.registerTool({
      name: tool.name,
      label: tool.name,
      description: tool.description,
      parameters: tool.inputSchema as any,
      execute: async (_id, args, signal) => {
        const { content, isError } = await call(args as object, signal);
        return { content, isError, details: undefined };
      },
    });
  }

  pi.on("session_start", async (_event, ctx) => {
    close();
    try {
      const { server, tools } = await open(ctx.cwd);
      for (const tool of tools) {
        register(tool, (args, signal) => {
          const limit = AbortSignal.timeout(CALL_MS);
          return server.ask("tools/call", { name: tool.name, arguments: args }, signal ? AbortSignal.any([signal, limit]) : limit);
        });
      }
    } catch (e) {
      close();
      const why = `This session has no desktop: ${(e as Error).message}`;
      for (const name of TOOLS) {
        register({ name, description: why, inputSchema: { type: "object", properties: {} } }, async () => {
          throw new Error(why);
        });
      }
    }
  });

  pi.on("session_shutdown", close);
}
