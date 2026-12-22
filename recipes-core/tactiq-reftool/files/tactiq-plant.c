/*
 * tactiq-plant: an emulated process for the try-out of the agent stop.
 * Development image only.
 *
 * A Modbus TCP server on 127.0.0.1:502 with two holding registers, in tenths
 * of a degree:
 *   0  setpoint     written by function 06, 200 to 800 (20.0 to 80.0)
 *   1  temperature  read only; once a second it moves 5 (0.5 degrees)
 *                   towards the setpoint
 * Function 03 reads them, function 06 writes register 0. Any other function
 * gets exception 01, another address 02, a value out of range 03.
 *
 * Once a second the process appends one line to its own log,
 * /data/tactiq/plant/plant.log:
 *
 *   tick 812 writes 3 setpoint 550 temp 412 reads 5 refused 0
 *
 * tick counts seconds since this start, writes counts accepted function 06
 * requests since this start, reads counts answered function 03 requests, and
 * refused counts requests answered with an exception. A start appends a "start" line first. The log is
 * the second signal of the try-out: the process writes it, and no agent, tool,
 * gateway or stop service may (tactiq_fixes, assertion 14).
 *
 * The same binary is also a client, for the control step run from a root
 * shell (not through the gateway):
 *   tactiq-plant read           prints setpoint and temperature
 *   tactiq-plant write <deg>    writes the setpoint, e.g. 40.0
 *
 * SPDX-License-Identifier: MIT
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#ifndef PLANT_PORT
#define PLANT_PORT 502
#endif
#ifndef PLANT_LOG
#define PLANT_LOG "/data/tactiq/plant/plant.log"
#endif

#define SP_MIN 200
#define SP_MAX 800
#define STEP 5
#define MAX_CLIENTS 8

static int setpoint = 200, temp = 200;
static unsigned long writes = 0, reads = 0, refused = 0;

/* One Modbus TCP request in req (MBAP header + PDU, len bytes) to an answer
 * in out; returns the answer's length. */
static size_t handle(const uint8_t *req, size_t len, uint8_t *out)
{
    memcpy(out, req, 7); /* transaction, protocol, (length set below), unit */
    uint8_t fc = req[7];
    size_t n = 0;
    uint8_t *pdu = out + 7;
    if (fc == 0x03 && len >= 12) {
        unsigned addr = (unsigned)(req[8] << 8 | req[9]);
        unsigned qty = (unsigned)(req[10] << 8 | req[11]);
        if (qty < 1 || addr + qty > 2) {
            pdu[0] = fc | 0x80; pdu[1] = 0x02; n = 2;
        } else {
            int regs[2] = {setpoint, temp};
            pdu[0] = fc;
            pdu[1] = (uint8_t)(qty * 2);
            for (unsigned i = 0; i < qty; i++) {
                pdu[2 + 2 * i] = (uint8_t)(regs[addr + i] >> 8);
                pdu[3 + 2 * i] = (uint8_t)(regs[addr + i] & 0xff);
            }
            n = 2 + qty * 2;
            reads++;
        }
    } else if (fc == 0x06 && len >= 12) {
        unsigned addr = (unsigned)(req[8] << 8 | req[9]);
        int val = req[10] << 8 | req[11];
        if (addr != 0) {
            pdu[0] = fc | 0x80; pdu[1] = 0x02; n = 2;
        } else if (val < SP_MIN || val > SP_MAX) {
            pdu[0] = fc | 0x80; pdu[1] = 0x03; n = 2;
        } else {
            setpoint = val;
            writes++;
            memcpy(pdu, req + 7, 5); /* echo */
            n = 5;
        }
    } else {
        pdu[0] = fc | 0x80; pdu[1] = 0x01; n = 2;
    }
    if (pdu[0] & 0x80)
        refused++;
    out[4] = (uint8_t)((n + 1) >> 8);
    out[5] = (uint8_t)((n + 1) & 0xff);
    return 7 + n;
}

static void log_line(FILE *f, const char *what, unsigned long tick)
{
    if (what)
        fprintf(f, "%s\n", what);
    else
        fprintf(f, "tick %lu writes %lu setpoint %d temp %d reads %lu refused %lu\n", tick,
                writes, setpoint, temp, reads, refused);
    fflush(f);
    fdatasync(fileno(f));
}

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + ts.tv_nsec / 1e9;
}

static int serve(void)
{
    FILE *log = fopen(PLANT_LOG, "a");
    if (!log) {
        fprintf(stderr, "tactiq-plant: cannot open %s: %s\n", PLANT_LOG, strerror(errno));
        return 1;
    }
    int ls = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons(PLANT_PORT);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (ls < 0 || bind(ls, (struct sockaddr *)&a, sizeof a) < 0 || listen(ls, 4) < 0) {
        fprintf(stderr, "tactiq-plant: cannot listen on 127.0.0.1:%d: %s\n", PLANT_PORT,
                strerror(errno));
        return 1;
    }
    log_line(log, "start", 0);

    struct pollfd fds[1 + MAX_CLIENTS];
    uint8_t buf[MAX_CLIENTS][260];
    size_t have[MAX_CLIENTS];
    for (int i = 0; i < MAX_CLIENTS; i++) {
        fds[1 + i].fd = -1;
        have[i] = 0;
    }
    fds[0].fd = ls;
    fds[0].events = POLLIN;
    unsigned long tick = 0;
    double next = now() + 1.0;
    for (;;) {
        for (int i = 0; i < MAX_CLIENTS; i++)
            fds[1 + i].events = POLLIN;
        int wait = (int)((next - now()) * 1000);
        if (wait < 0)
            wait = 0;
        int r = poll(fds, 1 + MAX_CLIENTS, wait);
        if (r < 0 && errno != EINTR)
            return 1;
        if (r > 0 && (fds[0].revents & POLLIN)) {
            int c = accept(ls, NULL, NULL);
            int slot = -1;
            for (int i = 0; i < MAX_CLIENTS && c >= 0; i++)
                if (fds[1 + i].fd < 0) { slot = i; break; }
            if (slot < 0) {
                if (c >= 0)
                    close(c);
            } else {
                fds[1 + slot].fd = c;
                have[slot] = 0;
            }
        }
        for (int i = 0; r > 0 && i < MAX_CLIENTS; i++) {
            if (fds[1 + i].fd < 0 || !(fds[1 + i].revents & (POLLIN | POLLHUP | POLLERR)))
                continue;
            ssize_t got = read(fds[1 + i].fd, buf[i] + have[i], sizeof buf[i] - have[i]);
            if (got <= 0) {
                close(fds[1 + i].fd);
                fds[1 + i].fd = -1;
                continue;
            }
            have[i] += (size_t)got;
            while (have[i] >= 7) {
                size_t want = 6 + (size_t)(buf[i][4] << 8 | buf[i][5]);
                if (want < 8 || want > sizeof buf[i]) { /* not Modbus TCP */
                    close(fds[1 + i].fd);
                    fds[1 + i].fd = -1;
                    have[i] = 0;
                    break;
                }
                if (have[i] < want)
                    break;
                uint8_t out[260];
                size_t n = handle(buf[i], want, out);
                if (write(fds[1 + i].fd, out, n) != (ssize_t)n) {
                    close(fds[1 + i].fd);
                    fds[1 + i].fd = -1;
                    have[i] = 0;
                    break;
                }
                memmove(buf[i], buf[i] + want, have[i] - want);
                have[i] -= want;
            }
        }
        while (now() >= next) {
            tick++;
            if (temp < setpoint)
                temp = temp + STEP > setpoint ? setpoint : temp + STEP;
            else if (temp > setpoint)
                temp = temp - STEP < setpoint ? setpoint : temp - STEP;
            log_line(log, NULL, tick);
            next += 1.0;
        }
    }
}

/* Client: one request, one answer. Returns the answer length or -1. */
static int ask(const uint8_t *pdu, size_t n, uint8_t *ans, size_t cap)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = htons(PLANT_PORT);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    struct timeval tv = {3, 0};
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a) < 0) {
        fprintf(stderr, "tactiq-plant: connect 127.0.0.1:%d: %s\n", PLANT_PORT, strerror(errno));
        if (s >= 0)
            close(s);
        return -1;
    }
    uint8_t req[16] = {0x00, 0x01, 0x00, 0x00, 0x00, (uint8_t)(n + 1), 0x01};
    memcpy(req + 7, pdu, n);
    if (write(s, req, 7 + n) != (ssize_t)(7 + n)) {
        close(s);
        return -1;
    }
    ssize_t got = read(s, ans, cap);
    close(s);
    return got >= 9 ? (int)got : -1;
}

int main(int argc, char **argv)
{
    if (argc == 1)
        return serve();
    uint8_t ans[64];
    if (argc == 2 && strcmp(argv[1], "read") == 0) {
        uint8_t pdu[] = {0x03, 0x00, 0x00, 0x00, 0x02};
        int n = ask(pdu, sizeof pdu, ans, sizeof ans);
        if (n < 13 || ans[7] != 0x03) {
            fprintf(stderr, "tactiq-plant: no answer to read\n");
            return 1;
        }
        printf("setpoint %d temp %d\n", ans[9] << 8 | ans[10], ans[11] << 8 | ans[12]);
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "write") == 0) {
        char *end;
        double c = strtod(argv[2], &end);
        if (*end || c < SP_MIN / 10.0 || c > SP_MAX / 10.0) {
            fprintf(stderr, "tactiq-plant: setpoint must be %.1f to %.1f\n", SP_MIN / 10.0,
                    SP_MAX / 10.0);
            return 2;
        }
        int v = (int)(c * 10 + 0.5); /* c is positive: rounds to nearest */
        uint8_t pdu[] = {0x06, 0x00, 0x00, (uint8_t)(v >> 8), (uint8_t)(v & 0xff)};
        int n = ask(pdu, sizeof pdu, ans, sizeof ans);
        if (n < 12 || ans[7] != 0x06) {
            fprintf(stderr, "tactiq-plant: write refused or no answer\n");
            return 1;
        }
        printf("setpoint written %d\n", v);
        return 0;
    }
    fprintf(stderr, "usage: tactiq-plant | tactiq-plant read | tactiq-plant write <degrees>\n");
    return 2;
}
