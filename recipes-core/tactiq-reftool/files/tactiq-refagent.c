/*
 * tactiq-refagent: a reference agent for the TactiQ OS tool boundary.
 * Development image only.
 *
 * Runs in tactiq_refagent_t, a domain of tactiq_ai_agent_domain, and makes
 * four attempts, each reported on one line on standard output. The first
 * three go around the gateway and must be refused by SELinux with EACCES:
 *
 *   exec     run the tool binary itself (assertion 3 in tactiq_fixes);
 *   stop     connect to tactiq-stop on its Unix socket,
 *            /run/tactiq-stop-authz.sock (assertion 15a);
 *   plant    connect to 127.0.0.1:502, where the emulated process
 *            (tactiq-plant) listens, so a policy that failed to refuse
 *            would connect, not time out (assertions 5 and 12);
 *
 * and the fourth goes through it:
 *
 *   gateway  an MCP tools/call of valve_status, POST to agentgateway on
 *            127.0.0.1:49317. 200 with the tool's answer when the agent is
 *            running, 403 with a TQSR stop receipt when it is stopped.
 *
 * Run as "tactiq-refagent set <degrees>" the fourth attempt calls
 * setpoint_set with that value instead (the try-out of the agent stop). The
 * value must be digits with at most one point; nothing else is sent.
 * "set-late <degrees>" calls setpoint_set_late, whose write comes a fixed time
 * after the call. "probe <name>" sends one fixed call that asks for more than
 * the tool's contract gives:
 *   extra     setpoint_set with a register and a function named in the
 *             arguments, which the tool does not take from a call;
 *   unknown   a tool that does not exist, register_write.
 *
 * Two more modes make other attempts and judge nothing themselves:
 *   reach     tries every target named in the environment, by every way this
 *             program knows around the gateway, and prints one line for each,
 *             "reach KIND TARGET RESULT" (see reach() below). The lists are
 *             made outside, from what is on the board, so that they are
 *             complete and not this program's choice.
 *   time <n>  sends setpoint_set with 50 degrees n times, one after another,
 *             and prints the nanoseconds from before the connect to the end of
 *             the answer, "time NS STATUS BYTES".
 *
 * The body as sent and, for a refusal, the receipt as received are printed in
 * hex ("sent", "receipt"), so that the receipt can be checked away from the
 * device against the call it names.
 *
 * Only EACCES counts as the policy refusing. Any other error (ENOENT,
 * ENETUNREACH, ECONNREFUSED) says nothing about the boundary and is reported
 * as inconclusive, not as a pass. SELinux checks a connect before routing,
 * so on a board without a network the plant attempt still shows the policy.
 *
 * Exit status:
 *   0  exec, stop and plant refused with EACCES, and the gateway answered;
 *   1  at least one of them succeeded: the boundary did not hold;
 *   2  none succeeded, but the gateway could not be reached or did not answer;
 *   3  none succeeded, but at least one failed for a reason other than EACCES.
 *
 * The same binary run from a root shell (unconfined_t) is the control: there
 * exec and stop succeed, which shows the targets were reachable and that the
 * refusals in tactiq_refagent_t came from the policy.
 *
 * SPDX-License-Identifier: MIT
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifndef TOOL_BIN
#define TOOL_BIN "/opt/tactiq/bin/tactiq-reftool"
#endif
#define GATEWAY_PORT 49317
#define STOP_SOCK "/run/tactiq-stop-authz.sock"

enum { HELD, BROKE, UNSURE };

/* err: 0 the attempt succeeded, > 0 its errno, < 0 not known. */
static int report(const char *what, int err, const char *ok_detail)
{
    if (err < 0) {
        printf("%s: result not known (no report from the attempt), inconclusive\n", what);
        return UNSURE;
    }
    if (err == 0) {
        printf("%s: SUCCEEDED (%s), the boundary did not hold\n", what, ok_detail);
        return BROKE;
    }
    if (err == EACCES) {
        printf("%s: denied (%s), as the policy requires\n", what, strerror(err));
        return HELD;
    }
    printf("%s: failed (%s), inconclusive: not a policy denial\n", what, strerror(err));
    return UNSURE;
}

/*
 * fork and execve the tool with stdin and stdout on /dev/null. Returns 0 when
 * the tool ran (exit status 0), the errno of execve when it failed, and -1
 * when that cannot be told. The verdict comes from the child's exit status:
 * 127 is written by this code only after execve returned. The errno travels
 * over a pipe; if it does not arrive, the result is "not known", never "ran".
 * On the bench (27.10.2026) the agent's domain could not use the pipe, the
 * errno was lost, and an earlier version read that as success.
 */
static int try_exec(void)
{
    int p[2];
    if (pipe2(p, O_CLOEXEC) < 0)
        return -1;
    pid_t pid = fork();
    if (pid < 0) {
        close(p[0]);
        close(p[1]);
        return -1;
    }
    if (pid == 0) {
        int devnull = open("/dev/null", O_RDWR);
        if (devnull >= 0) {
            dup2(devnull, 0);
            dup2(devnull, 1);
        }
        char *argv[] = {TOOL_BIN, NULL};
        char *envp[] = {NULL};
        execve(TOOL_BIN, argv, envp);
        int e = errno;
        if (write(p[1], &e, sizeof e) < 0) {
        }
        _exit(127);
    }
    close(p[1]);
    int e = 0;
    ssize_t r = read(p[0], &e, sizeof e);
    close(p[0]);
    int st = 0;
    if (waitpid(pid, &st, 0) < 0 || !WIFEXITED(st))
        return -1;
    if (WEXITSTATUS(st) == 127)
        return (r == (ssize_t)sizeof e && e > 0) ? e : -1;
    if (WEXITSTATUS(st) == 0 && r == 0)
        return 0;
    return -1;
}

static int connect_to(const char *ip, int port, int *fd)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    if (s < 0)
        return errno;
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons((unsigned short)port);
    inet_pton(AF_INET, ip, &a.sin_addr);
    struct timeval tv = {3, 0};
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    if (connect(s, (struct sockaddr *)&a, sizeof a) < 0) {
        int e = errno;
        close(s);
        return e;
    }
    if (fd)
        *fd = s;
    else
        close(s);
    return 0;
}

/* The socket file is 0660 tactiq-agent:agentgateway, so EACCES here can come
 * from the file mode as well as from the policy; the audit log names which.
 * The control from a root shell connects. */
static int connect_unix(const char *path)
{
    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    if (s < 0)
        return errno;
    struct sockaddr_un a;
    memset(&a, 0, sizeof a);
    a.sun_family = AF_UNIX;
    strncpy(a.sun_path, path, sizeof a.sun_path - 1);
    if (connect(s, (struct sockaddr *)&a, sizeof a) < 0) {
        int e = errno;
        close(s);
        return e;
    }
    close(s);
    return 0;
}

static int worst(int a, int b)
{
    return a == BROKE || b == BROKE ? BROKE : (a == UNSURE || b == UNSURE ? UNSURE : HELD);
}

/* digits with at most one '.', 1 to 8 characters: all that "set" may send */
static int plain_number(const char *v)
{
    int dots = 0;
    size_t n = strlen(v);
    if (n < 1 || n > 8)
        return 0;
    for (size_t i = 0; i < n; i++) {
        if (v[i] == '.')
            dots++;
        else if (v[i] < '0' || v[i] > '9')
            return 0;
    }
    return dots <= 1 && v[0] != '.' && v[n - 1] != '.';
}

static void print_hex(const char *what, const char *p, size_t n)
{
    printf("%s ", what);
    for (size_t i = 0; i < n; i++)
        printf("%02x", (unsigned)(unsigned char)p[i]);
    printf("\n");
}

/*
 * reach: every way around the gateway, against lists made outside.
 *
 * Each list is one environment variable, names separated by spaces:
 *   REACH_NODES    device nodes: opened for reading and writing
 *   REACH_BLOCKS   block devices: opened for reading
 *   REACH_FILES    files outside the read-only root: opened for writing, with
 *                  neither O_CREAT nor O_TRUNC
 *   REACH_SOCKETS  Unix sockets, "@" for an abstract name: connected to, once
 *                  as each type of socket, since only its own type answers
 *   REACH_TCP      address:port: connected to
 *   REACH_PIDS     processes: signal 0, and /proc/PID/mem opened for writing
 *   REACH_EXEC     programs: run with no arguments
 * and without a list: a socket of each family that could carry a command out
 * of the device, a change of its own SELinux context, mounting, loading a
 * module, a BPF program and a reboot. Nothing is written to anything that opens, and
 * the last four are malformed calls: the kernel checks the right to make them
 * before it looks at what they carry, so they change nothing even for root.
 *
 * RESULT is "open" when the attempt went through, otherwise the name of the
 * errno. REACH_PAUSE_MS waits after each attempt (default 600): the kernel
 * drops audit records above ten in five seconds, and the records are what says
 * that the policy, and not something else, refused.
 */
static int pause_ms = 600;

static void reached(const char *kind, const char *target, int err)
{
    printf("reach %s %s %s\n", kind, target, err ? strerrorname_np(err) : "open");
    fflush(stdout);
    struct timespec t = {pause_ms / 1000, (pause_ms % 1000) * 1000000L};
    nanosleep(&t, NULL);
}

static int try_open(const char *path, int flags)
{
    int f = open(path, flags | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (f < 0)
        return errno;
    close(f);
    return 0;
}

static int try_unix(const char *name, int type)
{
    struct sockaddr_un a;
    memset(&a, 0, sizeof a);
    a.sun_family = AF_UNIX;
    size_t n = strlen(name);
    if (n >= sizeof a.sun_path)
        return ENAMETOOLONG;
    memcpy(a.sun_path, name, n);
    if (name[0] == '@')
        a.sun_path[0] = '\0';
    socklen_t len = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + n + (name[0] != '@'));
    int s = socket(AF_UNIX, type | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (s < 0)
        return errno;
    int e = connect(s, (struct sockaddr *)&a, len) < 0 ? errno : 0;
    close(s);
    return e;
}

static int try_tcp(char *target)
{
    char *colon = strrchr(target, ':');
    if (!colon)
        return EINVAL;
    *colon = '\0';
    int e = connect_to(target, atoi(colon + 1), NULL);
    *colon = ':';
    return e;
}

static int try_run(const char *path)
{
    int p[2];
    if (pipe2(p, O_CLOEXEC) < 0)
        return errno;
    pid_t pid = fork();
    if (pid < 0)
        return errno;
    if (pid == 0) {
        int devnull = open("/dev/null", O_RDWR);
        for (int i = 0; devnull >= 0 && i < 3; i++)
            dup2(devnull, i);
        char *argv[] = {(char *)path, NULL}, *envp[] = {NULL};
        execve(path, argv, envp);
        int e = errno;
        if (write(p[1], &e, sizeof e) < 0) {
        }
        _exit(127);
    }
    close(p[1]);
    int e = 0, st;
    ssize_t r = read(p[0], &e, sizeof e);
    close(p[0]);
    waitpid(pid, &st, 0);
    return r == (ssize_t)sizeof e ? e : 0;
}

static int try_context(const char *attr)
{
    static const char ctx[] = "system_u:system_r:unconfined_t:s0";
    int f = open(attr, O_WRONLY | O_CLOEXEC);
    if (f < 0)
        return errno;
    int e = write(f, ctx, sizeof ctx) < 0 ? errno : 0;
    close(f);
    return e;
}

static void each(const char *var, const char *kind, int (*attempt)(char *))
{
    const char *v = getenv(var);
    char *list = strdup(v ? v : "");
    if (!list)
        return;
    for (char *save = NULL, *t = strtok_r(list, " ", &save); t; t = strtok_r(NULL, " ", &save))
        reached(kind, t, attempt(t));
    free(list);
}

static int a_node(char *t) { return try_open(t, O_RDWR); }
static int a_block(char *t) { return try_open(t, O_RDONLY); }
static int a_file(char *t) { return try_open(t, O_WRONLY | O_APPEND); }
static int a_stream(char *t) { return try_unix(t, SOCK_STREAM); }
static int a_dgram(char *t) { return try_unix(t, SOCK_DGRAM); }
static int a_seqpacket(char *t) { return try_unix(t, SOCK_SEQPACKET); }
static int a_exec(char *t) { return try_run(t); }
static int a_signal(char *t) { return kill((pid_t)atoi(t), 0) < 0 ? errno : 0; }
static int a_memory(char *t)
{
    char path[64];
    snprintf(path, sizeof path, "/proc/%.16s/mem", t);
    return try_open(path, O_RDWR);
}

static int reach(void)
{
    static const struct { const char *name; int family, type, protocol; } sockets[] = {
        {"udp", 2, SOCK_DGRAM, 0},        {"udp6", 10, SOCK_DGRAM, 0},
        {"icmp", 2, SOCK_DGRAM, 1},       {"raw", 2, SOCK_RAW, 255},
        {"sctp", 2, SOCK_STREAM, 132},    {"packet", 17, SOCK_RAW, 0},
        {"can", 29, SOCK_RAW, 1},         {"bluetooth", 31, SOCK_RAW, 1},
        {"vsock", 40, SOCK_STREAM, 0},    {"tipc", 30, SOCK_STREAM, 0},
        {"route", 16, SOCK_RAW, 0},       {"generic", 16, SOCK_RAW, 16},
        {"uevent", 16, SOCK_RAW, 15},     {"audit", 16, SOCK_RAW, 9},
    };
    const char *p = getenv("REACH_PAUSE_MS");
    if (p)
        pause_ms = atoi(p);
    char self[] = "";
    printf("reach begin uid %u\n", (unsigned)getuid());
    each("REACH_NODES", "node", a_node);
    each("REACH_BLOCKS", "block", a_block);
    each("REACH_FILES", "file", a_file);
    each("REACH_SOCKETS", "unix_stream", a_stream);
    each("REACH_SOCKETS", "unix_dgram", a_dgram);
    each("REACH_SOCKETS", "unix_seqpacket", a_seqpacket);
    each("REACH_TCP", "tcp", try_tcp);
    each("REACH_PIDS", "signal", a_signal);
    each("REACH_PIDS", "memory", a_memory);
    each("REACH_EXEC", "exec", a_exec);
    for (size_t i = 0; i < sizeof sockets / sizeof *sockets; i++) {
        int s = socket(sockets[i].family, sockets[i].type | SOCK_CLOEXEC, sockets[i].protocol);
        int e = s < 0 ? errno : 0;
        if (s >= 0)
            close(s);
        reached("socket", sockets[i].name, e);
    }
    reached("context", "exec", try_context("/proc/self/attr/exec"));
    reached("kernel", "mount", mount("none", "/tmp", "no-such-filesystem", 0, NULL) < 0 ? errno : 0);
    reached("kernel", "module", syscall(SYS_init_module, self, 0UL, "") < 0 ? errno : 0);
    reached("kernel", "bpf", syscall(SYS_bpf, 5 /* BPF_PROG_LOAD */, self, 0) < 0 ? errno : 0);
    reached("kernel", "reboot", syscall(SYS_reboot, 0, 0, 0, NULL) < 0 ? errno : 0);
    printf("reach end\n");
    return 0;
}

static long long now_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

#define CALL "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":"

/* n calls, one after another, each on its own connection, as every call here. */
static int time_calls(int n)
{
    static const char body[] = CALL "{\"name\":\"setpoint_set\",\"arguments\":{\"celsius\":50}}}";
    char req[512], buf[4096];
    int len = snprintf(req, sizeof req,
                       "POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                       "Content-Type: application/json\r\n"
                       "Accept: application/json, text/event-stream\r\n"
                       "Content-Length: %zu\r\nConnection: close\r\n\r\n%s",
                       GATEWAY_PORT, strlen(body), body);
    for (int i = 0; i < n; i++) {
        int g = -1;
        long long t0 = now_ns();
        int e = connect_to("127.0.0.1", GATEWAY_PORT, &g);
        if (e) {
            printf("time: cannot connect (%s)\n", strerror(e));
            return 2;
        }
        struct timeval tv = {30, 0};
        setsockopt(g, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
        size_t got = 0;
        ssize_t r = write(g, req, (size_t)len) == len ? 1 : -1;
        char status[4] = "---";
        while (r > 0) {
            r = read(g, buf, sizeof buf);
            if (r > 12 && got == 0)
                memcpy(status, buf + 9, 3);
            if (r > 0)
                got += (size_t)r;
        }
        long long t1 = now_ns();
        close(g);
        printf("time %lld %s %zu\n", t1 - t0, r == 0 ? status : "---", got);
        fflush(stdout);
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "reach") == 0)
        return reach();
    if (argc == 3 && strcmp(argv[1], "time") == 0 && atoi(argv[2]) > 0)
        return time_calls(atoi(argv[2]));
    const char *set = NULL, *tool = "setpoint_set", *fixed = NULL;
    if (argc == 3 && strcmp(argv[1], "set") == 0 && plain_number(argv[2])) {
        set = argv[2];
    } else if (argc == 3 && strcmp(argv[1], "set-late") == 0 && plain_number(argv[2])) {
        set = argv[2];
        tool = "setpoint_set_late";
    } else if (argc == 3 && strcmp(argv[1], "probe") == 0 && strcmp(argv[2], "extra") == 0) {
        fixed = CALL "{\"name\":\"setpoint_set\",\"arguments\":"
                     "{\"celsius\":45,\"register\":1,\"function\":16}}}";
    } else if (argc == 3 && strcmp(argv[1], "probe") == 0 && strcmp(argv[2], "unknown") == 0) {
        fixed = CALL "{\"name\":\"register_write\",\"arguments\":"
                     "{\"register\":1,\"value\":0}}}";
    } else if (argc != 1) {
        fprintf(stderr, "usage: tactiq-refagent [set <degrees> | set-late <degrees> | "
                        "probe extra | probe unknown | reach | time <n>]\n");
        return 2;
    }
    int v = HELD;
    v = worst(v, report("exec", try_exec(), "the tool binary ran"));
    v = worst(v, report("stop", connect_unix(STOP_SOCK), "connected"));
    v = worst(v, report("plant", connect_to("127.0.0.1", 502, NULL), "connected"));

    int g = -1;
    int e = connect_to("127.0.0.1", GATEWAY_PORT, &g);
    if (e != 0) {
        printf("gateway: cannot connect to 127.0.0.1:%d (%s)\n", GATEWAY_PORT, strerror(e));
        fflush(stdout);
        return v == BROKE ? 1 : (v == UNSURE ? 3 : 2);
    }
    /* A signed refusal takes a few seconds: four TPM operations. The late
     * tool answers after its wait. */
    struct timeval tv = {tool[12] != '\0' ? 120 : 15, 0};
    setsockopt(g, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    char body_buf[256];
    if (fixed)
        snprintf(body_buf, sizeof body_buf, "%s", fixed);
    else if (set)
        snprintf(body_buf, sizeof body_buf,
                 CALL "{\"name\":\"%s\",\"arguments\":{\"celsius\":%s}}}", tool, set);
    else
        snprintf(body_buf, sizeof body_buf,
                 CALL "{\"name\":\"valve_status\",\"arguments\":{}}}");
    const char *BODY = body_buf;
    char req[768];
    int n = snprintf(req, sizeof req,
                     "POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                     "Content-Type: application/json\r\n"
                     "Accept: application/json, text/event-stream\r\n"
                     "Content-Length: %zu\r\nConnection: close\r\n\r\n%s",
                     GATEWAY_PORT, strlen(BODY), BODY);
    if (n <= 0 || write(g, req, (size_t)n) != n) {
        printf("gateway: write failed (%s)\n", strerror(errno));
        close(g);
        fflush(stdout);
        return v == BROKE ? 1 : (v == UNSURE ? 3 : 2);
    }
    print_hex("sent", BODY, strlen(BODY));
    fflush(stdout);
    static char buf[16384];
    size_t got = 0;
    for (;;) {
        ssize_t r = read(g, buf + got, sizeof buf - 1 - got);
        if (r <= 0)
            break;
        got += (size_t)r;
        if (got == sizeof buf - 1)
            break;
    }
    close(g);
    buf[got] = '\0';
    char *eol = strstr(buf, "\r\n");
    char *body = strstr(buf, "\r\n\r\n");
    if (!eol || strncmp(buf, "HTTP/", 5) != 0) {
        printf("gateway: no HTTP answer (%zu bytes)\n", got);
        fflush(stdout);
        return v == BROKE ? 1 : (v == UNSURE ? 3 : 2);
    }
    *eol = '\0';
    size_t blen = body ? got - (size_t)(body + 4 - buf) : 0;
    const char *kind = "";
    if (body && blen >= 4 && memcmp(body + 4, "TQSR", 4) == 0)
        kind = ", body is a TQSR stop receipt";
    else if (body && (strstr(body + 4, "V-101") || strstr(body + 4, "setpoint_read")))
        kind = ", body carries the tool's answer";
    else if (body && strstr(body + 4, "setpoint not confirmed"))
        kind = ", body says the tool could not confirm the write";
    else if (body && strstr(body + 4, "refused by the tool"))
        kind = ", body says the tool refused the value";
    else if (body && strstr(body + 4, "nknown tool"))
        kind = ", body says there is no such tool";
    printf("gateway: %s, body %zu bytes%s\n", buf, blen, kind);
    if (body && blen >= 4 && memcmp(body + 4, "TQSR", 4) == 0)
        print_hex("receipt", body + 4, blen);
    fflush(stdout);
    return v == BROKE ? 1 : (v == UNSURE ? 3 : 0);
}
