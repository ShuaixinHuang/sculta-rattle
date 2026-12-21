// SPDX-License-Identifier: GPL-3.0-or-later
#define _GNU_SOURCE
#include <stdio.h>
#include <unistd.h>
#include <sys/resource.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <time.h>
#include <stdlib.h>
#include <errno.h>
static long long ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return 1000000000LL*t.tv_sec+t.tv_nsec;
}
int main(int argc,char **argv) {
    if(argc<3)return 2;
    int st=0;
    struct rusage ru={0};
    long long start=ns();
    pid_t p=fork();
    if(p<0)return 3;
    if(!p) {
        int fd=open(argv[1],O_CREAT|O_WRONLY|O_TRUNC,0600);
        if(fd<0||dup2(fd,1)<0)_exit(124);
        if(fd>2)close(fd);
        execv(argv[2],argv+2);
        _exit(125);
    }
    while(wait4(p,&st,0,&ru)<0){if(errno!=EINTR)return 4;}
    long long end=ns();
    printf("%lld %ld %lld\n",end-start,ru.ru_maxrss,(long long)(ru.ru_utime.tv_sec+ru.ru_stime.tv_sec)*1000000+ru.ru_utime.tv_usec+ru.ru_stime.tv_usec);
    return WIFEXITED(st) ? WEXITSTATUS(st) : 128+WTERMSIG(st);
}
