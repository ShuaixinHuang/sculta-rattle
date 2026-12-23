// SPDX-License-Identifier: GPL-3.0-or-later
// One fresh CLI per unique component, wait for its output before the next.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <time.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
static long long now(void) {
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return (long long)t.tv_sec*1000000000LL+t.tv_nsec;
}
int main(void) {
    char *line=NULL,*argv[256],*save,*output;
    size_t size=0;
    while(getline(&line,&size,stdin)>0){
        output=strtok_r(line,"\t\n",&save);
        if(!output)return 65;
        int j=0;
        while(j<255&&(argv[j]=strtok_r(NULL,"\t\n",&save))) j++;
        if(j==255||j<2)return 66;
        int status=0;
        struct rusage r={0};
        long long start=now();
        pid_t pid=fork();
        if(pid<0)return 67;
        if(!pid){
            int fd=open(output,O_CREAT|O_EXCL|O_WRONLY,0600);
            if(fd<0||dup2(fd,1)<0)_exit(122);
            if(fd!=1)close(fd);
            int in=open("/dev/null",O_RDONLY);
            if(in<0||dup2(in,0)<0)_exit(123);
            if(in!=0)close(in);
            execv(argv[0],argv);
            _exit(124);
        }
        while(wait4(pid,&status,0,&r)<0){if(errno!=EINTR)return 68;}
        long long end=now();
        struct stat st;
        if(!WIFEXITED(status)||WEXITSTATUS(status)||stat(output,&st)||st.st_size<1){
            fprintf(stderr,"failed %s %s %s status %d\n",output,argv[0],argv[1],status);
            return 69;
        }
        printf("%lld %lld %lld %ld %lld\n",end-start,
            (long long)r.ru_utime.tv_sec*1000000LL+r.ru_utime.tv_usec,
            (long long)r.ru_stime.tv_sec*1000000LL+r.ru_stime.tv_usec,
            r.ru_maxrss,(long long)st.st_size);
    }
    free(line);
    return ferror(stdin)||ferror(stdout);
}
