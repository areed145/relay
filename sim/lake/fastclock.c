/* A clock that runs faster, for a program that can't be told to: load it with LD_PRELOAD.
 *
 *   FASTCLOCK_RATE   how many simulated seconds pass in a real one
 *   FASTCLOCK_REAL   a real time, in seconds since 1970 ...
 *   FASTCLOCK_SIM    ... and the simulated time it stands for
 *
 * Every process given the same three agrees on the time, whenever it starts. Reading a clock gives simulated time, and
 * a wait of so many simulated seconds, or until a simulated time, ends when the simulated clock says so. It reaches what
 * goes through the C library, as Python does; a Go program (NATS, InfluxDB) makes its own system calls and keeps real time.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <poll.h>
#include <pthread.h>
#include <semaphore.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/epoll.h>
#include <sys/select.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

typedef long long ns_t;
#define S 1000000000LL

static double rate;
static ns_t real0, sim0, mono0; /* the real time the simulated clock starts from, what it says then, and the monotonic clock then */
static int (*real_gettime)(clockid_t, struct timespec *);

static ns_t ns(const struct timespec *t) { return t->tv_sec * S + t->tv_nsec; }
static struct timespec ts(ns_t n) {
    if (n < 0) n = 0;
    return (struct timespec){n / S, n % S};
}

__attribute__((constructor)) static void start(void) {
    if (rate) return;
    real_gettime = dlsym(RTLD_NEXT, "clock_gettime");
    const char *r = getenv("FASTCLOCK_RATE"), *a = getenv("FASTCLOCK_REAL"), *b = getenv("FASTCLOCK_SIM");
    if (!r || !a || !b || atof(r) <= 0) {
        fputs("fastclock: FASTCLOCK_RATE, FASTCLOCK_REAL and FASTCLOCK_SIM must be set\n", stderr);
        _exit(78);
    }
    struct timespec w, m;
    real_gettime(CLOCK_REALTIME, &w);
    real_gettime(CLOCK_MONOTONIC, &m);
    real0 = atoll(a) * S;
    sim0 = atoll(b) * S;
    mono0 = ns(&m) - (ns(&w) - real0);
    rate = atof(r);
}

static int is_mono(clockid_t c) {
    return c == CLOCK_MONOTONIC || c == CLOCK_MONOTONIC_RAW || c == CLOCK_MONOTONIC_COARSE || c == CLOCK_BOOTTIME;
}
static int is_wall(clockid_t c) { return c == CLOCK_REALTIME || c == CLOCK_REALTIME_COARSE; }
static ns_t to_sim(clockid_t c, ns_t n) {
    return is_mono(c) ? mono0 + (ns_t)((n - mono0) * rate) : sim0 + (ns_t)((n - real0) * rate);
}
static struct timespec to_real(clockid_t c, const struct timespec *t) {
    return ts(is_mono(c) ? mono0 + (ns_t)((ns(t) - mono0) / rate) : real0 + (ns_t)((ns(t) - sim0) / rate));
}
/* Milliseconds round up: a wait that ended early would find nothing due and ask again at once. */
static int shorter(int ms) { return ms <= 0 ? ms : (int)(ms / rate) + 1; }

#define REAL(name)                   \
    static __typeof__(name) *real;   \
    start();                         \
    if (!real) real = dlsym(RTLD_NEXT, #name)

int clock_gettime(clockid_t c, struct timespec *t) {
    start();
    /* one monotonic clock for all of them, since they are anchored once */
    int got = real_gettime(is_mono(c) ? CLOCK_MONOTONIC : c, t);
    if (!got && (is_mono(c) || is_wall(c))) *t = ts(to_sim(c, ns(t)));
    return got;
}
time_t time(time_t *out) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    if (out) *out = t.tv_sec;
    return t.tv_sec;
}
int gettimeofday(struct timeval *restrict v, void *restrict zone) {
    (void)zone;
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    *v = (struct timeval){t.tv_sec, t.tv_nsec / 1000};
    return 0;
}

int nanosleep(const struct timespec *want, struct timespec *left) {
    REAL(nanosleep);
    struct timespec t = ts((ns_t)(ns(want) / rate));
    int got = real(&t, left);
    if (got && left) *left = ts((ns_t)(ns(left) * rate));
    return got;
}
int clock_nanosleep(clockid_t c, int flags, const struct timespec *want, struct timespec *left) {
    REAL(clock_nanosleep);
    if (flags & TIMER_ABSTIME) {
        struct timespec until = to_real(c, want);
        return real(is_mono(c) ? CLOCK_MONOTONIC : c, flags, &until, left);
    }
    struct timespec t = ts((ns_t)(ns(want) / rate));
    int got = real(c, flags, &t, left);
    if (got && left) *left = ts((ns_t)(ns(left) * rate));
    return got;
}
int usleep(useconds_t us) {
    struct timespec t = ts((ns_t)us * 1000);
    return nanosleep(&t, NULL);
}
unsigned sleep(unsigned s) {
    struct timespec t = {s, 0}, left = {0, 0};
    return nanosleep(&t, &left) ? (unsigned)left.tv_sec : 0;
}

int sem_timedwait(sem_t *restrict sem, const struct timespec *restrict until) {
    REAL(sem_timedwait);
    struct timespec t = to_real(CLOCK_REALTIME, until);
    return real(sem, &t);
}
int sem_clockwait(sem_t *restrict sem, clockid_t c, const struct timespec *restrict until) {
    REAL(sem_clockwait);
    struct timespec t = to_real(c, until);
    return real(sem, c, &t);
}
int pthread_cond_timedwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict lock, const struct timespec *restrict until) {
    static __typeof__(pthread_cond_timedwait) *real;
    start();
    if (!real) real = dlvsym(RTLD_NEXT, "pthread_cond_timedwait", "GLIBC_2.3.2"); /* x86-64 keeps an older one beside it */
    if (!real) real = dlsym(RTLD_NEXT, "pthread_cond_timedwait");
    /* A condition doesn't say which clock it uses, but the times do: only the wall clock is past 2001. */
    struct timespec t = to_real(until->tv_sec > 1000000000 ? CLOCK_REALTIME : CLOCK_MONOTONIC, until);
    return real(cond, lock, &t);
}
int pthread_cond_clockwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict lock, clockid_t c,
                           const struct timespec *restrict until) {
    REAL(pthread_cond_clockwait);
    struct timespec t = to_real(c, until);
    return real(cond, lock, c, &t);
}

int poll(struct pollfd *fds, nfds_t n, int ms) {
    REAL(poll);
    return real(fds, n, shorter(ms));
}
int ppoll(struct pollfd *fds, nfds_t n, const struct timespec *wait, const sigset_t *mask) {
    REAL(ppoll);
    struct timespec t = wait ? ts((ns_t)(ns(wait) / rate)) : (struct timespec){0, 0};
    return real(fds, n, wait ? &t : NULL, mask);
}
int epoll_wait(int ep, struct epoll_event *events, int n, int ms) {
    REAL(epoll_wait);
    return real(ep, events, n, shorter(ms));
}
int epoll_pwait(int ep, struct epoll_event *events, int n, int ms, const sigset_t *mask) {
    REAL(epoll_pwait);
    return real(ep, events, n, shorter(ms), mask);
}
int select(int n, fd_set *restrict r, fd_set *restrict w, fd_set *restrict e, struct timeval *restrict wait) {
    REAL(select);
    if (!wait) return real(n, r, w, e, NULL);
    long long us = (long long)((wait->tv_sec * 1000000LL + wait->tv_usec) / rate);
    struct timeval t = {us / 1000000, us % 1000000};
    return real(n, r, w, e, &t);
}
