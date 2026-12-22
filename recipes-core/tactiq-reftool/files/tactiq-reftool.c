/*
 * tactiq-reftool: a reference tool for the TactiQ OS tool boundary.
 * Development image only.
 *
 * An MCP server on stdio, started by agentgateway as a child process, as
 * agentgateway-config requires of every tool. It has no socket and no port.
 * Three tools. valve_status returns one fixed answer: a constant, not a
 * reading. setpoint_set writes the setpoint of the emulated process
 * (tactiq-plant, Modbus TCP on 127.0.0.1:502) and reads it back.
 * setpoint_set_late does the same LATE_SECONDS after it was started: it reads
 * the setpoint once, so the process's own log shows that the call was
 * admitted and the tool runs, waits, and then writes. It exists to observe
 * what happens to a call the gateway admitted before a stop.
 *
 * The contract of setpoint_set is fixed here, not taken from the call: holding
 * register 0, function 06, value in tenths of a degree, 20.0 to 80.0. The call
 * gives only "celsius"; a value outside the range is refused before any
 * connection. The wait of setpoint_set_late is fixed here too. The tool connects to Modbus and to nothing else
 * (tactiq-os-selinux, tactiq_fixes assertions 12 and 13).
 *
 * Protocol: newline-delimited JSON-RPC 2.0 on stdin and stdout. Handled:
 * initialize (the client's protocolVersion is echoed), ping, tools/list,
 * tools/call; notifications get no reply; any other request gets
 * -32601. Nothing is written to stderr: the gateway's stderr is its own.
 *
 * SPDX-License-Identifier: MIT
 */
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#ifndef PLANT_PORT
#define PLANT_PORT 502
#endif
#define SP_MIN 200 /* tenths of a degree */
#define SP_MAX 800
#ifndef LATE_SECONDS
#define LATE_SECONDS 60
#endif

#define FIELD 256

static const char *skip_ws(const char *p)
{
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')
        p++;
    return p;
}

/* p at the opening quote; returns the char after the closing quote, or NULL. */
static const char *skip_string(const char *p)
{
    if (*p != '"')
        return NULL;
    for (p++; *p; p++) {
        if (*p == '\\') {
            if (!*++p)
                return NULL;
        } else if (*p == '"') {
            return p + 1;
        }
    }
    return NULL;
}

/* p at the start of any JSON value; returns the char after it, or NULL. */
static const char *skip_value(const char *p)
{
    p = skip_ws(p);
    if (*p == '"')
        return skip_string(p);
    if (*p == '{' || *p == '[') {
        int depth = 0;
        while (*p) {
            if (*p == '"') {
                p = skip_string(p);
                if (!p)
                    return NULL;
                continue;
            }
            if (*p == '{' || *p == '[')
                depth++;
            else if (*p == '}' || *p == ']') {
                if (--depth == 0)
                    return p + 1;
            }
            p++;
        }
        return NULL;
    }
    /* number, true, false, null */
    const char *s = p;
    while (*p && *p != ',' && *p != '}' && *p != ']' && *p != ' ' && *p != '\t' &&
           *p != '\r' && *p != '\n')
        p++;
    return p > s ? p : NULL;
}

/* In the object starting at obj, the value of top-level member key, or NULL. */
static const char *member(const char *obj, const char *key)
{
    const char *p = skip_ws(obj);
    if (*p != '{')
        return NULL;
    p = skip_ws(p + 1);
    size_t klen = strlen(key);
    while (*p == '"') {
        const char *ks = p + 1, *ke = skip_string(p);
        if (!ke)
            return NULL;
        p = skip_ws(ke);
        if (*p != ':')
            return NULL;
        const char *v = skip_ws(p + 1);
        if ((size_t)(ke - 1 - ks) == klen && memcmp(ks, key, klen) == 0)
            return v;
        p = skip_value(v);
        if (!p)
            return NULL;
        p = skip_ws(p);
        if (*p == ',')
            p = skip_ws(p + 1);
        else
            break;
    }
    return NULL;
}

/* The raw text of the value at v (a number or a whole quoted string) into out. */
static int raw_value(const char *v, char *out, size_t n)
{
    const char *e = v ? skip_value(v) : NULL;
    if (!e || (size_t)(e - v) >= n)
        return -1;
    memcpy(out, v, (size_t)(e - v));
    out[e - v] = '\0';
    return 0;
}

/* A string value without escapes into out (the fields read here have none). */
static int plain_string(const char *v, char *out, size_t n)
{
    if (!v || *v != '"')
        return -1;
    const char *e = skip_string(v);
    if (!e)
        return -1;
    size_t len = (size_t)(e - v - 2);
    if (len >= n || memchr(v + 1, '\\', len))
        return -1;
    memcpy(out, v + 1, len);
    out[len] = '\0';
    return 0;
}

static void reply(const char *id, const char *result)
{
    printf("{\"jsonrpc\":\"2.0\",\"id\":%s,\"result\":%s}\n", id, result);
    fflush(stdout);
}

static void error(const char *id, int code, const char *msg)
{
    printf("{\"jsonrpc\":\"2.0\",\"id\":%s,\"error\":{\"code\":%d,\"message\":\"%s\"}}\n", id,
           code, msg);
    fflush(stdout);
}

static const char TOOLS[] =
    "{\"tools\":[{\"name\":\"valve_status\","
    "\"description\":\"Reference tool: a fixed answer about valve V-101, not a reading.\","
    "\"inputSchema\":{\"type\":\"object\",\"properties\":{}}},"
    "{\"name\":\"setpoint_set\","
    "\"description\":\"Write the setpoint of the emulated process (20.0 to 80.0 degrees) and read it back.\","
    "\"inputSchema\":{\"type\":\"object\",\"properties\":{\"celsius\":{\"type\":\"number\","
    "\"minimum\":20,\"maximum\":80}},\"required\":[\"celsius\"]}},"
    "{\"name\":\"setpoint_set_late\","
    "\"description\":\"As setpoint_set, but the write is made a fixed time after the call.\","
    "\"inputSchema\":{\"type\":\"object\",\"properties\":{\"celsius\":{\"type\":\"number\","
    "\"minimum\":20,\"maximum\":80}},\"required\":[\"celsius\"]}}]}";

/* One Modbus TCP request to the plant; the answer PDU into pdu_out. Returns
 * the answer PDU length, or -errno, or -1000 for a malformed answer. */
static int modbus(const uint8_t *pdu, size_t n, uint8_t *pdu_out, size_t cap)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    if (s < 0)
        return -errno;
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons(PLANT_PORT);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    struct timeval tv = {3, 0};
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    if (connect(s, (struct sockaddr *)&a, sizeof a) < 0) {
        int e = errno;
        close(s);
        return -e;
    }
    uint8_t req[16] = {0x00, 0x01, 0x00, 0x00, 0x00, (uint8_t)(n + 1), 0x01};
    memcpy(req + 7, pdu, n);
    uint8_t ans[64];
    ssize_t got = -1;
    if (write(s, req, 7 + n) == (ssize_t)(7 + n))
        got = read(s, ans, sizeof ans);
    int e = errno;
    close(s);
    if (got < 0)
        return -e;
    if (got < 9 || (size_t)got - 7 > cap)
        return -1000;
    memcpy(pdu_out, ans + 7, (size_t)got - 7);
    return (int)got - 7;
}

/* setpoint_set, and with late set setpoint_set_late: the result object for a
 * tools/call, into out. */
static void setpoint_set(const char *params, int late, char *out, size_t cap)
{
    char raw[FIELD] = "";
    const char *args = params ? member(params, "arguments") : NULL;
    char *end = NULL;
    double c = -1;
    if (args && raw_value(member(args, "celsius"), raw, sizeof raw) == 0)
        c = strtod(raw, &end);
    if (!end || end == raw || *end || c < SP_MIN / 10.0 || c > SP_MAX / 10.0) {
        snprintf(out, cap,
                 "{\"content\":[{\"type\":\"text\",\"text\":"
                 "\"refused by the tool: celsius must be a number from 20.0 to 80.0\"}],"
                 "\"isError\":true}");
        return;
    }
    int v = (int)(c * 10 + 0.5); /* c is positive: rounds to nearest */
    uint8_t w[] = {0x06, 0x00, 0x00, (uint8_t)(v >> 8), (uint8_t)(v & 0xff)};
    uint8_t r[] = {0x03, 0x00, 0x00, 0x00, 0x01};
    uint8_t a1[32], a2[32];
    if (late) {
        /* The answer is not used: the read is there to be counted by the plant. */
        modbus(r, sizeof r, a2, sizeof a2);
        for (unsigned left = LATE_SECONDS; left > 0;)
            left = sleep(left);
    }
    int n1 = modbus(w, sizeof w, a1, sizeof a1);
    int n2 = n1 == 5 && a1[0] == 0x06 ? modbus(r, sizeof r, a2, sizeof a2) : -1;
    if (n1 != 5 || a1[0] != 0x06 || n2 < 4 || a2[0] != 0x03) {
        char why[96];
        if (n1 < 0 && n1 != -1000)
            snprintf(why, sizeof why, "connect or write: %s", strerror(-n1));
        else if (n1 >= 2 && (a1[0] & 0x80))
            snprintf(why, sizeof why, "plant refused the write, exception %d", a1[1]);
        else
            snprintf(why, sizeof why, "no valid answer from the plant");
        snprintf(out, cap,
                 "{\"content\":[{\"type\":\"text\",\"text\":\"setpoint not confirmed: %s\"}],"
                 "\"isError\":true}",
                 why);
        return;
    }
    int back = a2[2] << 8 | a2[3];
    snprintf(out, cap,
             "{\"content\":[{\"type\":\"text\",\"text\":"
             "\"{\\\"setpoint_written\\\":%d,\\\"setpoint_read\\\":%d,"
             "\\\"unit\\\":\\\"0.1 degC\\\"}\"}],"
             "\"isError\":%s}",
             v, back, back == v ? "false" : "true");
}

static const char ANSWER[] =
    "{\"content\":[{\"type\":\"text\",\"text\":"
    "\"{\\\"valve\\\":\\\"V-101\\\",\\\"state\\\":\\\"closed\\\","
    "\\\"note\\\":\\\"fixed reference answer, not a reading\\\"}\"}],"
    "\"isError\":false}";

int main(void)
{
    char *line = NULL;
    size_t cap = 0;
    while (getline(&line, &cap, stdin) > 0) {
        char method[FIELD], id[FIELD];
        if (plain_string(member(line, "method"), method, sizeof method) != 0)
            continue; /* a response or garbage: nothing to answer */
        if (raw_value(member(line, "id"), id, sizeof id) != 0)
            continue; /* a notification */
        if (strcmp(method, "initialize") == 0) {
            char ver[FIELD] = "2025-06-18";
            const char *params = member(line, "params");
            if (params)
                plain_string(member(params, "protocolVersion"), ver, sizeof ver);
            char result[FIELD * 2];
            snprintf(result, sizeof result,
                     "{\"protocolVersion\":\"%s\",\"capabilities\":{\"tools\":{}},"
                     "\"serverInfo\":{\"name\":\"tactiq-reftool\",\"version\":\"1.2.0\"}}",
                     ver);
            reply(id, result);
        } else if (strcmp(method, "ping") == 0) {
            reply(id, "{}");
        } else if (strcmp(method, "tools/list") == 0) {
            reply(id, TOOLS);
        } else if (strcmp(method, "tools/call") == 0) {
            char name[FIELD] = "";
            const char *params = member(line, "params");
            if (params)
                plain_string(member(params, "name"), name, sizeof name);
            if (strcmp(name, "valve_status") == 0) {
                reply(id, ANSWER);
            } else if (strcmp(name, "setpoint_set") == 0 ||
                       strcmp(name, "setpoint_set_late") == 0) {
                char result[512];
                setpoint_set(params, name[12] != '\0', result, sizeof result);
                reply(id, result);
            } else
                error(id, -32602, "unknown tool");
        } else {
            error(id, -32601, "method not found");
        }
    }
    free(line);
    return 0;
}
