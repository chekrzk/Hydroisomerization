/* Single-simulation profiler for the direct solvers in SUNDIALS 7.5.
   Only the calling thread enters the timers, including in an OpenMP build. */
#include <cvode/cvode.h>
#include <cvode/cvode_ls.h>
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <windows.h>
static double now(void) {
    static LARGE_INTEGER frequency;
    LARGE_INTEGER tick;
    if (!frequency.QuadPart) QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&tick);
    return (double)tick.QuadPart / frequency.QuadPart;
}
#else
#include <time.h>
static double now(void) {
    struct timespec tick;
    clock_gettime(CLOCK_MONOTONIC, &tick);
    return tick.tv_sec + 1e-9 * tick.tv_nsec;
}
#endif

enum {TOTAL, ADVANCE, SNAPSHOT, PROFILES, OBSERVE, LU, SOLVE, MATRIX,
      JAC, RHS, JAC_RHS, COUNT};
static const char *names[] = {"total", "cvode", "snapshot", "profiles", "observe",
                              "lu", "solve", "matrix", "jac", "rhs", "jac_rhs"};
static double starts[COUNT], times[COUNT];
static long calls[COUNT];
static int in_jac;
static CVRhsFn rhs;
static struct _generic_SUNLinearSolver_Ops linear;
static struct _generic_SUNMatrix_Ops matrix;

void timer_begin(int i) { starts[i] = now(); }
void timer_end(int i) {
    times[i] += now() - starts[i];
    ++calls[i];
}

static int timed_setup(SUNLinearSolver s, SUNMatrix a) {
    timer_begin(LU);
    int rc = linear.setup(s,a);
    timer_end(LU);
    return rc;
}
static int timed_solve(SUNLinearSolver s, SUNMatrix a, N_Vector x, N_Vector b, sunrealtype tol) {
    timer_begin(SOLVE);
    int rc = linear.solve(s,a,x,b,tol);
    timer_end(SOLVE);
    return rc;
}
static int timed_rhs(sunrealtype t, N_Vector y, N_Vector f, void *data) {
    int section = in_jac ? JAC_RHS : RHS;
    timer_begin(section);
    int rc = rhs(t,y,f,data);
    timer_end(section);
    return rc;
}

/* cvLsLinSys in src/cvode/cvode_ls.c, v7.5.0: zero(A), jac(...),
   copy(A,savedJ), scaleaddi(...). A reused J skips zero and jac.
   Clones may inherit ops. Check the boundaries against CVODE's counters. */
static SUNMatrix active;
static SUNErrCode timed_zero(SUNMatrix a) {
    timer_begin(MATRIX);
    SUNErrCode rc = matrix.zero(a);
    timer_end(MATRIX);
    if (a == active) {
        in_jac = 1;
        timer_begin(JAC);
    }
    return rc;
}
static SUNErrCode timed_copy(SUNMatrix a, SUNMatrix b) {
    if (in_jac && a == active) {
        timer_end(JAC);
        in_jac = 0;
    }
    timer_begin(MATRIX);
    SUNErrCode rc = matrix.copy(a,b);
    timer_end(MATRIX);
    return rc;
}
static SUNErrCode timed_scale(sunrealtype c, SUNMatrix a) {
    timer_begin(MATRIX);
    SUNErrCode rc = matrix.scaleaddi(c,a);
    timer_end(MATRIX);
    return rc;
}
/* Install before CVodeInit. Each process owns one solver and one matrix. */
CVRhsFn profile_attach(SUNLinearSolver s, SUNMatrix a, CVRhsFn f) {
    active = a;
    linear = *s->ops;
    matrix = *a->ops;
    s->ops->setup = timed_setup;
    s->ops->solve = timed_solve;
    a->ops->zero = timed_zero;
    a->ops->copy = timed_copy;
    a->ops->scaleaddi = timed_scale;
    rhs = f;
    return timed_rhs;
}
void profile_check(void *mem) {
    long nj, nl, nr, ns;
    if (CVodeGetNumJacEvals(mem,&nj) || CVodeGetNumLinRhsEvals(mem,&nl) ||
        CVodeGetNumRhsEvals(mem,&nr) || CVodeGetNumLinSolvSetups(mem,&ns) ||
        in_jac || nj != calls[JAC] || nl != calls[JAC_RHS] || nr != calls[RHS] ||
        ns != calls[LU] || calls[SOLVE] == 0) {
        fprintf(stderr, "Unexpected CVODE call sequence\n");
        exit(2);
    }
}
void profile_print(void) {
    for (int i=0; i<COUNT; i++)
        printf("timer %s %.9f %ld\n", names[i], times[i], calls[i]);
}
