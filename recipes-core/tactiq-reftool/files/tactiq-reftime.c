/*
 * tactiq-reftime: how long a command takes, many times over. Development
 * image only; run from a root shell.
 *
 *   tactiq-reftime run <n> <program> [arguments]
 *       runs it n times and prints "run NS EXIT" for each: nanoseconds from
 *       before the fork to the end of the child. "%" alone as an argument is
 *       replaced by 64 random hex digits, new for each run (a challenge).
 *       The child's output goes to /dev/null.
 *
 *   tactiq-reftime ima <n> <file> [<library> ...]
 *       what the integrity check (IMA) adds to the first start of an
 *       executable. n times: drop the kernel's clean caches, so that it has
 *       forgotten both the file and the result of its check; read the file and
 *       the libraries named after it, so that their pages are in memory again
 *       and the disk plays no part; run
 *       "<file> --version" (the check happens here); run it again (the result
 *       is cached), and a third time. Prints "ima FIRST SECOND THIRD BYTES".
 *       FIRST minus SECOND is the check, of the file and of those libraries
 *       nothing else holds in memory, plus whatever else a first start
 *       costs; SECOND minus THIRD shows how much two later starts differ. A
 *       file some process is running cannot be forgotten and shows no
 *       difference.
 *
 * SPDX-License-Identifier: MIT
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static long long now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

static long long run(char **argv, int *status)
{
    fflush(stdout);
    long long t0 = now();
    pid_t pid = fork();
    if (pid == 0) {
        int n = open("/dev/null", O_RDWR);
        for (int i = 0; n >= 0 && i < 3; i++)
            dup2(n, i);
        execvp(argv[0], argv);
        _exit(127);
    }
    int st = 0;
    if (pid < 0 || waitpid(pid, &st, 0) < 0) {
        *status = -1;
        return 0;
    }
    long long t1 = now();
    *status = WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
    return t1 - t0;
}

static int ima(int n, char *file, char **more)
{
    char *argv[] = {file, "--version", NULL};
    static char buf[1 << 16];
    for (int i = 0; i < n; i++) {
        sync();
        int f = open("/proc/sys/vm/drop_caches", O_WRONLY);
        if (f < 0 || write(f, "3", 1) != 1) {
            perror("drop_caches");
            return 2;
        }
        close(f);
        long bytes = 0;
        ssize_t r;
        for (char **m = NULL, *name = file; name; m = m ? m + 1 : more, name = *m) {
            f = open(name, O_RDONLY);
            if (f < 0) {
                perror(name);
                return 2;
            }
            while ((r = read(f, buf, sizeof buf)) > 0)
                bytes += r;
            close(f);
        }
        int s1, s2, s3;
        long long a = run(argv, &s1), b = run(argv, &s2), c = run(argv, &s3);
        if (s1 != s2 || s2 != s3 || s1 == 127 || s1 < 0) {
            fprintf(stderr, "%s: exit %d, %d, %d\n", file, s1, s2, s3);
            return 2;
        }
        printf("ima %lld %lld %lld %ld\n", a, b, c, bytes);
    }
    return 0;
}

int main(int argc, char **argv)
{
    int n = argc > 3 ? atoi(argv[2]) : 0;
    if (n > 0 && strcmp(argv[1], "ima") == 0)
        return ima(n, argv[3], argv + 4);
    if (n <= 0 || strcmp(argv[1], "run") != 0) {
        fprintf(stderr, "usage: tactiq-reftime run <n> <program> [arguments] | ima <n> <file> [<library> ...]\n");
        return 2;
    }
    for (int i = 0; i < n; i++) {
        unsigned char rnd[32];
        char hex[65];
        if (getrandom(rnd, sizeof rnd, 0) != (ssize_t)sizeof rnd)
            return 2;
        for (int j = 0; j < 32; j++)
            snprintf(hex + 2 * j, 3, "%02x", rnd[j]);
        char **v = calloc((size_t)argc, sizeof *v);
        if (!v)
            return 2;
        for (int j = 3; j < argc; j++)
            v[j - 3] = strcmp(argv[j], "%") == 0 ? hex : argv[j];
        int st;
        long long t = run(v, &st);
        free(v);
        printf("run %lld %d\n", t, st);
    }
    return 0;
}
